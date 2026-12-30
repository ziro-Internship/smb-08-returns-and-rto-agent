"""Tool: confirm_cod_order (Day 7). RISKY: it contacts a customer, so it needs a human "yes".

Mocks a WhatsApp-style template message with two buttons: Confirm Order / Cancel Order.
It is still a mock: the Telegram bot (Day 12) does not send these messages yet.
"""
from __future__ import annotations

import json
from datetime import datetime

from langchain_core.tools import tool

from app.config import load_config
from app.tools import mock_services as mock
from app.tools.data import find_order

MOCK_PHONE_PREFIX = "+91-99999"      # house rule: only ever message synthetic numbers
BUTTONS = ["Confirm Order", "Cancel Order"]
TEMPLATE = (
    "Hi {name}! This is {shop}. You ordered {product} (Rs {price}) on Cash on Delivery, order {order_id}. "
    "Please confirm within {hours} hours so we can ship it."
)


def send_cod_confirmation(order_id: str) -> dict:
    """Plain-Python sender used by the tool and tests. Checks every safety rule first."""
    order = find_order(order_id)
    if order is None:
        return {"status": "failed", "error": f"No order found for {order_id!r}."}
    if order["payment_mode"] != "COD":
        return {"status": "skipped", "order_id": order["order_id"], "error": "Prepaid order, no COD confirmation needed."}
    if mock.current_status(order) not in ("placed", "confirmed"):
        return {"status": "skipped", "order_id": order["order_id"],
                "error": f"Order is already {mock.current_status(order)}, nothing to confirm."}
    if not order["customer_phone"].startswith(MOCK_PHONE_PREFIX):
        return {"status": "blocked", "order_id": order["order_id"], "error": "Not a synthetic test number."}
    config = load_config()
    max_attempts = config["cod_max_attempts"]
    attempt = mock.messages_sent_for(order["order_id"]) + 1
    if attempt > max_attempts:
        return {"status": "blocked", "order_id": order["order_id"],
                "error": f"Already tried {max_attempts} times; mark the order unreachable."}

    message = {
        "message_id": mock.new_id("wamid.MOCK-", 12),
        "status": "sent",
        "order_id": order["order_id"],
        "to": order["customer_phone"],
        "template": "cod_confirmation",
        "text": TEMPLATE.format(name=order["customer_name"].split()[0], product=order["product_name"],
                                price=order["price_inr"], order_id=order["order_id"],
                                shop=config["client_name"], hours=config["cod_confirm_within_hours"]),
        "buttons": BUTTONS,
        "attempt": attempt,
        "sent_at": datetime.now().isoformat(timespec="seconds"),
    }
    mock.SENT_MESSAGES.append(message)
    return message


@tool
def confirm_cod_order(order_id: str) -> str:
    """Send ONE customer a COD confirmation message with Confirm / Cancel buttons (mock, nothing real is sent).

    Needs human approval before it runs. Only for COD orders that are placed or confirmed.
    Returns JSON with status ("sent", "skipped", "blocked" or "failed") and message_id when sent.
    """
    return json.dumps(send_cod_confirmation(order_id), ensure_ascii=False)
