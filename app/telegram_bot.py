"""Telegram channel (Day 12): carries messages between Telegram and the agent graph.

There are two ways to receive messages. Both call handle_update():
1. Polling: python -m app.telegram_bot   (we ask Telegram for new messages, no public link needed)
2. Webhook: POST /webhook in app/api.py  (Telegram calls us, needs a public https link)

This file has no return policy logic. It never runs a risky tool: it only passes on the team's button click.
"""
from __future__ import annotations

import os
import threading
import time

import httpx

from app.config import load_config
from app.graph import approve, chat, reject
from app.storage import SavedDict
from app.tools import mock_services as mock
from app.tools.data import load_orders, normalize_phone

WELCOME = ("Hi! I am the returns assistant of {shop}. This is a demo with made-up orders.\n"
           "First send /login and the phone number of the order, for example: /login 9999900003\n"
           "To try the same order again later, send /reset")

RETRY_WAIT_SECONDS = 2  # wait between two tries when the server starts

# Saved in the database when there is one, so they survive a restart (app/storage.py).
logged_in_phones = SavedDict("logged_in_phones")    # customer chat id -> phone number
photo_files = SavedDict("photo_files")              # our photo link -> Telegram's file id
waiting_approvals = SavedDict("waiting_approvals")  # thread id -> the approval message we sent to the team
seen_updates = SavedDict("seen_updates")            # update ids we already handled

one_at_a_time = threading.Lock()  # two quick clicks must not run together


# ---------------- sending to Telegram ----------------

def call_telegram(method: str, data: dict) -> dict:
    """Call one Telegram Bot API method. The token is part of the URL, so we never print the URL."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        answer = httpx.post(url, json=data, timeout=40).json()
    except (httpx.HTTPError, ValueError) as error:
        print(f"Telegram {method} failed: {type(error).__name__}")
        return {"ok": False}
    if not answer.get("ok"):
        print(f"Telegram {method} failed: {answer.get('description')}")
    return answer


def send_message(chat_id: str, text: str) -> None:
    call_telegram("sendMessage", {"chat_id": chat_id, "text": text})


# ---------------- the team's approval ----------------

def get_reviewer_chat(approver: str) -> str:
    """Return the Telegram chat id of the person who must approve (set in .env)."""
    if approver == "founder":
        return os.getenv("TELEGRAM_FOUNDER_CHAT_ID", "").strip()
    return os.getenv("TELEGRAM_OPS_CHAT_ID", "").strip()


def ask_team(thread_id: str, customer_chat: str, state: dict) -> None:
    """Send the waiting action to the right reviewer with Approve / Reject buttons."""
    action = state.get("pending_action")
    if action is None:
        waiting_approvals.pop(thread_id, None)
        return

    already_sent = waiting_approvals.get(thread_id)
    if already_sent and already_sent["action"] == action:
        return  # the customer only wrote "thanks": don't ask the team twice

    reviewer_chat = get_reviewer_chat(action["approver"])
    if not reviewer_chat:
        print(f"No Telegram chat id in .env for {action['approver']}, so nobody was asked.")
        return

    file_id = photo_files.get(state.get("photo_url"))
    if file_id:
        call_telegram("sendPhoto", {"chat_id": reviewer_chat, "photo": file_id})

    buttons = [[
        {"text": "Approve", "callback_data": f"approve:{thread_id}"},
        {"text": "Reject", "callback_data": f"reject:{thread_id}"},
    ]]
    answer = call_telegram("sendMessage", {
        "chat_id": reviewer_chat,
        "text": f"Approval needed ({action['approver']})\n{action['summary']}",
        "reply_markup": {"inline_keyboard": buttons},
    })
    if answer.get("ok"):
        waiting_approvals[thread_id] = {
            "action": action,
            "message_id": answer["result"]["message_id"],
            "reviewer_chat": reviewer_chat,
            "customer_chat": customer_chat,
        }


def handle_button(graph, button: dict) -> None:
    """The team clicked Approve or Reject: check the click, then resume the paused graph."""
    decision, _, thread_id = button.get("data", "").partition(":")
    clicked_by = str(button["from"]["id"])
    message_id = button.get("message", {}).get("message_id")
    waiting = waiting_approvals.get(thread_id)

    # An old button, a second click, or a click by the wrong person does nothing.
    if waiting is None or waiting["message_id"] != message_id:
        call_telegram("answerCallbackQuery", {"callback_query_id": button["id"],
                                              "text": "This request is no longer waiting."})
        return
    if clicked_by != waiting["reviewer_chat"] or decision not in ("approve", "reject"):
        call_telegram("answerCallbackQuery", {"callback_query_id": button["id"],
                                              "text": "You can't approve this request."})
        return

    waiting_approvals.pop(thread_id)
    call_telegram("answerCallbackQuery", {"callback_query_id": button["id"]})
    approver = waiting["action"]["approver"]
    if decision == "approve":
        state = approve(graph, thread_id, reviewer=approver)
    else:
        state = reject(graph, thread_id, reviewer=approver)
    send_message(waiting["customer_chat"], state["messages"][-1].content)
    send_message(waiting["reviewer_chat"], f"You chose {decision}. Result: {state['status']}")
    result = state.get("action_result") or {}
    if "team_warning" in result:
        send_message(waiting["reviewer_chat"], f"Pickup booked, but please check the order: {result['team_warning']}")


# ---------------- the customer's messages ----------------

def send_welcome(chat_id: str) -> None:
    """Say hello with the shop's name."""
    send_message(chat_id, WELCOME.format(shop=load_config()["client_name"]))


