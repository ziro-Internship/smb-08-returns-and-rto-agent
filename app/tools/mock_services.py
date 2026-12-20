"""Mock outside services (Day 7): WhatsApp/Telegram, Shiprocket and Shopify, all in memory.

Nothing real is sent, booked or charged. Every action is just recorded in the dicts below,
so we can see what the agent *would* have done. data/orders.csv is never changed.
Restarting Python (or calling reset()) clears everything, which keeps tests independent.
"""
from __future__ import annotations

import uuid

SENT_MESSAGES: list[dict] = []          # every message "sent" (messaging mock)
PICKUPS: dict[str, dict] = {}           # order_id -> booked pickup (Shiprocket mock)
STATUS_UPDATES: dict[str, str] = {}     # order_id -> new status (Shopify mock)
ORDER_TAGS: dict[str, list[str]] = {}   # order_id -> tags like "COD-Confirmed" (Shopify mock)


def reset() -> None:
    """Forget every mock action. Tests call this so one test can't affect another."""
    SENT_MESSAGES.clear()
    PICKUPS.clear()
    STATUS_UPDATES.clear()
    ORDER_TAGS.clear()


def new_id(prefix: str, length: int = 8) -> str:
    """Make a random id like 'SR-RET-1A2B3C4D', in the style a real service would return."""
    return f"{prefix}{uuid.uuid4().hex[:length].upper()}"


def current_status(order: dict) -> str:
    """The order's status after any mock updates, falling back to the CSV value."""
    return STATUS_UPDATES.get(order["order_id"], order["order_status"])


def messages_sent_for(order_id: str) -> int:
    """How many messages the agent has already sent about this order."""
    return sum(1 for m in SENT_MESSAGES if m["order_id"] == order_id)
