"""Telegram channel tests (Day 12). Nothing is sent to Telegram: a fake function records the calls."""
import importlib
from datetime import date

import pytest
from fastapi.testclient import TestClient

import app.telegram_bot as bot
from app.graph import build_graph
from app.tools import mock_services as mock

CUSTOMER = 111
OPS = 222
FOUNDER = 333
THREAD = "telegram-111-9999900003"


@pytest.fixture
def sent(monkeypatch):
    """Replace the real Telegram call with a fake one and return the list of calls."""
    calls = []

    def fake_call(method, data):
        calls.append({"method": method, "data": data})
        return {"ok": True, "result": {"message_id": len(calls)}}

    monkeypatch.setattr(bot, "call_telegram", fake_call)
    monkeypatch.setenv("TELEGRAM_OPS_CHAT_ID", str(OPS))
    monkeypatch.setenv("TELEGRAM_FOUNDER_CHAT_ID", str(FOUNDER))
    bot.logged_in_phones.clear()
    bot.photo_files.clear()
    bot.waiting_approvals.clear()
    bot.seen_updates.clear()
    mock.reset()
    yield calls
    mock.reset()


@pytest.fixture
def graph():
    return build_graph(today=date(2026, 12, 17))


update_number = 0


def send(graph, chat_type="private", **content):
    """Pretend the customer sent a message."""
    global update_number
    update_number += 1
    message = {"chat": {"id": CUSTOMER, "type": chat_type}, **content}
    bot.handle_update(graph, {"update_id": update_number, "message": message})


def click(graph, decision, user=OPS, message_id=None):
    """Pretend somebody pressed a button."""
    global update_number
    update_number += 1
    if message_id is None:
        message_id = bot.waiting_approvals[THREAD]["message_id"]
    button = {"id": "b1", "from": {"id": user}, "message": {"message_id": message_id},
              "data": f"{decision}:{THREAD}"}
    bot.handle_update(graph, {"update_id": update_number, "callback_query": button})


def texts_to(calls, chat_id):
    texts = []
    for call in calls:
        if call["method"] == "sendMessage" and call["data"]["chat_id"] == str(chat_id):
            texts.append(call["data"]["text"])
    return texts


def pickup_count():
    return len(mock.PICKUPS)


def ask_for_exchange(graph):
    send(graph, text="/login 9999900003")
    send(graph, text="I want to exchange ORD-10003, the size is too small")


def test_must_login_first(graph, sent):
    send(graph, text="Where is ORD-10003?")
    assert "/login" in texts_to(sent, CUSTOMER)[-1]


def test_real_phone_number_is_refused(graph, sent):
    send(graph, text="/login 9812345678")
    assert bot.logged_in_phones == {}


def test_cannot_see_another_customers_order(graph, sent):
    send(graph, text="/login 9999900001")
    send(graph, text="Where is ORD-10003?")
    assert "isn't linked to this phone number" in texts_to(sent, CUSTOMER)[-1]


def test_id_command(graph, sent):
    send(graph, text="/id")
    assert "111" in texts_to(sent, CUSTOMER)[-1]


def test_group_chat_is_ignored(graph, sent):
    send(graph, chat_type="group", text="/login 9999900003")
    assert sent == []


def test_sticker_gets_a_polite_answer(graph, sent):
    send(graph, text="/login 9999900003")
    send(graph, sticker={"file_id": "s"})
    assert "text message or a photo" in texts_to(sent, CUSTOMER)[-1]


def test_request_waits_for_the_team(graph, sent):
    ask_for_exchange(graph)
    assert "with our team for approval" in texts_to(sent, CUSTOMER)[-1]
    assert "ORD-10003" in texts_to(sent, OPS)[-1]
    assert pickup_count() == 0


def test_approve_button_books_the_pickup(graph, sent):
    ask_for_exchange(graph)
    click(graph, "approve")
    assert pickup_count() == 1
    assert "SR-RET-" in texts_to(sent, CUSTOMER)[-1]


def test_reject_button_books_nothing(graph, sent):
    ask_for_exchange(graph)
    click(graph, "reject")
    assert pickup_count() == 0
    assert "couldn't approve" in texts_to(sent, CUSTOMER)[-1]


def test_customer_cannot_press_approve(graph, sent):
    ask_for_exchange(graph)
    click(graph, "approve", user=CUSTOMER)
    assert pickup_count() == 0
    assert THREAD in bot.waiting_approvals  # still waiting for the real reviewer


def test_second_click_does_nothing(graph, sent):
    ask_for_exchange(graph)
    message_id = bot.waiting_approvals[THREAD]["message_id"]
    click(graph, "approve", message_id=message_id)
    click(graph, "approve", message_id=message_id)
    assert pickup_count() == 1


def test_old_button_cannot_approve_a_new_request(graph, sent):
    ask_for_exchange(graph)
    old_message = bot.waiting_approvals[THREAD]["message_id"]
    send(graph, text="I want to return ORD-10003, the size is too small")
    assert bot.waiting_approvals[THREAD]["message_id"] != old_message
    click(graph, "approve", message_id=old_message)
    assert pickup_count() == 0


def test_thanks_does_not_ask_the_team_twice(graph, sent):
    ask_for_exchange(graph)
    send(graph, text="ok thanks")
    assert len(texts_to(sent, OPS)) == 1


