"""Read the synthetic data files in data/ (Day 6).

All tools get their data through these small helpers, so if we move from CSV files to a
real database later, only this file changes.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def load_orders() -> list[dict]:
    """Return every row of data/orders.csv as a dict (all values are strings, like in the CSV)."""
    path = DATA_DIR / "orders.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_policy() -> dict[str, dict]:
    """Return the return policy keyed by category, e.g. policy["apparel"]["return_window_days"]."""
    path = DATA_DIR / "return_policy.json"
    if not path.exists():
        return {}
    rules = json.loads(path.read_text(encoding="utf-8"))
    return {rule["category"]: rule for rule in rules}


def load_pincodes() -> dict[str, dict]:
    """Return data/pincodes.csv keyed by pincode, e.g. pincodes["500032"]["reverse_pickup_available"]."""
    path = DATA_DIR / "pincodes.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {row["pincode"]: row for row in csv.DictReader(f)}


def normalize_order_id(raw: str) -> str:
    """Turn what a customer types into our format: 'ord 10231', '#10231', '10231' -> 'ORD-10231'."""
    digits = re.sub(r"\D", "", raw or "")
    return f"ORD-{digits}" if digits else ""


def normalize_phone(raw: str) -> str:
    """Turn '9999900001', '+91 99999 00001' or '+91-9999900001' into '+91-9999900001'."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return f"+91-{digits}" if len(digits) == 10 else ""


def find_order(order_id: str) -> dict | None:
    """Return the order with this id, or None if it does not exist."""
    wanted = normalize_order_id(order_id)
    return next((o for o in load_orders() if o["order_id"] == wanted), None)
