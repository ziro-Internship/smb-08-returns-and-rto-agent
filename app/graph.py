"""The agent graph (Day 9): our fixed workflow from DESIGN.md, wired in LangGraph.

    START --> classify --+--> lookup --+--> check_eligibility --> check_photo --> approval_gate --> reply --> END
          |              |             |                                                |
          |              |             +--> cod_step ---------------------------------->+
          |              +--> reply (help / need order id)                    approved? v
          +--> lookup (agent-started COD outreach)                               execute --> reply

- classify:          the LLM turns the customer's message into intent / order_id / reason (Day 8).
- lookup, check_*:   plain Python tools. Dates and policy are NEVER decided by the LLM.
- approval_gate:     risky tools stop here. Today a human resumes with approve()/reject();
                     on Day 11 this becomes a real LangGraph interrupt().
- execute:           runs the approved risky tool (pickup, status change, COD message).
- reply:             writes the customer message from fixed templates (app/replies.py).
"""
from __future__ import annotations

import json
import os
import re
from datetime import date

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.llm import get_llm
from app.prompts.agent_llm import classify_message
from app.replies import render_reply
from app.state import AgentState
from app.tools import mock_services as mock
from app.tools.data import find_order, normalize_phone
from app.tools.eligibility import check_return_eligibility
from app.tools.logistics import create_pickup
from app.tools.messaging import send_cod_confirmation
from app.tools.photos import inspect_photo
from app.tools.shopify import apply_tag

PHOTO_URL = re.compile(r"https?://\S+\.(?:jpe?g|png|webp)\b", re.IGNORECASE)

# Fields worked out fresh for every new customer message (so old answers never leak into a new request).
PER_REQUEST_FIELDS = {
    "order": None, "is_eligible": None, "eligibility_status": None, "eligibility_reason": None,
    "photo_required": None, "photo_valid": None, "photo_finding": None, "refund_amount_inr": None,
    "pending_action": None, "approved": False, "action_result": None, "status": None,
}

# Which function runs each risky tool after approval.
RISKY_ACTIONS = {
    "book_reverse_pickup": lambda args: create_pickup(args["order_id"]),
    "update_order_status": lambda args: apply_tag(args["order_id"], args["tag"]),
    "confirm_cod_order": lambda args: send_cod_confirmation(args["order_id"]),
}


def _has_words(text: str) -> bool:
    """True if the message has real words, not just an order id or a link."""
    without_links = PHOTO_URL.sub(" ", text)
    words = [w for w in re.findall(r"[A-Za-z]{2,}", without_links) if w.lower() not in ("ord", "https", "http")]
    return len(words) >= 2


