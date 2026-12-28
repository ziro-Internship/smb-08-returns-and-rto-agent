"""The graph's nodes (Day 9): one function per step of the workflow in DESIGN.md.

app/graph.py only wires these together. Each node reads the state and returns ONLY the keys
it changes; LangGraph merges them in.

- classify:              the LLM turns the customer's message into intent / order_id / reason (Day 8).
- lookup, check_*, cod_step: plain Python tools. Dates and policy are NEVER decided by the LLM.
- prepare_approval:      writes down the risky action for the team (the pause itself is in app/graph.py).
- execute:               runs the approved risky tool (pickup, status change, COD message).
- reply:                 writes the customer message from fixed templates (app/replies.py).
"""
from __future__ import annotations

import json
import re
from datetime import date

from langchain_core.messages import AIMessage

from app.guardrails import is_valid_order_id, order_id_is_in_text
from app.prompts.agent_llm import classify_message
from app.replies import render_reply
from app.state import AgentState
from app.tools import NEEDS_APPROVAL
from app.tools import mock_services as mock
from app.tools.data import find_order, normalize_phone
from app.tools.eligibility import check_return_eligibility
from app.tools.logistics import create_pickup
from app.tools.messaging import send_cod_confirmation
from app.tools.photos import inspect_photo
from app.tools.policy_search import search_policy
from app.tools.shopify import apply_tag

PHOTO_URL = re.compile(r"https?://\S+\.(?:jpe?g|png|webp)\b", re.IGNORECASE)

# Fields worked out fresh for every new customer message (so old answers never leak into a new request).
PER_REQUEST_FIELDS = {
    "order": None, "is_eligible": None, "eligibility_status": None, "eligibility_reason": None,
    "photo_required": None, "photo_valid": None, "photo_finding": None, "refund_amount_inr": None,
    "pending_action": None, "approved": False, "action_result": None, "status": None,
}


def run_risky_tool(tool_name: str, args: dict) -> dict:
    """Run the one risky tool the team approved."""
    if tool_name == "book_reverse_pickup":
        return create_pickup(args["order_id"])
    if tool_name == "update_order_status":
        return apply_tag(args["order_id"], args["tag"])
    if tool_name == "confirm_cod_order":
        return send_cod_confirmation(args["order_id"])
    return {"error": "unknown action"}


def _is_waiting_for_photo(state: AgentState) -> bool:
    """True while we need a photo and don't have a good one yet."""
    return state.get("photo_required") is True and state.get("photo_valid") is False


def _has_words(text: str) -> bool:
    """True if the message has real words, not just an order id or a link."""
    without_links = PHOTO_URL.sub(" ", text)
    words = [w for w in re.findall(r"[A-Za-z]{2,}", without_links) if w.lower() not in ("ord", "https", "http")]
    return len(words) >= 2


