"""Structured outputs (Day 8): the exact shape we want back from the LLM, checked by Pydantic.

Instead of reading free text, we ask the model to fill in IntentClassification.
Pydantic rejects anything outside the allowed values, so the graph can trust the result.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.tools.data import normalize_order_id

Intent = Literal["REQUEST_RETURN", "REQUEST_EXCHANGE", "CONFIRM_COD", "CANCEL_COD", "ORDER_STATUS",
                 "POLICY_QUESTION", "COMPLAINT", "OTHER"]
Reason = Literal["damaged", "wrong_item", "size_issue", "not_as_described", "changed_mind"]

# intent -> flow_type used in the graph state (see DESIGN.md)
FLOW_TYPES: dict[str, str] = {
    "REQUEST_RETURN": "RETURN",
    "REQUEST_EXCHANGE": "EXCHANGE",
    "CONFIRM_COD": "COD",
    "CANCEL_COD": "COD",
    "ORDER_STATUS": "OTHER",
    "POLICY_QUESTION": "OTHER",
    "COMPLAINT": "OTHER",
    "OTHER": "OTHER",
}


class IntentClassification(BaseModel):
    """What one customer message means. The LLM fills this in; it never decides eligibility."""

    intent: Intent = Field(description="What the customer wants. Pick exactly one.")
    order_id: str | None = Field(
        default=None, description="Order number written in the message, e.g. ORD-10231. Empty if none. Never invent one.")
    reason: Reason | None = Field(
        default=None, description="Why they want a return or exchange. Empty for COD and other messages.")
    language: Literal["english", "hinglish"] = Field(
        default="english", description="hinglish if Hindi words are written in English letters.")

    @field_validator("order_id")
    @classmethod
    def clean_order_id(cls, value: str | None) -> str | None:
        """'ord 10231', '#10231' or '10231' -> 'ORD-10231'; anything without digits -> None."""
        return normalize_order_id(value or "") or None

    @property
    def flow_type(self) -> str:
        """RETURN, EXCHANGE, COD or OTHER: which path of the graph this message starts."""
        return FLOW_TYPES[self.intent]

    @property
    def request_type(self) -> str | None:
        """'return' or 'exchange' for check_return_eligibility, None for other intents."""
        return {"REQUEST_RETURN": "return", "REQUEST_EXCHANGE": "exchange"}.get(self.intent)