def build_graph(llm=None, checkpointer=None, today: date | None = None):
    """Build and compile the graph. `today` fixes the date for eligibility (tests and demos)."""
    llm = llm or get_llm()
    env_today = os.getenv("AGENT_TODAY", "").strip()
    check_date = today or (date.fromisoformat(env_today) if env_today else None)

    # ---------------- nodes: each returns only the keys it changes ----------------

    def classify(state: AgentState) -> dict:
        """LLM step: understand the latest customer message, then decide what we still need."""
        text = state["messages"][-1].content
        intent = classify_message(text, llm)
        photo = PHOTO_URL.search(text)

        # A short follow-up like "ORD-10231" or a photo link continues the earlier request.
        follow_up = intent.intent == "OTHER" and state.get("flow_type") in ("RETURN", "EXCHANGE") \
            and (intent.order_id or photo)
        # Reuse the earlier order id ONLY while that request is still open (follow-up, or we asked
        # for its photo). A brand-new request without an id must ask for it, never guess.
        continuing = follow_up or state.get("status") == "need_photo"
        order_id = intent.order_id or (state.get("order_id") if continuing else None)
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
        if needs_order and not order_id:
            update["status"] = "need_order_id"
        elif not needs_order:
            update["status"] = "help"
        return update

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

    def approval_gate(state: AgentState) -> dict:
        """Risky actions stop here until a human approves (Day 11: interrupt())."""
        if state.get("approved") and state.get("pending_action"):
            return {}  # a human said yes: go on to execute
        action = state.get("pending_action")
        if action is None:  # return / exchange: the risky step is booking the pickup
            exception = state.get("eligibility_status") == "needs_exception"
            action = {
                "tool": "book_reverse_pickup",
                "args": {"order_id": state["order_id"]},
                "approver": "founder" if exception else "ops_executive",  # policy exceptions: founder only
                "summary": (f"{state.get('request_type') or 'return'} {state['order_id']}: "
                            f"{state.get('eligibility_reason')}; refund Rs {state.get('refund_amount_inr', 0)}; "
                            f"photo {state.get('photo_url') or 'not needed'}"),
            }
        return {"pending_action": action, "approved": False, "status": "awaiting_approval"}

    def execute(state: AgentState) -> dict:
        """Run the approved risky tool. Only reachable after a human set approved=True."""
        action = state["pending_action"]
        result = RISKY_ACTIONS[action["tool"]](action["args"])
        if action["tool"] == "book_reverse_pickup" and result.get("booked"):
            tag = "Exchange-Initiated" if state.get("request_type") == "exchange" else "Return-Initiated"
            apply_tag(state["order_id"], tag)
        ok = result.get("booked") or result.get("updated") or result.get("status") == "sent"
        return {"action_result": result, "pending_action": None, "approved": False,
                "status": "approved_done" if ok else "action_failed"}

    def reply(state: AgentState) -> dict:
        """Write the customer message for the current status (templates, no invented facts)."""
        return {"messages": [AIMessage(content=render_reply(state))]}

    # ---------------- routing: small functions that only read the state ----------------

    def route_start(state: AgentState) -> str:
        """Agent-started COD outreach skips classify; customer messages are classified first."""
        return "lookup" if state.get("trigger") == "cod_outreach" else "classify"

    def after_classify(state: AgentState) -> str:
        return "reply" if state.get("status") in ("need_order_id", "help") else "lookup"

    def after_lookup(state: AgentState) -> str:
        if state.get("status"):  # not_found / not_your_order / order_status
            return "reply"
        return "cod_step" if state.get("flow_type") == "COD" else "check_eligibility"

    def after_eligibility(state: AgentState) -> str:
        if state.get("status") == "not_eligible":
            return "reply"
        return "check_photo" if state.get("photo_required") else "approval_gate"

    def after_photo(state: AgentState) -> str:
        return "reply" if state.get("status") == "need_photo" else "approval_gate"

    def after_cod(state: AgentState) -> str:
        return "reply" if state.get("status") == "cod_not_applicable" else "approval_gate"

    def after_gate(state: AgentState) -> str:
        return "execute" if state.get("approved") else "reply"

    # ---------------- wiring ----------------
    g = StateGraph(AgentState)
    for name, node in [("classify", classify), ("lookup", lookup), ("check_eligibility", check_eligibility),
                       ("check_photo", check_photo), ("cod_step", cod_step), ("approval_gate", approval_gate),
                       ("execute", execute), ("reply", reply)]:
        g.add_node(name, node)

    g.add_conditional_edges(START, route_start, ["classify", "lookup"])
    g.add_conditional_edges("classify", after_classify, ["reply", "lookup"])
    g.add_conditional_edges("lookup", after_lookup, ["reply", "cod_step", "check_eligibility"])
    g.add_conditional_edges("check_eligibility", after_eligibility, ["reply", "check_photo", "approval_gate"])
    g.add_conditional_edges("check_photo", after_photo, ["reply", "approval_gate"])
    g.add_conditional_edges("cod_step", after_cod, ["reply", "approval_gate"])
    g.add_conditional_edges("approval_gate", after_gate, ["execute", "reply"])
    g.add_edge("execute", "reply")
    g.add_edge("reply", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())


# ---------------- helpers used by the API, the CLI and the tests ----------------

def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def chat(graph, thread_id: str, text: str, customer_phone: str | None = None) -> dict:
    """Send one customer message through the graph and return the final state."""
    update: dict = {"messages": [HumanMessage(content=text)], "trigger": "customer_message"}
    if customer_phone:
        update["customer_phone"] = customer_phone
    return graph.invoke(update, _config(thread_id))


def start_cod_outreach(graph, order_id: str) -> dict:
    """Agent-started job 2: prepare a COD confirmation for a new order (waits for approval)."""
    state = {"trigger": "cod_outreach", "intent": "SEND_COD_CONFIRMATION", "flow_type": "COD", "order_id": order_id,
             **PER_REQUEST_FIELDS, "language": "english"}
    return graph.invoke(state, _config(f"cod-{order_id}"))


def approve(graph, thread_id: str) -> dict:
    """A human says YES to the pending action: run it, then reply to the customer."""
    graph.update_state(_config(thread_id), {"approved": True}, as_node="approval_gate")
    return graph.invoke(None, _config(thread_id))


def reject(graph, thread_id: str) -> dict:
    """A human says NO: drop the pending action and tell the customer."""
    graph.update_state(_config(thread_id), {"pending_action": None, "approved": False,
                                            "status": "rejected_by_team"}, as_node="execute")
    return graph.invoke(None, _config(thread_id))


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    graph = build_graph()
    thread = "cli"
    print("Chat as a customer (Ctrl+C to stop). Try: 'ORD-10001 return karna hai, size chhota hai'")
    while True:
        out = chat(graph, thread, input("> "))
        print(out["messages"][-1].content)
        if out.get("pending_action"):
            print(f"[team] Needs approval by {out['pending_action']['approver']}: {out['pending_action']['summary']}")
            out = approve(graph, thread) if input("[team] Approve? (y/n) ").strip().lower() == "y" else reject(graph, thread)
            print(out["messages"][-1].content)
