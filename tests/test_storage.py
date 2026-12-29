"""Storage tests (Day 16): does everything survive a restart?

These need a real Postgres database, so they are skipped unless TEST_DATABASE_URL is set.
GitHub sets it (.github/workflows/tests.yml). Never use the live database here: the tests delete data.
"""
import os
from datetime import date

import pytest

import app.telegram_bot as bot
from app import storage
from app.graph import build_graph
from app.tools import mock_services as mock

CUSTOMER = 111
OPS = 222
THREAD = "telegram-111-9999900003"


def test_ram_is_used_without_a_database():
    assert type(storage.open_checkpointer()).__name__ == "InMemorySaver"
    assert storage.database_is_ok() is True


@pytest.fixture
def database(monkeypatch):
    url = os.getenv("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("TELEGRAM_OPS_CHAT_ID", str(OPS))
    start_program().checkpointer.delete_thread(THREAD)
    clear_everything()
    yield
    clear_everything()
    storage.close_storage()


def clear_everything():
    for saved_dict in storage._saved_dicts:
        saved_dict.clear()


def start_program():
    return build_graph(checkpointer=storage.open_checkpointer(), today=date(2026, 12, 17))


def restart_program():
    """Close the database, forget everything in RAM, and start again."""
    storage.close_storage()
    for saved_dict in storage._saved_dicts:
        dict.clear(saved_dict)  # only RAM, not the database
    assert bot.logged_in_phones == {}
    return start_program()


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def fake_call(method, data):
        calls.append(data)
        return {"ok": True, "result": {"message_id": len(calls)}}

    monkeypatch.setattr(bot, "call_telegram", fake_call)
    return calls


def message(number, text):
    return {"update_id": number, "message": {"chat": {"id": CUSTOMER, "type": "private"}, "text": text}}


def test_approval_works_after_a_restart(database, sent):
    graph = start_program()
    bot.handle_update(graph, message(1, "/login 9999900003"))
    bot.handle_update(graph, message(2, "I want to exchange ORD-10003, the size is too small"))
    button_message = bot.waiting_approvals[THREAD]["message_id"]

    graph = restart_program()
    click = {"id": "b", "from": {"id": OPS}, "message": {"message_id": button_message}, "data": f"approve:{THREAD}"}
    bot.handle_update(graph, {"update_id": 3, "callback_query": click})
    assert "SR-RET-" in str(sent)

    graph = restart_program()
    assert "ORD-10003" in mock.PICKUPS  # so nobody can book it a second time
    assert mock.ORDER_TAGS["ORD-10003"] == ["Exchange-Initiated"]
    bot.handle_update(graph, message(4, "I want to exchange ORD-10003, the size is too small"))
    assert "already booked" in sent[-1]["text"]


def test_same_update_after_a_restart_is_ignored(database, sent):
    bot.handle_update(start_program(), message(1, "/id"))
    bot.handle_update(restart_program(), message(1, "/id"))
    assert len(sent) == 1


def test_removed_items_stay_removed(database):
    start_program()
    bot.logged_in_phones["1"] = "+91-9999900001"
    bot.logged_in_phones.pop("1")
    restart_program()
    assert bot.logged_in_phones == {}
