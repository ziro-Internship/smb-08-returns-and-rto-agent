"""HTTP API for the agent. Run: uvicorn app.api:app --reload

- POST /webhook: Telegram sends customer messages and the team's button clicks here (Day 12).
- POST /chat and /approve: the same agent without Telegram, for local testing.
"""
import hmac
import os
from typing import Literal

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

load_dotenv()  # before building the graph, so LLM_MODEL and AGENT_TODAY are read

from app.graph import approve as approve_action  # noqa: E402
from app.graph import build_graph, chat as chat_turn, reject as reject_action  # noqa: E402
from app.telegram_bot import handle_update  # noqa: E402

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


def _block_telegram_thread(thread_id: str) -> None:
    """Telegram chats are approved only with the buttons in Telegram, never through /chat or /approve."""
    if thread_id.startswith("telegram-"):
        raise HTTPException(status_code=403, detail="Use Telegram for this conversation.")


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/chat")
def chat(body: ChatIn):
    _block_telegram_thread(body.thread_id)
    return _out(chat_turn(graph, body.thread_id, body.message, body.customer_phone))


@app.post("/approve")
def approve(body: ApproveIn):
    _block_telegram_thread(body.thread_id)
    state = graph.get_state({"configurable": {"thread_id": body.thread_id}}).values
    if not state.get("pending_action"):
        return {"reply": "Nothing is waiting for approval.", "status": state.get("status"), "pending_action": None}
    if body.approve:
        out = approve_action(graph, body.thread_id, body.reviewer)
    else:
        out = reject_action(graph, body.thread_id, body.reviewer, body.note)
    return _out(out)


@app.post("/webhook")
def webhook(update: dict, background: BackgroundTasks,
            x_telegram_bot_api_secret_token: str = Header(default="")):
    """Receive one Telegram update. Answer 200 at once and do the work after, so Telegram doesn't retry."""
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    received = x_telegram_bot_api_secret_token
    if not secret or not hmac.compare_digest(received.encode(), secret.encode()):
        raise HTTPException(status_code=403, detail="Wrong webhook secret.")
    background.add_task(handle_update, graph, update)
    return {"ok": True}
