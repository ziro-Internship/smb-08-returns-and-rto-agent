"""HTTP API for the agent (Day 12 will add Telegram on top). Run: uvicorn app.api:app --reload"""
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel, Field

load_dotenv()  # before building the graph, so LLM_MODEL and AGENT_TODAY are read

from app.graph import approve as approve_action  # noqa: E402
from app.graph import build_graph, chat as chat_turn, reject as reject_action  # noqa: E402

app = FastAPI(title="Returns & RTO Agent API")
graph = build_graph()


class ChatIn(BaseModel):
    thread_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)
    customer_phone: str | None = Field(default=None, max_length=20)


class ApproveIn(BaseModel):
    thread_id: str = Field(min_length=1, max_length=100)
    approve: bool
    reviewer: Literal["ops_executive", "founder"] = "ops_executive"
    note: str | None = Field(default=None, max_length=300)  # reason for a "no"


def _out(state: dict) -> dict:
    """What the API returns: the reply, plus any action waiting for a human."""
    return {"reply": state["messages"][-1].content, "status": state.get("status"),
            "pending_action": state.get("pending_action")}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/chat")
def chat(body: ChatIn):
    return _out(chat_turn(graph, body.thread_id, body.message, body.customer_phone))


@app.post("/approve")
def approve(body: ApproveIn):
    state = graph.get_state({"configurable": {"thread_id": body.thread_id}}).values
    if not state.get("pending_action"):
        return {"reply": "Nothing is waiting for approval.", "status": state.get("status"), "pending_action": None}
    if body.approve:
        out = approve_action(graph, body.thread_id, body.reviewer)
    else:
        out = reject_action(graph, body.thread_id, body.reviewer, body.note)
    return _out(out)
