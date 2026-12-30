"""HTTP API for the agent. Run: uvicorn app.api:app --reload

- POST /webhook: Telegram sends customer messages and the team's button clicks here (Day 12).
- POST /chat and /approve: the same agent without Telegram. They need the X-API-Key header (Day 16).
- GET /: a small page for visitors. GET /health: the host checks this to see if we are alive.
"""
import hmac
import html
import os
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

load_dotenv()  # before building the graph, so LLM_MODEL and AGENT_TODAY are read

from app.graph import approve as approve_action  # noqa: E402
from app.graph import build_graph, chat as chat_turn, reject as reject_action  # noqa: E402
from app.config import load_config  # noqa: E402
from app.storage import close_storage, database_is_ok, open_checkpointer  # noqa: E402
from app.telegram_bot import connect_webhook, handle_update  # noqa: E402

graph = build_graph(checkpointer=open_checkpointer())
bot = {"username": ""}  # filled when the server starts


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Before yield: runs once when the server starts. After yield: runs when it stops."""
    bot["username"] = connect_webhook()
    yield
    close_storage()


app = FastAPI(title="Returns & RTO Agent API", lifespan=lifespan)

HOME_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Returns & RTO Agent</title>
<style>
body { font-family: system-ui, sans-serif; max-width: 640px; margin: 48px auto; padding: 0 20px;
       line-height: 1.6; color: #16262b; background: #f6f8f8; }
code { background: #dfe8ea; padding: 2px 6px; border-radius: 4px; overflow-wrap: anywhere; }
a { color: #0d6b48; }
li { margin-bottom: 10px; }
</style>
</head>
<body>
<h1>Returns & RTO Agent</h1>
<p>It checks return requests for small online brands. A human approves every pickup before it is booked.</p>
<p>Demo shop: SHOP_NAME</p>
<p>BOT_LINK</p>
<h2>Try it</h2>
<ol>
<li>Send <code>/login 9999900003</code></li>
<li>Send <code>I want to return ORD-10003, it came damaged</code></li>
<li>Send any photo that has no private details. Our team sees it and answers when somebody is online.</li>
<li>To start again, send <code>/reset</code></li>
</ol>
<p>This is a demo. The orders are made up and the pickups are simulated. Please don't send real personal details.</p>
</body>
</html>"""


class ChatIn(BaseModel):
    thread_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)
    customer_phone: str | None = Field(default=None, max_length=20)


class ApproveIn(BaseModel):
    thread_id: str = Field(min_length=1, max_length=100)
    approve: bool
    reviewer: Literal["ops_executive", "founder"] = "ops_executive"
    note: str | None = Field(default=None, max_length=300)  # reason for a "no"


def check_api_key(x_api_key: str = Header(default="")) -> None:
    """Only people who know API_KEY may use /chat and /approve. Without API_KEY in .env both stay closed."""
    expected = os.getenv("API_KEY", "").strip()
    if not expected or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(status_code=403, detail="Wrong or missing X-API-Key.")


def _out(state: dict) -> dict:
    """What the API returns: the reply, plus any action waiting for a human."""
    return {"reply": state["messages"][-1].content, "status": state.get("status"),
            "pending_action": state.get("pending_action")}


def _block_telegram_thread(thread_id: str) -> None:
    """Telegram chats are approved only with the buttons in Telegram, never through /chat or /approve."""
    if thread_id.startswith("telegram-"):
        raise HTTPException(status_code=403, detail="Use Telegram for this conversation.")


@app.get("/", response_class=HTMLResponse)
def home():
    """A simple page for people who open the live link."""
    link = "The Telegram bot is not connected right now."
    if bot["username"]:
        name = bot["username"]
        # Some internet providers block t.me, so the first link opens the Telegram app directly.
        link = (f'<a href="tg://resolve?domain={name}">Open the bot in the Telegram app</a><br>'
                f'Nothing happens? Search <b>@{name}</b> in Telegram, '
                f'or use the <a href="https://t.me/{name}">web link</a>.')
    shop = html.escape(load_config()["client_name"])
    return HOME_PAGE.replace("BOT_LINK", link).replace("SHOP_NAME", shop)


@app.get("/health")
def health():
    if not database_is_ok():
        raise HTTPException(status_code=503, detail="The database does not answer.")
    return {"ok": True}


@app.post("/chat", dependencies=[Depends(check_api_key)])
def chat(body: ChatIn):
    _block_telegram_thread(body.thread_id)
    return _out(chat_turn(graph, body.thread_id, body.message, body.customer_phone))


@app.post("/approve", dependencies=[Depends(check_api_key)])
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
