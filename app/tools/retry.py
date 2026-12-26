"""Retry helper (Day 13): outside services like Shiprocket and Shopify sometimes fail for a moment.

We try 3 times with a short wait. If it still fails, the tool returns a polite error, never a crash.
Only use this for calls that are safe to repeat (the same order is never booked twice).
"""
from __future__ import annotations

import time

from app.tools.mock_services import ServiceDown

MAX_TRIES = 3
WAIT_SECONDS = 0.5


def call_with_retry(service_call, *args):
    """Run service_call(*args). Try again if the service is down; after the last try, raise the error."""
    for attempt in range(1, MAX_TRIES + 1):
        try:
            return service_call(*args)
        except ServiceDown:
            if attempt == MAX_TRIES:
                raise
            time.sleep(WAIT_SECONDS)