def test_policy_exception_goes_to_the_founder(sent):
    action = {"tool": "book_reverse_pickup", "args": {}, "approver": "founder", "summary": "late return"}
    bot.ask_team(THREAD, str(CUSTOMER), {"pending_action": action})
    assert len(texts_to(sent, FOUNDER)) == 1
    assert texts_to(sent, OPS) == []


def test_photo_reaches_the_team(graph, sent):
    send(graph, text="/login 9999900003")
    send(graph, text="I want to return ORD-10003, it came damaged")
    assert "photo" in texts_to(sent, CUSTOMER)[-1]
    send(graph, photo=[{"file_id": "small"}, {"file_id": "big"}])
    photos = [call for call in sent if call["method"] == "sendPhoto"]
    assert photos[0]["data"] == {"chat_id": str(OPS), "photo": "big"}
    assert "with our team for approval" in texts_to(sent, CUSTOMER)[-1]


def test_same_update_twice_is_handled_once(graph, sent):
    update = {"update_id": 5, "message": {"chat": {"id": CUSTOMER, "type": "private"}, "text": "/id"}}
    bot.handle_update(graph, update)
    bot.handle_update(graph, update)
    assert len(sent) == 1


def test_error_gives_a_polite_answer(sent):
    bot.logged_in_phones[str(CUSTOMER)] = "+91-9999900003"
    send(None, text="hello")  # no graph, so this crashes inside
    assert "something went wrong" in texts_to(sent, CUSTOMER)[-1]


def test_token_is_never_printed(monkeypatch, capsys):
    def broken_post(url, json, timeout):
        raise bot.httpx.ConnectError(f"cannot reach {url}")

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "my-secret-token")
    monkeypatch.setattr(bot.httpx, "post", broken_post)
    assert bot.call_telegram("getMe", {}) == {"ok": False}
    assert "my-secret-token" not in capsys.readouterr().out


# ---------------- POST /webhook in app/api.py ----------------

@pytest.fixture
def client(monkeypatch, sent):
    monkeypatch.setenv("AGENT_TODAY", "2026-12-17")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "test-secret")
    import app.api
    importlib.reload(app.api)
    return TestClient(app.api.app)


UPDATE = {"update_id": 1, "message": {"chat": {"id": CUSTOMER, "type": "private"}, "text": "/start"}}


def test_webhook_answers_the_customer(client, sent):
    headers = {"X-Telegram-Bot-Api-Secret-Token": "test-secret"}
    response = client.post("/webhook", json=UPDATE, headers=headers)
    assert response.status_code == 200
    assert "returns assistant of Demo Fashion Store" in texts_to(sent, CUSTOMER)[-1]


def test_webhook_refuses_a_wrong_secret(client, sent):
    headers = {"X-Telegram-Bot-Api-Secret-Token": "wrong"}
    assert client.post("/webhook", json=UPDATE, headers=headers).status_code == 403
    assert client.post("/webhook", json=UPDATE).status_code == 403
    assert sent == []


def test_webhook_is_closed_without_a_secret(client, sent, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "")
    assert client.post("/webhook", json=UPDATE).status_code == 403


def test_approve_api_cannot_touch_telegram_chats(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key")
    body = {"thread_id": THREAD, "approve": True}
    answer = client.post("/approve", json=body, headers={"X-API-Key": "test-key"})
    assert answer.status_code == 403
    assert answer.json()["detail"] == "Use Telegram for this conversation."


# ---------------- Day 16 ----------------

def test_reset_lets_the_demo_start_again(graph, sent):
    ask_for_exchange(graph)
    click(graph, "approve")
    assert pickup_count() == 1
    send(graph, text="/reset")
    assert pickup_count() == 0
    send(graph, text="I want to exchange ORD-10003, the size is too small")
    assert "with our team for approval" in texts_to(sent, CUSTOMER)[-1]


def test_old_button_is_dead_after_reset(graph, sent):
    ask_for_exchange(graph)
    old_message = bot.waiting_approvals[THREAD]["message_id"]
    send(graph, text="/reset")
    click(graph, "approve", message_id=old_message)
    assert pickup_count() == 0


def test_server_start_connects_the_webhook(sent, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "made-up")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setenv("PUBLIC_URL", "https://demo.example.com/")
    bot.connect_webhook()
    assert sent[0]["method"] == "setWebhook"
    assert sent[0]["data"]["url"] == "https://demo.example.com/webhook"
    assert sent[0]["data"]["secret_token"] == "test-secret"


def test_no_webhook_without_a_secret(sent, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "made-up")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "")
    monkeypatch.setenv("PUBLIC_URL", "https://demo.example.com")
    assert bot.connect_webhook() == ""
    assert sent == []


@pytest.mark.parametrize("failures, expected_name, expected_calls", [(2, "demo_bot", 4), (99, "", 3)])
def test_webhook_is_tried_three_times(monkeypatch, failures, expected_name, expected_calls):
    calls = []

    def unstable_call(method, data):
        calls.append(method)
        if len(calls) <= failures:
            return {"ok": False}
        return {"ok": True, "result": {"username": "demo_bot"}}

    monkeypatch.setattr(bot, "call_telegram", unstable_call)
    monkeypatch.setattr(bot, "RETRY_WAIT_SECONDS", 0)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "made-up")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setenv("PUBLIC_URL", "https://demo.example.com")
    assert bot.connect_webhook() == expected_name
    assert len(calls) == expected_calls
