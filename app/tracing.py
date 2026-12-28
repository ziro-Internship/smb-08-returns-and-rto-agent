"""Langfuse tracing (Day 15): record every step of a conversation, so we can see why something went wrong.

Tracing is on only when both Langfuse keys are in .env. Without them the agent works the same, untraced.
Phone numbers and Telegram chat ids are hidden before anything leaves this computer.
"""
from __future__ import annotations

import hashlib
import os
import re

PHONE_NUMBER = re.compile(r"(\+91[- ]?)?\b\d{10}\b")
TELEGRAM_CHAT = re.compile(r"telegram-\d+")

_handlers = []  # holds our one Langfuse handler after the first use


def tracing_is_on() -> bool:
    """True only if both keys are set."""
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    return public_key != "" and secret_key != ""


def hide_private(text: str) -> str:
    """Replace phone numbers and Telegram chat ids."""
    text = TELEGRAM_CHAT.sub("telegram-[hidden]", text)
    return PHONE_NUMBER.sub("[phone hidden]", text)


def mask(data, **_kwargs):
    """Langfuse calls this for everything it is about to send."""
    if isinstance(data, str):
        return hide_private(data)
    if isinstance(data, dict):
        return {key: mask(value) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [mask(item) for item in data]
    if data is None or isinstance(data, (bool, float)):
        return data
    return hide_private(str(data))


def get_callbacks() -> list:
    """Return the Langfuse handler for a graph run, or an empty list when tracing is off."""
    if not tracing_is_on():
        return []
    if not _handlers:
        from langfuse import Langfuse
        from langfuse.langchain import CallbackHandler

        Langfuse(mask=mask)  # reads the keys and the host from .env
        _handlers.append(CallbackHandler())
    return _handlers


def session_name(thread_id: str) -> str:
    """A code name for the conversation: groups its traces without showing the chat id."""
    return "chat-" + hashlib.sha256(thread_id.encode()).hexdigest()[:12]


def send_traces() -> None:
    """Send waiting traces now. Needed before a short script ends."""
    if _handlers:
        from langfuse import get_client

        get_client().flush()
