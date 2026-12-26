"""Input guardrails (Day 11): check the customer's message before any lookup runs.

These are plain Python checks. The LLM is not asked, so it cannot be tricked into skipping them.
"""
from __future__ import annotations

import re

MAX_MESSAGE_LENGTH = 1000

# Our order ids are ORD- plus exactly 5 digits, for example ORD-10231.
VALID_ORDER_ID = re.compile(r"ORD-[0-9]{5}")

# Three ways a customer may write an order id: "ORD-10231", "ORD 10231" and "#10231".
ORDER_ID_ATTEMPTS = [
    re.compile(r"\bORD\s*-\s*(\w*)", re.IGNORECASE),
    re.compile(r"\bORD\s*(\d+)", re.IGNORECASE),
    re.compile(r"#(\d+)"),
]

# A complete order id inside a sentence: "ORD-10231", "ORD 10231" or "#10231".
COMPLETE_ORDER_ID = re.compile(r"(?:\bORD[\s-]*|#)(\d{5})\b", re.IGNORECASE)


def is_valid_order_id(order_id: str) -> bool:
    """True only for ORD- plus exactly 5 digits."""
    return VALID_ORDER_ID.fullmatch(order_id) is not None


def has_bad_order_id(text: str) -> bool:
    """True if the customer tried to write an order id but the format is wrong, like ORD-12."""
    for pattern in ORDER_ID_ATTEMPTS:
        for written_id in pattern.findall(text):
            if not is_valid_order_id("ORD-" + written_id):
                return True
    return False


def has_many_orders(text: str) -> bool:
    """True if the message names two or more different orders."""
    return len(set(COMPLETE_ORDER_ID.findall(text))) > 1


def is_wrong_number(text: str) -> bool:
    """True if the message is only a number, but not 5 digits, like "123"."""
    number = text.strip()
    return number.isdigit() and len(number) != 5


def order_id_is_in_text(order_id: str, text: str) -> bool:
    """True if the customer really wrote this number. Stops the LLM from inventing an order id."""
    digits = order_id.replace("ORD-", "")
    return digits in text


def find_input_problem(text: str) -> str | None:
    """Return 'invalid_message', 'bad_order_id', 'many_orders', or None when the message is fine."""
    if not text.strip():
        return "invalid_message"
    if len(text) > MAX_MESSAGE_LENGTH:
        return "invalid_message"
    if has_bad_order_id(text):
        return "bad_order_id"
    if has_many_orders(text):
        return "many_orders"
    return None
