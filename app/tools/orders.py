"""Tool: lookup_order (Day 6). Read-only, so it never needs approval."""
from __future__ import annotations

import json

from langchain_core.tools import tool

from app.tools.data import load_orders, normalize_order_id, normalize_phone

# Fields the agent is allowed to see. The full street address stays out of the chat.
PUBLIC_FIELDS = [
    "order_id", "customer_name", "customer_phone", "city", "pincode", "payment_mode",
    "category", "product_name", "price_inr", "order_date", "delivery_date", "order_status",
]


def _public(order: dict) -> dict:
    """Keep only the fields the agent needs, and turn number fields back into numbers."""
    row = {key: order[key] for key in PUBLIC_FIELDS}
    row["price_inr"] = int(row["price_inr"])
    return row


def find_orders(order_id: str = "", phone: str = "") -> dict:
    """Plain-Python lookup used by the tool and by tests. Returns a result dict."""
    if order_id:
        wanted = normalize_order_id(order_id)
        matches = [o for o in load_orders() if o["order_id"] == wanted]
        searched = f"order id {wanted or order_id!r}"
    elif phone:
        wanted = normalize_phone(phone)
        matches = [o for o in load_orders() if wanted and o["customer_phone"] == wanted]
        searched = f"phone {wanted or phone!r}"
    else:
        return {"found": False, "orders": [], "error": "Give an order_id or a phone number."}

    if not matches:
        return {"found": False, "orders": [], "error": f"No order found for {searched}."}
    # newest first, so "my last order" is orders[0]
    matches.sort(key=lambda o: o["order_date"], reverse=True)
    return {"found": True, "orders": [_public(o) for o in matches]}


@tool
def lookup_order(order_id: str = "", phone: str = "") -> str:
    """Look up a customer's order by order id (e.g. ORD-10231) or by phone number.

    Returns JSON: {"found": true, "orders": [...]} newest first, or {"found": false, "error": "..."}.
    A phone number can have several orders. Use the order id when the customer gives one.
    """
    return json.dumps(find_orders(order_id, phone), ensure_ascii=False)
