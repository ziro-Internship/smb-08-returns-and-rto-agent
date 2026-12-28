"""The agent's state (Day 9): everything the graph remembers about one customer conversation.

Every node reads this dict and returns ONLY the keys it changes; LangGraph merges them in.
The checkpointer saves it per thread_id, so a customer can come back later and continue.
"""
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

FlowType = Literal["RETURN", "EXCHANGE", "COD", "OTHER"]

# What stage the conversation is at. The reply node turns this into a message for the customer.
Status = Literal[
    "need_order_id",       # we can't continue without an order number
    "not_found",           # that order doesn't exist
    "not_your_order",      # the order belongs to a different phone number
    "not_eligible",        # policy says no (window, category, exchange rules)
    "need_photo",          # damaged / wrong item: waiting for a (better) photo
    "awaiting_approval",   # a risky action is waiting for a human "yes"
    "approved_done",       # human said yes and the action ran
    "action_failed",       # human said yes but the tool refused (e.g. pincode not serviceable)
    "rejected_by_team",    # human said no
    "order_status",        # customer asked where their order is
    "cod_not_applicable",  # COD reply about a prepaid or already-closed order
    "policy_question",     # general question about the rules: search the policy next
    "policy_answer",       # we found the answer in the policy
    "policy_not_found",    # the policy says nothing about this
    "invalid_message",     # empty or far too long
    "bad_order_id",        # the order number has the wrong format
    "many_orders",         # two or more orders in one message
    "complaint",           # angry or unhappy, but no clear request
    "help",                # message we couldn't place
]


class AgentState(TypedDict, total=False):
    # --- how this run started: a customer message, or the agent starting a COD confirmation ---
    trigger: Literal["customer_message", "cod_outreach"]

    # --- conversation ---
    messages: Annotated[list[BaseMessage], add_messages]  # chat history; add_messages APPENDS, never replaces
    customer_phone: str | None                            # who this thread belongs to (from the chat channel)
    language: Literal["english", "hinglish"]

    # --- what the customer wants (set by the classify node, from the LLM) ---
    intent: str | None
    flow_type: FlowType | None
    order_id: str | None
    reason: str | None
    request_type: Literal["return", "exchange"] | None
    photo_url: str | None

    # --- facts from the tools (set by Python nodes only, never by the LLM) ---
    order: dict | None
    is_eligible: bool | None
    eligibility_status: str | None   # eligible / not_eligible / needs_exception
    eligibility_reason: str | None
    photo_required: bool | None
    photo_valid: bool | None
    photo_finding: str | None
    refund_amount_inr: int | None
    policy_text: str | None          # text found by the policy search (Day 10)

    # --- guardrails (Day 11) ---
    input_problem: str | None        # what check_input found: invalid_message / bad_order_id / many_orders / None

    # --- human approval (set only from the reviewer's answer to interrupt()) ---
    pending_action: dict[str, Any] | None   # {"tool": ..., "args": ..., "approver": ..., "summary": ...}
    approved: bool | None
    rejection_note: str | None              # why the team said no (shown to the customer)
    action_result: dict | None              # what the risky tool returned after approval

    # --- where we are ---
    status: Status | None
