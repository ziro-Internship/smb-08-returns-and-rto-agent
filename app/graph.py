"""The agent graph: guardrails, human approval, routing and wiring of the workflow in DESIGN.md.

    START --> check_input --> classify --> lookup --> check_eligibility --> check_photo --> prepare_approval
                  |              |            |                                                  |
                  |              |            +--> cod_step -------------------------------------+
                  |              +--> search_policy (RAG) --> reply                              v
                  +--> reply (bad message)                                                     reply
                                                                                                 v
                          reply <-- execute <-- yes -- approval_gate: interrupt() waits for a human
                          reply <------------- no ----------+

The other node functions live in app/nodes.py.
"""
from __future__ import annotations

import os
from datetime import date

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.config import load_config
from app.guardrails import find_input_problem, is_wrong_number
from app.llm import get_llm
from app.nodes import PER_REQUEST_FIELDS, make_nodes
from app.state import AgentState
from app.tracing import get_callbacks, session_name


# ---------------- guardrail and human approval (Day 11) ----------------

def check_input(state: AgentState) -> dict:
    """Input guardrail: check the message in plain Python before the LLM or any lookup sees it."""
    text = state["messages"][-1].content
    problem = find_input_problem(text)
    if problem in ("invalid_message", "many_orders"):
        return {"input_problem": problem, "status": problem}
    # We asked for the order number and got only "123": that is a wrong order number.
    if state.get("status") in ("need_order_id", "bad_order_id") and is_wrong_number(text):
        problem = "bad_order_id"
    return {"input_problem": problem}


def approval_gate(state: AgentState) -> dict:
    """Pause the graph with interrupt() until a human answers with Command(resume=...)."""
    action = state["pending_action"]
    decision = interrupt({
        "order_id": state.get("order_id"),
        "reason": state.get("reason"),
        "photo_valid": state.get("photo_valid"),
        "tool": action["tool"],
        "approver": action["approver"],
        "summary": action["summary"],
    })

    # The code below runs only after a human has answered.
    if action["approver"] == "founder" and decision.get("reviewer") != "founder":
        return {"approved": False}  # wrong person: pending_action stays, so we pause again
    if decision.get("approved") is True:
        return {"approved": True}
    return {"approved": False, "pending_action": None, "status": "rejected_by_team",
            "rejection_note": decision.get("note")}


# ---------------- routing: small functions that only read the state and name the next node ----------------

def route_start(state: AgentState) -> str:
    """Agent-started COD outreach skips classify; customer messages are checked first."""
    return "lookup" if state.get("trigger") == "cod_outreach" else "check_input"


def after_input(state: AgentState) -> str:
    """An empty or far too long message, or one about many orders, never reaches the LLM."""
    if state.get("input_problem") in ("invalid_message", "many_orders"):
        return "reply"
    return "classify"


def after_classify(state: AgentState) -> str:
    """No order id yet, or nothing we handle: answer straight away. Otherwise find the order."""
    if state.get("status") == "policy_question":
        return "search_policy"
    if state.get("status") in ("need_order_id", "bad_order_id", "need_photo", "awaiting_approval", "complaint", "help"):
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
    return "check_photo" if state.get("photo_required") else "prepare_approval"


def after_photo(state: AgentState) -> str:
    return "reply" if state.get("status") == "need_photo" else "prepare_approval"


def after_cod(state: AgentState) -> str:
    """COD flow: confirm / cancel goes to approval, unless COD doesn't apply to this order."""
    return "reply" if state.get("status") == "cod_not_applicable" else "prepare_approval"


def after_gate(state: AgentState) -> str:
    """Yes: execute. Wrong reviewer: pause again. No: tell the customer."""
    if state.get("approved") is True:
        return "execute"
    if state.get("pending_action"):
        return "approval_gate"
    return "reply"


def after_reply(state: AgentState) -> str:
    """While an action still waits for the team, go to the pause. Otherwise this turn is finished."""
    if state.get("pending_action"):
        return "approval_gate"
    return END


# ---------------- wiring ----------------

def build_graph(llm=None, checkpointer=None, today: date | None = None):
    """Build and compile the graph. `today` (or AGENT_TODAY in .env) fixes the date for eligibility."""
    load_config()  # a mistake in the shop's settings stops the program here, not during a chat
    env_today = os.getenv("AGENT_TODAY", "").strip()
    check_date = today or (date.fromisoformat(env_today) if env_today else None)
    nodes = make_nodes(llm or get_llm(), check_date)

    g = StateGraph(AgentState)
    for name, node in nodes.items():
        g.add_node(name, node)
    g.add_node("check_input", check_input)
    g.add_node("approval_gate", approval_gate)

    g.add_conditional_edges(START, route_start, ["check_input", "lookup"])
    g.add_conditional_edges("check_input", after_input, ["reply", "classify"])
    g.add_conditional_edges("classify", after_classify, ["reply", "lookup", "search_policy"])
    g.add_edge("search_policy", "reply")
    g.add_conditional_edges("lookup", after_lookup, ["reply", "cod_step", "check_eligibility"])
    g.add_conditional_edges("check_eligibility", after_eligibility, ["reply", "check_photo", "prepare_approval"])
    g.add_conditional_edges("check_photo", after_photo, ["reply", "prepare_approval"])
    g.add_conditional_edges("cod_step", after_cod, ["reply", "prepare_approval"])
    g.add_edge("prepare_approval", "reply")  # tell the customer first, then pause
    g.add_conditional_edges("approval_gate", after_gate, ["execute", "approval_gate", "reply"])
    g.add_edge("execute", "reply")
    g.add_conditional_edges("reply", after_reply, ["approval_gate", END])

    # Memory (Day 10): MemorySaver keeps the state of every thread_id between messages.
    if checkpointer is None:
        checkpointer = MemorySaver()
    return g.compile(checkpointer=checkpointer)


# ---------------- helpers used by the API, the CLI and the tests ----------------

def _config(thread_id: str) -> dict:
    """The thread id for the memory, plus Langfuse tracing when it is switched on (Day 15)."""
    code_name = session_name(thread_id)  # the real thread id contains a phone number, so traces never get it
    return {
        "configurable": {"thread_id": thread_id},
        "callbacks": get_callbacks(),
        "metadata": {"langfuse_session_id": code_name, "thread_id": code_name},
        "run_name": "returns-agent",
    }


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


def approve(graph, thread_id: str, reviewer: str = "ops_executive") -> dict:
    """A human says YES: resume the paused graph, which runs the action and replies."""
    decision = {"approved": True, "reviewer": reviewer}
    return graph.invoke(Command(resume=decision), _config(thread_id))


def reject(graph, thread_id: str, reviewer: str = "ops_executive", note: str | None = None) -> dict:
    """A human says NO: resume the paused graph, which drops the action and tells the customer."""
    decision = {"approved": False, "reviewer": reviewer, "note": note}
    return graph.invoke(Command(resume=decision), _config(thread_id))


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
            approver = out["pending_action"]["approver"]
            print(f"[team] Needs approval by {approver}: {out['pending_action']['summary']}")
            answer = input("[team] Approve? (y/n) ").strip().lower()
            if answer == "y":
                out = approve(graph, thread, reviewer=approver)
            else:
                note = input("[team] Reason for the customer (optional): ").strip()
                out = reject(graph, thread, reviewer=approver, note=note)
            print(out["messages"][-1].content)
