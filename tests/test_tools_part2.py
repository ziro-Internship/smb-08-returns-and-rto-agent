"""Tests for the action tools (Day 7). Run: pytest -q

All four tools are mocks: nothing real is sent, booked or changed, and data/orders.csv is
never written. The fixture below wipes the mock services before every test.
"""
import json
import re
from datetime import date

import pytest

from app.config import load_config
from app.tools import NEEDS_APPROVAL
from app.tools import logistics
from app.tools import mock_services as mock
from app.tools.data import load_orders, load_pincodes
from app.tools.logistics import book_reverse_pickup, next_working_day
from app.tools.messaging import confirm_cod_order
from app.tools.photos import analyze_return_photo
from app.tools.shopify import update_order_status


@pytest.fixture(autouse=True)
def clean_mocks():
    """Start every test with no messages, pickups or status changes recorded."""
    mock.reset()
    yield
    mock.reset()


def first_order(check) -> dict:
    """First order in data/orders.csv for which check(order) is True."""
    return next(o for o in load_orders() if check(o))


def call(tool, **args) -> dict:
    """Run a LangChain tool and turn its JSON answer into a dict."""
    return json.loads(tool.invoke(args))


PINCODES = load_pincodes()
COD_PLACED = first_order(lambda o: o["payment_mode"] == "COD" and o["order_status"] == "placed")
PREPAID = first_order(lambda o: o["payment_mode"] == "Prepaid")
DELIVERED_PICKUP_OK = first_order(
    lambda o: o["order_status"] == "delivered" and PINCODES[o["pincode"]]["reverse_pickup_available"] == "True")
DELIVERED_NO_PICKUP = first_order(
    lambda o: o["order_status"] == "delivered" and o["pincode"] in PINCODES
    and PINCODES[o["pincode"]]["reverse_pickup_available"] == "False")


# ---------- confirm_cod_order (messaging) ----------

def test_cod_confirmation_is_sent_with_two_buttons():
    result = call(confirm_cod_order, order_id=COD_PLACED["order_id"])
    assert result["status"] == "sent"
    assert result["message_id"].startswith("wamid.MOCK-")
    assert result["buttons"] == ["Confirm Order", "Cancel Order"]
    assert result["to"] == COD_PLACED["customer_phone"]
    assert COD_PLACED["order_id"] in result["text"]
    assert len(mock.SENT_MESSAGES) == 1  # exactly one message, one customer


def test_cod_confirmation_skips_prepaid_orders():
    result = call(confirm_cod_order, order_id=PREPAID["order_id"])
    assert result["status"] == "skipped"
    assert mock.SENT_MESSAGES == []


def test_cod_confirmation_stops_after_max_attempts():
    max_attempts = load_config()["cod_max_attempts"]
    for _ in range(max_attempts):
        assert call(confirm_cod_order, order_id=COD_PLACED["order_id"])["status"] == "sent"
    result = call(confirm_cod_order, order_id=COD_PLACED["order_id"])
    assert result["status"] == "blocked"
    assert len(mock.SENT_MESSAGES) == max_attempts


def test_cod_confirmation_missing_order_fails_cleanly():
    assert call(confirm_cod_order, order_id="ORD-00000")["status"] == "failed"


# ---------- analyze_return_photo (documents / photos) ----------

def test_missing_photo_is_flagged():
    result = call(analyze_return_photo, photo_url="")
    assert result["valid"] is False
    assert result["photo_present"] is False
    assert "No photo" in result["finding"]


def test_good_photo_is_valid_with_label():
    result = call(analyze_return_photo, photo_url="https://photos.example.com/RET-0001.jpg", reason="damaged")
    assert result == {**result, "valid": True, "photo_present": True, "label_detected": True}
    assert "human will review" in result["finding"]


def test_photo_without_visible_label_is_flagged():
    result = call(analyze_return_photo, photo_url="https://photos.example.com/RET-0002-nolabel.jpg")
    assert result["valid"] is False
    assert result["label_detected"] is False


def test_blurry_photo_is_flagged():
    result = call(analyze_return_photo, photo_url="https://photos.example.com/RET-0003-blurry.png")
    assert result["valid"] is False
    assert "blurry" in result["finding"]


