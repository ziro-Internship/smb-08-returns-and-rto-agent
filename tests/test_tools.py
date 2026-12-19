"""Tests for the tools (Day 6). Run: pytest -q"""
import json
from datetime import date, timedelta

from app.tools.data import load_orders, load_policy, normalize_order_id, normalize_phone
from app.tools.eligibility import check_return_eligibility, evaluate_eligibility
from app.tools.example_tool import lookup_record, send_message
from app.tools.orders import lookup_order

TODAY = date(2026, 12, 17)  # fixed date, so tests give the same answer on any day
POLICY = load_policy()


def make_order(category: str = "apparel", delivered_days_ago: int | None = 3,
               status: str = "delivered", price: int = 1299) -> dict:
    """A small hand-made order, so each test controls exactly the case it checks."""
    delivery = (TODAY - timedelta(days=delivered_days_ago)).isoformat() if delivered_days_ago is not None else ""
    return {"order_id": "ORD-99999", "category": category, "order_status": status,
            "delivery_date": delivery, "price_inr": str(price)}


def first_order(**match) -> dict:
    """Find the first order in data/orders.csv whose fields match, e.g. first_order(order_status='rto')."""
    return next(o for o in load_orders() if all(o[k] == v for k, v in match.items()))


# ---------- helpers ----------

def test_normalize_order_id_accepts_customer_formats():
    assert normalize_order_id("ord 10231") == "ORD-10231"
    assert normalize_order_id("#10231") == "ORD-10231"
    assert normalize_order_id("ORD-10231") == "ORD-10231"
    assert normalize_order_id("no number here") == ""


def test_normalize_phone_accepts_customer_formats():
    assert normalize_phone("9999900001") == "+91-9999900001"
    assert normalize_phone("+91 99999 00001") == "+91-9999900001"
    assert normalize_phone("12345") == ""


# ---------- lookup_order ----------

def test_lookup_order_by_id_returns_details():
    result = json.loads(lookup_order.invoke({"order_id": "ORD-10001"}))
    assert result["found"] is True
    order = result["orders"][0]
    assert order["order_id"] == "ORD-10001"
    for key in ("delivery_date", "payment_mode", "product_name", "order_status", "price_inr"):
        assert key in order
    assert "address" not in order  # full address never goes into the chat


def test_lookup_order_accepts_messy_id():
    result = json.loads(lookup_order.invoke({"order_id": "ord 10001"}))
    assert result["found"] is True


def test_lookup_order_missing_id_is_handled():
    result = json.loads(lookup_order.invoke({"order_id": "ORD-00000"}))
    assert result["found"] is False
    assert "No order found" in result["error"]


def test_lookup_order_with_no_input_asks_for_one():
    result = json.loads(lookup_order.invoke({}))
    assert result["found"] is False
    assert "order_id or a phone" in result["error"]


def test_lookup_order_by_phone_returns_all_orders_newest_first():
    phones = [o["customer_phone"] for o in load_orders()]
    repeat_phone = next(p for p in phones if phones.count(p) > 1)  # a repeat customer
    result = json.loads(lookup_order.invoke({"phone": repeat_phone.replace("-", " ")}))
    assert result["found"] is True
    assert len(result["orders"]) >= 2
    dates = [o["order_date"] for o in result["orders"]]
    assert dates == sorted(dates, reverse=True)


# ---------- check_return_eligibility: the policy logic ----------

def test_within_window_is_eligible():
    result = evaluate_eligibility(make_order(delivered_days_ago=3), POLICY, "return", "size_issue", TODAY)
    assert result["eligible"] is True
    assert result["eligibility_status"] == "eligible"
    assert result["days_since_delivery"] == 3
    assert result["refund_amount_inr"] == 1299


def test_last_day_of_window_is_still_eligible():
    result = evaluate_eligibility(make_order(delivered_days_ago=7), POLICY, "return", "size_issue", TODAY)
    assert result["eligible"] is True


