"""Tool: update_order_status (Day 7). RISKY: it changes the order record, so it needs a human "yes".

Shopify-style mock: adds a tag to the order and moves it to a new status. Only changes that
make sense are allowed (you can't confirm a prepaid order or start a return on an undelivered one).
"""
from __future__ import annotations

import json

from langchain_core.tools import tool

from app.tools import mock_services as mock
from app.tools.data import find_order
from app.tools.retry import call_with_retry

# tag -> (new status, statuses it may come from, COD orders only?)
TAG_RULES: dict[str, tuple[str, set[str], bool]] = {
    "COD-Confirmed": ("confirmed", {"placed"}, True),
    "COD-Cancelled": ("cancelled", {"placed", "confirmed"}, True),
    "COD-Unreachable": ("cancelled", {"placed"}, True),
    "Return-Initiated": ("return_requested", {"delivered"}, False),
    "Exchange-Initiated": ("exchange_requested", {"delivered"}, False),
}


def apply_tag(order_id: str, tag: str) -> dict:
    """Plain-Python update used by the tool and tests. Refuses changes that break the rules."""
    order = find_order(order_id)
    if order is None:
        return {"updated": False, "error": f"No order found for {order_id!r}."}
    oid = order["order_id"]
    if tag not in TAG_RULES:
        return {"updated": False, "order_id": oid, "error": f"Unknown tag {tag!r}. Allowed: {', '.join(TAG_RULES)}."}

    new_status, allowed_from, cod_only = TAG_RULES[tag]
    old_status = mock.current_status(order)
    if cod_only and order["payment_mode"] != "COD":
        return {"updated": False, "order_id": oid, "error": f"{tag} is only for COD orders."}
    if old_status not in allowed_from:
        return {"updated": False, "order_id": oid,
                "error": f"Can't apply {tag} to an order that is {old_status}."}

    try:
        tags = call_with_retry(mock.save_status, oid, new_status, tag)
    except mock.ServiceDown:
        return {"updated": False, "order_id": oid,
                "error": "our store system is not responding, so the order was not updated. "
                         "Please try again in a few minutes."}
    return {"updated": True, "order_id": oid, "old_status": old_status,
            "new_status": new_status, "tags": tags}


@tool
def update_order_status(order_id: str, tag: str) -> str:
    """Tag an order in the store and update its status (mock Shopify, nothing real changes).

    Needs human approval before it runs.
    tag must be one of: COD-Confirmed, COD-Cancelled, COD-Unreachable, Return-Initiated, Exchange-Initiated.
    Returns JSON with updated, old_status, new_status and tags, or an error.
    """
    return json.dumps(apply_tag(order_id, tag))