def login(chat_id: str, text: str) -> None:
    """Demo login: link this chat to a mock phone number. A real shop must verify the number."""
    phone = normalize_phone(text.replace("/login", ""))
    if not phone.startswith("+91-99999"):  # synthetic data only: refuse real numbers
        send_message(chat_id, "Please use a demo number that starts with 99999, like /login 9999900003")
        return
    logged_in_phones[chat_id] = phone
    send_message(chat_id, "You are logged in. How can I help with your order?")


def make_thread_id(chat_id: str) -> str:
    """One memory per chat AND phone, so a new login never sees the old customer's request."""
    return f"telegram-{chat_id}-{logged_in_phones[chat_id][-10:]}"


def reset_demo(graph, chat_id: str) -> None:
    """Forget this customer's chat and mock bookings, so the demo can start again."""
    for order in load_orders():
        if order["customer_phone"] == logged_in_phones[chat_id]:
            mock.forget_order(order["order_id"])
    thread_id = make_thread_id(chat_id)
    waiting_approvals.pop(thread_id)  # an old Approve button must not work any more
    graph.checkpointer.delete_thread(thread_id)
    send_message(chat_id, "The demo is reset. How can I help with your order?")


def read_message(message: dict) -> str:
    """Return the text of a message. A photo becomes its caption plus a link the agent understands."""
    if "photo" not in message:
        return message.get("text", "")
    # Telegram's real photo link contains our secret token, so we make our own link instead.
    link = f"https://telegram.local/photo-{len(photo_files) + 1}.jpg"
    photo_files[link] = message["photo"][-1]["file_id"]  # the last one is the biggest size
    return f"{message.get('caption', '')} {link}".strip()


def handle_message(graph, message: dict) -> None:
    """One customer message: login check, then the agent, then the reply."""
    if message["chat"]["type"] != "private":
        return  # never talk about orders in a group
    chat_id = str(message["chat"]["id"])
    text = read_message(message)

    if text.startswith("/start"):
        send_welcome(chat_id)
        return
    if text.startswith("/id"):
        send_message(chat_id, f"Your chat id is {chat_id}")
        return
    if text.startswith("/login"):
        login(chat_id, text)
        return
    if chat_id not in logged_in_phones:
        send_welcome(chat_id)
        return
    if text.startswith("/reset"):
        reset_demo(graph, chat_id)
        return
    if not text:
        send_message(chat_id, "Please send a text message or a photo.")
        return

    thread_id = make_thread_id(chat_id)
    state = chat(graph, thread_id, text, customer_phone=logged_in_phones[chat_id])
    send_message(chat_id, state["messages"][-1].content)
    ask_team(thread_id, chat_id, state)


# ---------------- entry points ----------------

def handle_update(graph, update: dict) -> None:
    """Handle one Telegram update: a customer message or a button click."""
    with one_at_a_time:
        update_id = str(update.get("update_id"))
        if update_id in seen_updates:
            return  # Telegram sometimes sends the same update twice
        try:
            seen_updates[update_id] = True
            if "message" in update:
                handle_message(graph, update["message"])
            elif "callback_query" in update:
                handle_button(graph, update["callback_query"])
        except Exception as error:  # one bad message must not stop the bot
            print(f"Could not handle update {update_id}: {type(error).__name__}")
            if "message" in update:
                send_message(str(update["message"]["chat"]["id"]), "Sorry, something went wrong. Please try again.")


def call_telegram_with_retry(method: str, data: dict) -> dict:
    """Try up to 3 times, because one network problem at the start would leave the bot disconnected."""
    answer = call_telegram(method, data)
    tries = 1
    while not answer.get("ok") and tries < 3:
        time.sleep(RETRY_WAIT_SECONDS)
        answer = call_telegram(method, data)
        tries = tries + 1
    return answer


def connect_webhook() -> str:
    """Tell Telegram our public address. Runs when the server starts. Returns the bot's name, or ""."""
    public_url = os.getenv("PUBLIC_URL", "").strip() or os.getenv("RENDER_EXTERNAL_URL", "").strip()
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not public_url or not secret or not os.getenv("TELEGRAM_BOT_TOKEN"):
        print("Telegram webhook is off: it needs a public address, a bot token and a webhook secret.")
        return ""
    answer = call_telegram_with_retry("setWebhook", {
        "url": public_url.rstrip("/") + "/webhook",
        "secret_token": secret,
        "allowed_updates": ["message", "callback_query"],
    })
    if not answer.get("ok"):
        return ""
    print("Telegram webhook is on.")
    return call_telegram_with_retry("getMe", {}).get("result", {}).get("username", "")


def run_polling(graph) -> None:
    """Ask Telegram for new messages again and again until Ctrl+C."""
    next_update = 0
    print("Bot is running. Open it in Telegram and send /start. Press Ctrl+C to stop.")
    while True:
        answer = call_telegram("getUpdates", {"offset": next_update, "timeout": 25})
        if not answer.get("ok"):
            time.sleep(3)  # no internet or a wrong token: wait, then try again
            continue
        for update in answer["result"]:
            handle_update(graph, update)
            next_update = update["update_id"] + 1


if __name__ == "__main__":
    from dotenv import load_dotenv

    from app.graph import build_graph
    from app.storage import open_checkpointer

    load_dotenv()
    if not os.getenv("TELEGRAM_BOT_TOKEN"):
        print("Please add TELEGRAM_BOT_TOKEN to .env first.")
    else:
        try:
            run_polling(build_graph(checkpointer=open_checkpointer()))
        except KeyboardInterrupt:
            print("Bot stopped.")
