"""Tool: check_return_eligibility (Day 6). Read-only, so it never needs approval.

House rule: the LLM never does date maths or policy decisions. All of it happens here,
in plain Python, using the order's delivery_date and the rules in config/client.yaml.
"""
from __future__ import annotations

import json
from datetime import date

from langchain_core.tools import tool

from app.config import load_policy
from app.tools import mock_services as mock
from app.tools.data import find_order

# Reasons where we need a photo as proof before anything goes ahead.
PHOTO_REASONS = {"damaged", "wrong_item", "not_as_described"}
# Reasons that can turn a non-returnable item into an exception for the founder.
EXCEPTION_REASONS = {"damaged", "wrong_item"}


def _result(order: dict, status: str, why: str, rule: dict | None = None,
            days: int | None = None, request_type: str = "return", reason: str = "") -> dict:
    """Build the answer in one fixed shape, so callers and tests always see the same keys."""
    refund = int(order["price_inr"]) if request_type == "return" and status != "not_eligible" else 0
    return {
        "order_id": order["order_id"],
        "eligible": status == "eligible",
        "eligibility_status": status,  # eligible / not_eligible / needs_exception
        "eligibility_reason": why,
        "days_since_delivery": days,
        "return_window_days": rule["return_window_days"] if rule else None,
        "photo_required": bool(rule and rule["photo_required"] and reason in PHOTO_REASONS),
        "refund_amount_inr": refund,
    }


def evaluate_eligibility(order: dict, policy: dict[str, dict], request_type: str,
                         reason: str, today: date) -> dict:
    """Apply the return policy to one order. Pure function: same inputs, same answer.

    Checks, in order: delivered? -> date makes sense? -> returnable category?
    -> inside the window? -> exchange allowed?
    """
    if order["order_status"] != "delivered" or not order["delivery_date"]:
        return _result(order, "not_eligible", f"order is not delivered yet (status: {order['order_status']})")

    rule = policy.get(order["category"])
    if rule is None:
        return _result(order, "not_eligible", f"no return policy for category {order['category']!r}")

    days = (today - date.fromisoformat(order["delivery_date"])).days
    if days < 0:
        return _result(order, "not_eligible", "delivery date is after today, please check the date", rule, days)

    if not rule["returnable"]:
        if reason in EXCEPTION_REASONS:
            why = f"{order['category']} is non-returnable, but the item was reported {reason}: needs founder approval"
            return _result(order, "needs_exception", why, rule, days, request_type, reason)
        return _result(order, "not_eligible", f"{order['category']} is non-returnable", rule, days)

    window = rule["return_window_days"]
    if days > window:
        why = f"delivered {days} days ago, the return window is {window} days"
        return _result(order, "not_eligible", why, rule, days)

    if request_type == "exchange" and not rule["exchangeable"]:
        return _result(order, "not_eligible", f"{order['category']} cannot be exchanged", rule, days)

    why = f"delivered {days} days ago, within the {window}-day window"
    return _result(order, "eligible", why, rule, days, request_type, reason)


@tool
def check_return_eligibility(order_id: str, request_type: str = "return", reason: str = "",
                             today: str = "") -> str:
    """Check if an order can be returned or exchanged, using the brand's return policy.

    Args:
        order_id: e.g. ORD-10231.
        request_type: "return" (refund) or "exchange".
        reason: damaged, wrong_item, size_issue, not_as_described or changed_mind.
        today: optional YYYY-MM-DD, only for testing. Leave empty to use today's date.

    Returns JSON with eligible (true/false), eligibility_status, eligibility_reason,
    days_since_delivery, photo_required and refund_amount_inr. Never guess these yourself.
    """
    order = find_order(order_id)
    if order is None:
        return json.dumps({"order_id": order_id, "eligible": False, "eligibility_status": "not_found",
                           "eligibility_reason": f"No order found for {order_id!r}."})
    if order["order_id"] in mock.PICKUPS:  # don't ask the team to approve the same thing twice
        why = "a pickup is already booked for this order"
        return json.dumps(_result(order, "not_eligible", why))
    check_date = date.fromisoformat(today) if today else date.today()
    result = evaluate_eligibility(order, load_policy(), request_type.lower(), reason.lower(), check_date)
    return json.dumps(result)