def test_non_image_link_is_flagged():
    result = call(analyze_return_photo, photo_url="https://photos.example.com/invoice.pdf")
    assert result["valid"] is False
    assert result["photo_present"] is True


# ---------- book_reverse_pickup (logistics) ----------

def test_pickup_returns_valid_awb_and_date():
    result = call(book_reverse_pickup, order_id=DELIVERED_PICKUP_OK["order_id"])
    assert result["booked"] is True
    assert result["status"] == "SCHEDULED"
    assert re.fullmatch(r"SR-RET-[0-9A-F]{8}", result["awb_number"])
    assert date.fromisoformat(result["pickup_date"]) > date.today()


def test_pickup_is_never_booked_twice():
    first = call(book_reverse_pickup, order_id=DELIVERED_PICKUP_OK["order_id"])
    second = call(book_reverse_pickup, order_id=DELIVERED_PICKUP_OK["order_id"])
    assert second["awb_number"] == first["awb_number"]
    assert len(mock.PICKUPS) == 1


def test_pickup_refused_where_courier_does_not_go():
    result = call(book_reverse_pickup, order_id=DELIVERED_NO_PICKUP["order_id"])
    assert result["booked"] is False
    assert result["status"] == "NOT_SERVICEABLE"
    assert "self-ship" in result["error"]


def test_pickup_refused_for_bad_pincode(monkeypatch):
    fake = {**DELIVERED_PICKUP_OK, "order_id": "ORD-99999", "pincode": "000000"}
    monkeypatch.setattr(logistics, "find_order", lambda _id: fake)
    result = logistics.create_pickup("ORD-99999")
    assert result["booked"] is False
    assert "not serviceable" in result["error"]


def test_pickup_refused_for_undelivered_order():
    result = call(book_reverse_pickup, order_id=COD_PLACED["order_id"])
    assert result["booked"] is False
    assert "only delivered orders" in result["error"]


def test_next_working_day_skips_sunday():
    saturday = date(2026, 12, 19)
    assert next_working_day(saturday) == date(2026, 12, 21)  # Monday
    assert next_working_day(date(2026, 12, 21)) == date(2026, 12, 22)


# ---------- update_order_status (Shopify) ----------

def test_cod_confirmed_tag_updates_status():
    result = call(update_order_status, order_id=COD_PLACED["order_id"], tag="COD-Confirmed")
    assert result["updated"] is True
    assert result["old_status"] == "placed"
    assert result["new_status"] == "confirmed"
    assert result["tags"] == ["COD-Confirmed"]


def test_cod_tag_refused_on_prepaid_order():
    result = call(update_order_status, order_id=PREPAID["order_id"], tag="COD-Cancelled")
    assert result["updated"] is False
    assert "only for COD" in result["error"]


def test_return_initiated_only_on_delivered_order():
    ok = call(update_order_status, order_id=DELIVERED_PICKUP_OK["order_id"], tag="Return-Initiated")
    assert ok["new_status"] == "return_requested"
    refused = call(update_order_status, order_id=COD_PLACED["order_id"], tag="Return-Initiated")
    assert refused["updated"] is False


def test_unknown_tag_is_refused():
    result = call(update_order_status, order_id=COD_PLACED["order_id"], tag="Free-Refund")
    assert result["updated"] is False
    assert "Unknown tag" in result["error"]


def test_status_change_is_seen_by_the_other_tools():
    call(update_order_status, order_id=COD_PLACED["order_id"], tag="COD-Cancelled")
    result = call(confirm_cod_order, order_id=COD_PLACED["order_id"])
    assert result["status"] == "skipped"  # no message to a cancelled order


def test_csv_data_is_never_changed():
    before = {o["order_id"]: o["order_status"] for o in load_orders()}
    call(update_order_status, order_id=COD_PLACED["order_id"], tag="COD-Confirmed")
    call(book_reverse_pickup, order_id=DELIVERED_PICKUP_OK["order_id"])
    after = {o["order_id"]: o["order_status"] for o in load_orders()}
    assert before == after


# ---------- approval list ----------

def test_risky_tools_need_approval():
    assert {"confirm_cod_order", "book_reverse_pickup", "update_order_status"} <= NEEDS_APPROVAL
    assert "analyze_return_photo" not in NEEDS_APPROVAL  # read-only