def make_nodes(llm, check_date: date | None = None) -> dict:
    """Create the node functions. `llm` is used by classify; `check_date` fixes "today" for eligibility."""

    def classify(state: AgentState) -> dict:
        """LLM step: understand the latest customer message, then decide what we still need."""
        text = state["messages"][-1].content
        intent = classify_message(text, llm)
        photo = PHOTO_URL.search(text)

        # A policy question is only a side question. Return early, so the open request
        # (order id, reason, pending approval) stays in memory.
        if intent.intent == "POLICY_QUESTION":
            return {"status": "policy_question", "language": intent.language}

        no_request = intent.intent in ("OTHER", "COMPLAINT")  # small talk or anger, nothing to do yet

        # While the team is reviewing a request, "thanks" or "where is my order?" must not erase it.
        if state.get("pending_action") and (no_request or intent.intent == "ORDER_STATUS"):
            return {"status": "awaiting_approval"}

        # We asked for a photo and got something else ("ok", a PDF link): ask again, keep the request.
        if _is_waiting_for_photo(state) and no_request and photo is None and intent.order_id is None:
            finding = "I still need the photo to continue."
            if "http" in text.lower():
                finding = "That link is not a photo. Please send a jpg, png or webp image."
            return {"status": "need_photo", "photo_finding": finding}

        # An angry message without a request: say sorry, and keep any open request.
        if intent.intent == "COMPLAINT" and photo is None and intent.order_id is None:
            return {"status": "complaint", "language": intent.language}

        # Guardrail: never trust the LLM's order id without checking it.
        new_order_id = intent.order_id
        bad_order_id = state.get("input_problem") == "bad_order_id"
        if new_order_id and not order_id_is_in_text(new_order_id, text):
            new_order_id = None  # the LLM made it up
        if new_order_id and not is_valid_order_id(new_order_id):
            bad_order_id = True
        if bad_order_id:
            new_order_id = None
            if no_request or intent.intent == "ORDER_STATUS":
                return {"status": "bad_order_id"}  # keep the open request, only ask for the id again

        # A short follow-up like "ORD-10231" or a photo link continues the earlier request.
        # The LLM may label a bare order number as ORDER_STATUS, so we also check for real words.
        request_is_open = state.get("flow_type") in ("RETURN", "EXCHANGE")
        if state.get("flow_type") == "COD" and state.get("status") in ("need_order_id", "bad_order_id"):
            request_is_open = True
        has_new_info = new_order_id is not None or photo is not None
        is_short = no_request or not _has_words(text)
        follow_up = request_is_open and has_new_info and is_short
        # Reuse the earlier order id ONLY while that request is still open (follow-up, or we asked
        # for its photo). A brand-new request without an id must ask for it, never guess.
        continuing = follow_up or _is_waiting_for_photo(state)
        order_id = new_order_id or (state.get("order_id") if continuing else None)
        same_order = order_id is not None and order_id == state.get("order_id")
        update = {
            **PER_REQUEST_FIELDS,
            "intent": state.get("intent") if follow_up else intent.intent,
            "flow_type": state.get("flow_type") if follow_up else intent.flow_type,
            "request_type": state.get("request_type") if follow_up else intent.request_type,
            "reason": intent.reason or (state.get("reason") if same_order or follow_up else None),
            # a bare "ORD-10003" or photo link has no words to judge, so keep the earlier language
            "language": intent.language if _has_words(text) else state.get("language", intent.language),
            "order_id": order_id,
            "photo_url": photo.group(0) if photo else (state.get("photo_url") if same_order else None),
        }
        needs_order = update["flow_type"] in ("RETURN", "EXCHANGE", "COD") or update["intent"] == "ORDER_STATUS"
        if bad_order_id:
            update["order_id"] = None
            update["status"] = "bad_order_id"
        elif needs_order and not order_id:
            update["status"] = "need_order_id"
        elif not needs_order:
            update["status"] = "help"
        return update

    def search_policy_node(state: AgentState) -> dict:
        """RAG step: find the policy text that answers the customer's question."""
        question = state["messages"][-1].content
        results = search_policy(question)

        # Memory: "how many days do I have?" after talking about an order means that order's category.
        order = state.get("order")
        only_general = len(results) == 1 and results[0]["title"] == "all categories"
        if order and only_general:
            results = search_policy(order["category"])

        if not results:
            return {"policy_text": None, "status": "policy_not_found"}

        texts = []
        for result in results:
            texts.append(result["text"])
        return {"policy_text": " ".join(texts), "status": "policy_answer"}

    def lookup(state: AgentState) -> dict:
        """Python step: find the order and make sure it belongs to this customer."""
        order = find_order(state["order_id"])
        if order is None:
            return {"status": "not_found"}
        phone = normalize_phone(state.get("customer_phone") or "")
        if phone and order["customer_phone"] != phone:
            return {"status": "not_your_order"}  # privacy: never show someone else's order
        order = {**order, "order_status": mock.current_status(order)}
        return {"order": order, "status": "order_status" if state.get("intent") == "ORDER_STATUS" else None}

    def check_eligibility(state: AgentState) -> dict:
        """Python step: the return policy decides (dates are computed inside the tool)."""
        args = {"order_id": state["order_id"], "request_type": state.get("request_type") or "return",
                "reason": state.get("reason") or ""}
        if check_date:
            args["today"] = check_date.isoformat()
        result = json.loads(check_return_eligibility.invoke(args))
        return {
            "is_eligible": result["eligible"],
            "eligibility_status": result["eligibility_status"],
            "eligibility_reason": result["eligibility_reason"],
            "photo_required": result.get("photo_required", False),
            "refund_amount_inr": result.get("refund_amount_inr", 0),
            "status": "not_eligible" if result["eligibility_status"] in ("not_eligible", "not_found") else None,
        }

    def check_photo(state: AgentState) -> dict:
        """Python step: we need a usable photo before a damaged / wrong-item request goes to the team."""
        if not state.get("photo_url"):
            return {"photo_valid": False, "photo_finding": "", "status": "need_photo"}
        result = inspect_photo(state["photo_url"], state.get("reason") or "")
        return {"photo_valid": result["valid"], "photo_finding": result["finding"],
                "status": None if result["valid"] else "need_photo"}

    def cod_step(state: AgentState) -> dict:
        """Python step: turn a COD yes / no (or an agent-started outreach) into a pending action."""
        order = state["order"]
        if order["payment_mode"] != "COD" or order["order_status"] not in ("placed", "confirmed"):
            return {"status": "cod_not_applicable"}
        if state.get("trigger") == "cod_outreach":
            action = {"tool": "confirm_cod_order", "args": {"order_id": state["order_id"]}}
        else:
            tag = "COD-Confirmed" if state.get("intent") == "CONFIRM_COD" else "COD-Cancelled"
            action = {"tool": "update_order_status", "args": {"order_id": state["order_id"], "tag": tag}}
        return {"pending_action": {**action, "approver": "ops_executive",
                                   "summary": f"{action['tool']} {action['args']}"}}

    def prepare_approval(state: AgentState) -> dict:
        """Write down the risky action and who must approve it. Nothing runs here."""
        action = state.get("pending_action")
        if action is None:  # return / exchange: the risky step is booking the pickup
            approver = "ops_executive"
            if state.get("eligibility_status") == "needs_exception":
                approver = "founder"  # breaking the written policy: founder only
            request_type = state.get("request_type") or "return"
            reason = state.get("reason") or "not given"
            photo = state.get("photo_url") or "not needed"
            refund = state.get("refund_amount_inr") or 0
            summary = (f"{request_type} {state['order_id']}: {state.get('eligibility_reason')}; "
                       f"reason: {reason}; refund Rs {refund}; photo {photo}")
            action = {
                "tool": "book_reverse_pickup",
                "args": {"order_id": state["order_id"]},
                "approver": approver,
                "summary": summary,
            }
        return {"pending_action": action, "approved": False, "rejection_note": None,
                "status": "awaiting_approval"}

    def execute(state: AgentState) -> dict:
        """Run the approved risky tool. Only reachable after a human set approved=True."""
        action = state["pending_action"]
        # Last safety check: without a human "yes", or for an unknown tool, do nothing.
        if state.get("approved") is not True or action["tool"] not in NEEDS_APPROVAL:
            return {"action_result": {"error": "this action was not approved"}, "pending_action": None,
                    "approved": False, "status": "action_failed"}
        result = run_risky_tool(action["tool"], action["args"])
        if action["tool"] == "book_reverse_pickup" and result.get("booked"):
            tag = "Exchange-Initiated" if state.get("request_type") == "exchange" else "Return-Initiated"
            tag_result = apply_tag(state["order_id"], tag)
            if not tag_result["updated"]:  # the pickup is booked, so only the team needs to know
                result = {**result, "team_warning": tag_result["error"]}
        ok = result.get("booked") or result.get("updated") or result.get("status") == "sent"
        return {"action_result": result, "pending_action": None, "approved": False,
                "status": "approved_done" if ok else "action_failed"}

    def reply(state: AgentState) -> dict:
        """Write the customer message for the current status (templates, no invented facts)."""
        return {"messages": [AIMessage(content=render_reply(state))]}

    return {
        "classify": classify, "search_policy": search_policy_node, "lookup": lookup, "check_eligibility": check_eligibility,
        "check_photo": check_photo, "cod_step": cod_step, "prepare_approval": prepare_approval,
        "execute": execute, "reply": reply,
    }
