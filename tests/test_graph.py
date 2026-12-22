"""End-to-end tests for the graph (Day 9). Run: pytest -q

Offline (keyword classifier), with a fixed "today" that matches our synthetic data.
Each test uses its own thread_id, like a separate customer chat.
"""
from datetime import date, timedelta

import pytest

from app.graph import approve, build_graph, chat, reject, start_cod_outreach
from app.llm import OfflineLLM
from app.tools import mock_services as mock
from app.tools.data import load_orders, load_pincodes

TODAY = date(2026, 12, 17)
PINCODES = load_pincodes()


@pytest.fixture(autouse=True)
def clean_mocks():
    mock.reset()
    yield
    mock.reset()


@pytest.fixture
def graph():
    return build_graph(OfflineLLM(), today=TODAY)


def find(check) -> dict:
    return next(o for o in load_orders() if check(o))


def delivered(days_ago_max: int, category: str = "apparel", pickup: str = "True") -> dict:
    """A delivered order of this category, delivered at most days_ago_max days before TODAY."""
    return find(lambda o: o["order_status"] == "delivered" and o["category"] == category
                and (TODAY - date.fromisoformat(o["delivery_date"])).days <= days_ago_max
                and PINCODES[o["pincode"]]["reverse_pickup_available"] == pickup)


RECENT = delivered(5)
OLD = find(lambda o: o["order_status"] == "delivered" and o["category"] == "apparel"
           and (TODAY - date.fromisoformat(o["delivery_date"])).days > 7)
COSMETICS = find(lambda o: o["order_status"] == "delivered" and o["category"] == "cosmetics")
COD_PLACED = find(lambda o: o["payment_mode"] == "COD" and o["order_status"] == "placed")


def reply(state) -> str:
    return state["messages"][-1].content


# ---------- return flow ----------

def test_eligible_exchange_waits_for_approval_then_books_pickup(graph):
    out = chat(graph, "t1", f"{RECENT['order_id']} exchange kar do, size chhota hai")
    assert out["flow_type"] == "EXCHANGE"
    assert out["is_eligible"] is True
    assert out["status"] == "awaiting_approval"
    assert out["pending_action"]["tool"] == "book_reverse_pickup"
    assert mock.PICKUPS == {}  # nothing booked before the human says yes

    out = approve(graph, "t1")
    assert out["status"] == "approved_done"
    assert out["action_result"]["awb_number"].startswith("SR-RET-")
    assert out["action_result"]["awb_number"] in reply(out)
    assert mock.ORDER_TAGS[RECENT["order_id"]] == ["Exchange-Initiated"]


def test_expired_return_is_refused_without_approval(graph):
    out = chat(graph, "t2", f"I want to return {OLD['order_id']}, size issue")
    assert out["status"] == "not_eligible"
    assert out["is_eligible"] is False
    assert not out.get("pending_action")
    assert "window is 7 days" in reply(out)


def test_damaged_item_needs_photo_then_goes_to_approval(graph):
    out = chat(graph, "t3", f"{RECENT['order_id']} arrived damaged, I want a refund")
    assert out["status"] == "need_photo"
    assert "photo" in reply(out)

    out = chat(graph, "t3", "here it is https://photos.example.com/RET-9001.jpg")
    assert out["photo_valid"] is True
    assert out["status"] == "awaiting_approval"


def test_blurry_photo_asks_again(graph):
    chat(graph, "t4", f"{RECENT['order_id']} damaged hai, return karna hai")
    out = chat(graph, "t4", "https://photos.example.com/x-blurry.jpg")
    assert out["status"] == "need_photo"
    assert "blurry" in reply(out)


def test_damaged_cosmetics_is_an_exception_for_the_founder(graph):
    chat(graph, "t5", f"{COSMETICS['order_id']} toota hua aaya, return karna hai")
    out = chat(graph, "t5", "https://photos.example.com/RET-9002.jpg")
    assert out["eligibility_status"] == "needs_exception"
    assert out["pending_action"]["approver"] == "founder"


def test_team_can_reject(graph):
    chat(graph, "t6", f"{RECENT['order_id']} exchange kar do, size chhota hai")
    out = reject(graph, "t6")
    assert out["status"] == "rejected_by_team"
    assert not out.get("pending_action")
    assert mock.PICKUPS == {}


def test_no_order_id_asks_for_it_then_continues(graph):
    out = chat(graph, "t7", "Mujhe return karna hai, size chhota hai")
    assert out["status"] == "need_order_id"
    out = chat(graph, "t7", RECENT["order_id"])
    assert out["status"] == "awaiting_approval"


def test_new_request_without_id_does_not_reuse_the_last_order(graph):
    """Bug found by hand on Day 9: a second, new request silently reused the previous order id."""
    chat(graph, "t11", f"The item from {OLD['order_id']} is torn, I want my money back")
    out = chat(graph, "t11", "I want to return my order, the size is too small")
    assert out["status"] == "need_order_id"
    assert OLD["order_id"] not in reply(out)


def test_unknown_order_is_handled(graph):
    out = chat(graph, "t8", "return ORD-00000 please")
    assert out["status"] == "not_found"


def test_someone_elses_order_is_not_shown(graph):
    out = chat(graph, "t9", f"return {RECENT['order_id']}", customer_phone="+91-9999912345")
    assert out["status"] == "not_your_order"
    assert RECENT["product_name"] not in reply(out)


def test_order_status_question(graph):
    out = chat(graph, "t10", f"{RECENT['order_id']} kab aayega?")
    assert out["status"] == "order_status"
    assert "delivered" in reply(out)


# ---------- COD flow ----------

def test_cod_yes_confirms_order_after_approval(graph):
    out = chat(graph, "c1", f"Haan confirm hai {COD_PLACED['order_id']}")
    assert out["pending_action"]["args"]["tag"] == "COD-Confirmed"
    out = approve(graph, "c1")
    assert out["action_result"]["new_status"] == "confirmed"


def test_cod_no_cancels_order_after_approval(graph):
    chat(graph, "c2", f"Please cancel {COD_PLACED['order_id']}")
    out = approve(graph, "c2")
    assert out["action_result"]["new_status"] == "cancelled"


def test_cod_reply_on_prepaid_order_is_not_applicable(graph):
    prepaid = find(lambda o: o["payment_mode"] == "Prepaid")
    out = chat(graph, "c3", f"confirm {prepaid['order_id']}")
    assert out["status"] == "cod_not_applicable"


def test_agent_started_cod_outreach_sends_only_after_approval(graph):
    out = start_cod_outreach(graph, COD_PLACED["order_id"])
    assert out["pending_action"]["tool"] == "confirm_cod_order"
    assert mock.SENT_MESSAGES == []
    approve(graph, f"cod-{COD_PLACED['order_id']}")
    assert len(mock.SENT_MESSAGES) == 1


# ---------- general ----------

def test_plain_hello_gets_help(graph):
    out = chat(graph, "g1", "hello")
    assert out["status"] == "help"


def test_hinglish_message_gets_hinglish_reply(graph):
    out = chat(graph, "g2", "Mujhe return karna hai")
    assert "order number bhej" in reply(out)


def test_bare_order_id_keeps_the_customers_language(graph):
    chat(graph, "g3", "Mujhe exchange karna hai, size chhota hai")
    out = chat(graph, "g3", RECENT["order_id"])
    assert out["language"] == "hinglish"
    assert "team ke paas" in reply(out)
