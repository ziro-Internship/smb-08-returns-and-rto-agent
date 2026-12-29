"""Mock outside services (Day 7): WhatsApp/Telegram, Shiprocket and Shopify, all in memory.

Nothing real is sent, booked or charged. Every action is just recorded in the dicts below,
so we can see what the agent *would* have done. data/orders.csv is never changed.
Bookings and order changes are saved in the database when there is one (app/storage.py, Day 16).
Calling reset() clears everything, which keeps tests independent.
"""
from __future__ import annotations

import uuid

from app.storage import SavedDict

SENT_MESSAGES: list[dict] = []          # every message "sent" (messaging mock)
PICKUPS = SavedDict("pickups")                # order_id -> booked pickup (Shiprocket mock)
STATUS_UPDATES = SavedDict("status_updates")  # order_id -> new status (Shopify mock)
ORDER_TAGS = SavedDict("order_tags")          # order_id -> tags like "COD-Confirmed" (Shopify mock)

# Pretend a service is down: {"courier": 2} makes the next 2 courier calls fail (used by the tests).
FAILURES: dict[str, int] = {}


class ServiceDown(Exception):
    """An outside service did not answer (timeout or server error)."""


def fail_if_down(service: str) -> None:
    """Raise ServiceDown while this service still has pretend failures left."""
    if FAILURES.get(service, 0) > 0:
        FAILURES[service] -= 1
        raise ServiceDown(service)


def save_pickup(order_id: str, booking: dict) -> dict:
    """The Shiprocket call. A repeated call for the same order returns the first booking."""
    fail_if_down("courier")
    if order_id not in PICKUPS:
        PICKUPS[order_id] = booking
    return PICKUPS[order_id]


def save_status(order_id: str, new_status: str, tag: str) -> list[str]:
    """The Shopify call. Saves the new status and returns the order's tags."""
    fail_if_down("store")
    STATUS_UPDATES[order_id] = new_status
    tags = list(ORDER_TAGS.get(order_id, []))
    if tag not in tags:
        tags.append(tag)
    ORDER_TAGS[order_id] = tags
    return tags


def reset() -> None:
    """Forget every mock action. Tests call this so one test can't affect another."""
    SENT_MESSAGES.clear()
    PICKUPS.clear()
    STATUS_UPDATES.clear()
    ORDER_TAGS.clear()
    FAILURES.clear()


def forget_order(order_id: str) -> None:
    """Undo the mock actions for one order, so the demo can be tried again."""
    PICKUPS.pop(order_id)
    STATUS_UPDATES.pop(order_id)
    ORDER_TAGS.pop(order_id)


def new_id(prefix: str, length: int = 8) -> str:
    """Make a random id like 'SR-RET-1A2B3C4D', in the style a real service would return."""
    return f"{prefix}{uuid.uuid4().hex[:length].upper()}"


def current_status(order: dict) -> str:
    """The order's status after any mock updates, falling back to the CSV value."""
    return STATUS_UPDATES.get(order["order_id"], order["order_status"])


def messages_sent_for(order_id: str) -> int:
    """How many messages the agent has already sent about this order."""
    return sum(1 for m in SENT_MESSAGES if m["order_id"] == order_id)