def test_delivered_15_days_ago_is_expired():
    result = evaluate_eligibility(make_order(delivered_days_ago=15), POLICY, "return", "size_issue", TODAY)
    assert result["eligible"] is False
    assert result["eligibility_status"] == "not_eligible"
    assert "15 days ago" in result["eligibility_reason"]
    assert result["refund_amount_inr"] == 0


def test_non_returnable_category_is_refused():
    result = evaluate_eligibility(make_order("cosmetics"), POLICY, "return", "changed_mind", TODAY)
    assert result["eligibility_status"] == "not_eligible"
    assert "non-returnable" in result["eligibility_reason"]


def test_damaged_non_returnable_goes_to_founder():
    result = evaluate_eligibility(make_order("innerwear"), POLICY, "return", "damaged", TODAY)
    assert result["eligible"] is False  # never auto-approved
    assert result["eligibility_status"] == "needs_exception"
    assert result["photo_required"] is True


def test_exchange_not_allowed_for_home():
    result = evaluate_eligibility(make_order("home"), POLICY, "exchange", "size_issue", TODAY)
    assert result["eligibility_status"] == "not_eligible"
    assert "cannot be exchanged" in result["eligibility_reason"]


def test_exchange_has_no_refund():
    result = evaluate_eligibility(make_order(), POLICY, "exchange", "size_issue", TODAY)
    assert result["eligible"] is True
    assert result["refund_amount_inr"] == 0


def test_not_delivered_order_cannot_be_returned():
    order = make_order(delivered_days_ago=None, status="shipped")
    result = evaluate_eligibility(order, POLICY, "return", "size_issue", TODAY)
    assert result["eligibility_status"] == "not_eligible"
    assert "not delivered" in result["eligibility_reason"]


def test_photo_needed_only_for_damage_type_reasons():
    damaged = evaluate_eligibility(make_order(), POLICY, "return", "damaged", TODAY)
    size = evaluate_eligibility(make_order(), POLICY, "return", "size_issue", TODAY)
    assert damaged["photo_required"] is True
    assert size["photo_required"] is False


# ---------- check_return_eligibility: the tool on real data ----------

def test_tool_eligible_for_real_order_inside_window():
    order = first_order(order_status="delivered", category="apparel")
    two_days_later = (date.fromisoformat(order["delivery_date"]) + timedelta(days=2)).isoformat()
    result = json.loads(check_return_eligibility.invoke(
        {"order_id": order["order_id"], "reason": "size_issue", "today": two_days_later}))
    assert result["eligible"] is True


def test_tool_expired_for_real_order_15_days_later():
    order = first_order(order_status="delivered", category="apparel")
    later = (date.fromisoformat(order["delivery_date"]) + timedelta(days=15)).isoformat()
    result = json.loads(check_return_eligibility.invoke(
        {"order_id": order["order_id"], "reason": "size_issue", "today": later}))
    assert result["eligible"] is False
    assert result["days_since_delivery"] == 15


def test_tool_missing_order_is_handled():
    result = json.loads(check_return_eligibility.invoke({"order_id": "ORD-00000"}))
    assert result["eligible"] is False
    assert result["eligibility_status"] == "not_found"


def test_tool_rto_order_cannot_be_returned():
    order = first_order(order_status="rto")
    result = json.loads(check_return_eligibility.invoke({"order_id": order["order_id"], "today": "2026-12-17"}))
    assert result["eligibility_status"] == "not_eligible"


# ---------- Ziro's example tools (kept until the real graph replaces them) ----------

def test_lookup_finds_by_city():
    hits = json.loads(lookup_record.invoke({"query": "Hyderabad"}))
    assert hits, "expected at least one record in Hyderabad"
    assert all(h["city"] == "Hyderabad" for h in hits)
    assert len(hits) <= 5


def test_lookup_empty_query_returns_nothing():
    assert lookup_record.invoke({"query": "  "}) == "[]"


def test_send_message_is_demo_only():
    assert "(demo)" in send_message.invoke({"to": "Ravi", "text": "hello"})
