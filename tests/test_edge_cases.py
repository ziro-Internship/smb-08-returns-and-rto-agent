"""Edge case tests (Day 13): bad input, missing photos, expired returns and services that are down."""
from datetime import date

import pytest

import app.telegram_bot as bot
from app.graph import approve, build_graph, chat
from app.llm import OfflineLLM
from app.tools import mock_services as mock
from app.tools import retry
from app.tools.logistics import create_pickup
from app.tools.shopify import apply_tag

PHONE = "+91-9999900003"  # owner of ORD-10003 in our synthetic data
EXCHANGE = "I want to exchange ORD-10003, the size is too small"
DAMAGED = "I want to return ORD-10003, it came damaged"


@pytest.fixture
def graph(monkeypatch):
    monkeypatch.setattr(retry, "WAIT_SECONDS", 0)  # don't really wait in tests
    mock.reset()
    yield build_graph(OfflineLLM(), today=date(2026, 12, 17))
    mock.reset()


def reply_text(state):
    return state["messages"][-1].content


# ---------------- wrong order numbers ----------------

@pytest.mark.parametrize("number", ["123", "9999900003"])
def test_only_a_wrong_number_is_asked_again(graph, number):
    chat(graph, "t", "I want to return my order", PHONE)
    state = chat(graph, "t", number, PHONE)
    assert state["status"] == "bad_order_id"
    state = chat(graph, "t", "ORD-10003", PHONE)  # the request was not forgotten
    assert state["status"] == "awaiting_approval"


def test_order_that_does_not_exist(graph):
    state = chat(graph, "t", "return ORD-99999, the size is too small", PHONE)
    assert state["status"] == "not_found"
    assert "couldn't find order ORD-99999" in reply_text(state)


def test_two_orders_in_one_message(graph):
    state = chat(graph, "t", "return ORD-10003 and ORD-10001, size too small", PHONE)
    assert state["status"] == "many_orders"
    assert state.get("pending_action") is None


def test_same_order_written_twice_is_fine(graph):
    state = chat(graph, "t", "return ORD-10003, size too small. Again: #10003", PHONE)
    assert state["status"] == "awaiting_approval"


# ---------------- missing or unreadable photos ----------------

@pytest.mark.parametrize("message", ["I don't have a photo", "ok", "https://example.com/bill.pdf",
                                     "https://example.com/blurry.jpg", "https://example.com/nolabel.jpg"])
def test_no_good_photo_asks_again_and_remembers(graph, message):
    chat(graph, "t", DAMAGED, PHONE)
    state = chat(graph, "t", message, PHONE)
    assert state["status"] == "need_photo"
    assert state["order_id"] == "ORD-10003"
    state = chat(graph, "t", "https://example.com/shirt.jpg", PHONE)
    assert state["status"] == "awaiting_approval"


def test_pdf_link_gets_a_clear_reason(graph):
    chat(graph, "t", DAMAGED, PHONE)
    state = chat(graph, "t", "https://example.com/bill.pdf", PHONE)
    assert "not a photo" in reply_text(state)


def test_policy_question_while_waiting_for_a_photo(graph):
    chat(graph, "t", DAMAGED, PHONE)
    assert chat(graph, "t", "Can I return perfume?", PHONE)["status"] == "policy_answer"
    assert chat(graph, "t", "ok", PHONE)["status"] == "need_photo"


# ---------------- expired window and repeated requests ----------------

def test_expired_return_is_refused(graph):
    state = chat(graph, "t", "return ORD-10001, size too small", "+91-9999900001")
    assert state["status"] == "not_eligible"
    assert "return window is 7 days" in reply_text(state)
    assert state.get("pending_action") is None


def test_second_request_for_a_booked_order_is_refused(graph):
    chat(graph, "t", EXCHANGE, PHONE)
    approve(graph, "t")
    state = chat(graph, "t", EXCHANGE, PHONE)
    assert state["status"] == "not_eligible"
    assert "already booked" in reply_text(state)
    assert state.get("pending_action") is None


# ---------------- services that are down ----------------

def test_courier_fails_twice_then_works(graph):
    mock.FAILURES["courier"] = 2
    result = create_pickup("ORD-10003")
    assert result["booked"] is True
    assert len(mock.PICKUPS) == 1


def test_courier_stays_down(graph):
    chat(graph, "t", EXCHANGE, PHONE)
    mock.FAILURES["courier"] = 3
    state = approve(graph, "t")
    assert state["status"] == "action_failed"
    assert "not responding" in reply_text(state)
    assert mock.PICKUPS == {}
    # later the courier works again, and the customer can ask again
    chat(graph, "t", EXCHANGE, PHONE)
    assert approve(graph, "t")["status"] == "approved_done"


def test_repeated_courier_call_keeps_the_first_booking(graph):
    first = mock.save_pickup("ORD-10003", {"awb_number": "FIRST"})
    second = mock.save_pickup("ORD-10003", {"awb_number": "SECOND"})
    assert first == second


def test_store_stays_down(graph):
    mock.FAILURES["store"] = 3
    result = apply_tag("ORD-10003", "Return-Initiated")
    assert result["updated"] is False
    assert mock.STATUS_UPDATES == {}


def test_team_is_warned_when_only_the_store_is_down(graph, monkeypatch):
    sent = []

    def fake_send(chat_id, text):
        sent.append((chat_id, text))

    def fake_call(method, data):
        return {"ok": True}

    monkeypatch.setattr(bot, "send_message", fake_send)
    monkeypatch.setattr(bot, "call_telegram", fake_call)
    state = chat(graph, "t", EXCHANGE, PHONE)
    bot.waiting_approvals["t"] = {"action": state["pending_action"], "message_id": 1,
                                  "reviewer_chat": "222", "customer_chat": "111"}
    mock.FAILURES["store"] = 3
    bot.handle_button(graph, {"id": "b", "from": {"id": 222}, "message": {"message_id": 1}, "data": "approve:t"})
    assert "SR-RET-" in sent[0][1]                # the customer still gets the pickup
    assert "please check the order" in sent[-1][1]  # the team gets the warning


def test_retry_does_not_hide_other_errors():
    def broken():
        raise ValueError("a bug in our code")

    with pytest.raises(ValueError):
        retry.call_with_retry(broken)
