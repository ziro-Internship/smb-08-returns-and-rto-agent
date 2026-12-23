"""The agent graph (Day 9): routing and wiring of the workflow in DESIGN.md.

    START --> classify --+--> lookup --+--> check_eligibility --> check_photo --> approval_gate --> reply --> END
          |              |             |                                                |
          |              |             +--> cod_step ---------------------------------->+
          |              +--> search_policy (RAG: general policy questions) --> reply
          |              +--> reply (help / need order id)                    approved? v
          +--> lookup (agent-started COD outreach)                               execute --> reply

The node functions live in app/nodes.py; this file only decides WHICH node runs next.
"""
from __future__ import annotations

import os
from datetime import date

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.llm import get_llm
from app.nodes import PER_REQUEST_FIELDS, make_nodes
from app.state import AgentState


# ---------------- routing: small functions that only read the state and name the next node ----------------

def route_start(state: AgentState) -> str:
    """Agent-started COD outreach skips classify; customer messages are classified first."""
    return "lookup" if state.get("trigger") == "cod_outreach" else "classify"


def after_classify(state: AgentState) -> str:
    """No order id yet, or nothing we handle: answer straight away. Otherwise find the order."""
    if state.get("status") == "policy_question":
        return "search_policy"
    if state.get("status") in ("need_order_id", "help"):
        return "reply"
    return "lookup"


def after_lookup(state: AgentState) -> str:
    """Problem with the order (or a status question): reply. Else split into the COD or RETURN flow."""
    if state.get("status"):  # not_found / not_your_order / order_status
        return "reply"
    return "cod_step" if state.get("flow_type") == "COD" else "check_eligibility"


def after_eligibility(state: AgentState) -> str:
    """RETURN flow: refuse if not eligible; ask for a photo if the reason needs one; else go to approval."""
    if state.get("status") == "not_eligible":
        return "reply"
    return "check_photo" if state.get("photo_required") else "approval_gate"


def after_photo(state: AgentState) -> str:
    return "reply" if state.get("status") == "need_photo" else "approval_gate"


def after_cod(state: AgentState) -> str:
    """COD flow: confirm / cancel goes to approval, unless COD doesn't apply to this order."""
    return "reply" if state.get("status") == "cod_not_applicable" else "approval_gate"


def after_gate(state: AgentState) -> str:
    """Only a human's approved=True leads to execute; otherwise we tell the customer it's with the team."""
    return "execute" if state.get("approved") else "reply"


# ---------------- wiring ----------------

def build_graph(llm=None, checkpointer=None, today: date | None = None):
    """Build and compile the graph. `today` (or AGENT_TODAY in .env) fixes the date for eligibility."""
    env_today = os.getenv("AGENT_TODAY", "").strip()
    check_date = today or (date.fromisoformat(env_today) if env_today else None)
    nodes = make_nodes(llm or get_llm(), check_date)

    g = StateGraph(AgentState)
    for name, node in nodes.items():
        g.add_node(name, node)

    g.add_conditional_edges(START, route_start, ["classify", "lookup"])
    g.add_conditional_edges("classify", after_classify, ["reply", "lookup", "search_policy"])
    g.add_edge("search_policy", "reply")
    g.add_conditional_edges("lookup", after_lookup, ["reply", "cod_step", "check_eligibility"])
    g.add_conditional_edges("check_eligibility", after_eligibility, ["reply", "check_photo", "approval_gate"])
    g.add_conditional_edges("check_photo", after_photo, ["reply", "approval_gate"])
    g.add_conditional_edges("cod_step", after_cod, ["reply", "approval_gate"])
    g.add_conditional_edges("approval_gate", after_gate, ["execute", "reply"])
    g.add_edge("execute", "reply")
    g.add_edge("reply", END)

    # Memory (Day 10): MemorySaver keeps the state of every thread_id between messages.
    if checkpointer is None:
        checkpointer = MemorySaver()
    return g.compile(checkpointer=checkpointer)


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
    state = {"trigger": "cod_outreach", "intent": "SEND_COD_CONFIRMATION", "flow_type": "COD",
             "order_id": order_id, **PER_REQUEST_FIELDS, "language": "english"}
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
    print("Chat as a customer (Ctrl+C to stop). Try: 'I want to exchange ORD-10003, the size is too small'")
    while True:
        out = chat(graph, thread, input("> "))
        print(out["messages"][-1].content)
        if out.get("pending_action"):
            print(f"[team] Needs approval by {out['pending_action']['approver']}: {out['pending_action']['summary']}")
            answer = input("[team] Approve? (y/n) ").strip().lower()
            out = approve(graph, thread) if answer == "y" else reject(graph, thread)
            print(out["messages"][-1].content)
