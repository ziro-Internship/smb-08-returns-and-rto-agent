"""Tool: book_reverse_pickup (Day 7). RISKY: it books a courier and starts a refund, so it needs a human "yes".

Shiprocket-style mock: returns an AWB (air waybill) tracking number and a pickup date.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from langchain_core.tools import tool

from app.tools import mock_services as mock
from app.tools.data import find_order, load_pincodes
from app.tools.retry import call_with_retry


def next_working_day(day: date) -> date:
    """The day after `day`, skipping Sunday (couriers in our mock don't pick up on Sundays)."""
    nxt = day + timedelta(days=1)
    return nxt + timedelta(days=1) if nxt.weekday() == 6 else nxt


def create_pickup(order_id: str, today: date | None = None) -> dict:
    """Plain-Python booking used by the tool and tests. Checks the order and pincode first."""
    order = find_order(order_id)
    if order is None:
        return {"booked": False, "status": "FAILED", "error": f"No order found for {order_id!r}."}
    oid = order["order_id"]
    if oid in mock.PICKUPS:  # never book twice: return the existing booking
        return {**mock.PICKUPS[oid], "note": "Pickup was already booked for this order."}
    if mock.current_status(order) != "delivered":
        return {"booked": False, "status": "FAILED", "order_id": oid,
                "error": f"Order is {mock.current_status(order)}, only delivered orders can be picked up."}

    area = load_pincodes().get(order["pincode"])
    if area is None:
        return {"booked": False, "status": "NOT_SERVICEABLE", "order_id": oid,
                "error": f"Pincode {order['pincode']} is not serviceable. Ask the customer to check the address."}
    if area["reverse_pickup_available"] != "True":
        return {"booked": False, "status": "NOT_SERVICEABLE", "order_id": oid,
                "error": f"No reverse pickup in {area['city']}. Ask the customer to self-ship the item."}

    booking = {
        "booked": True,
        "status": "SCHEDULED",
        "order_id": oid,
        "awb_number": mock.new_id("SR-RET-"),
        "courier": "Shiprocket (mock)",
        "pickup_date": next_working_day(today or date.today()).isoformat(),
        "pickup_city": area["city"],
    }
    try:
        return call_with_retry(mock.save_pickup, oid, booking)
    except mock.ServiceDown:
        return {"booked": False, "status": "SERVICE_DOWN", "order_id": oid,
                "error": "the courier service is not responding, so we couldn't confirm your pickup. "
                         "Please send your request again in a few minutes."}


@tool
def book_reverse_pickup(order_id: str) -> str:
    """Book a reverse pickup for a delivered order with the courier (mock, nothing real is booked).

    Needs human approval before it runs. The address and pincode come from the order itself.
    Returns JSON with booked, status, awb_number and pickup_date, or an error explaining why not.
    """
    return json.dumps(create_pickup(order_id))
