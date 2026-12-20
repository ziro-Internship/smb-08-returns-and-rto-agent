"""Tool: analyze_return_photo (Day 7). Read-only, so it never needs approval.

Version 1 is a mock: our synthetic photos are placeholder links, so we check the link itself
(present? looks like an image?) and fake the "vision" result with keywords in the file name.
The output shape is what a real vision model would return, so it can be swapped in later.
Whatever this says, a human still sees the photo before any pickup is approved.
"""
from __future__ import annotations

import json
from urllib.parse import urlparse

from langchain_core.tools import tool

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


def inspect_photo(photo_url: str, reason: str = "") -> dict:
    """Plain-Python check used by the tool and tests. Returns valid / label_detected / finding."""
    url = (photo_url or "").strip()
    if not url:
        return {"valid": False, "photo_present": False, "label_detected": False,
                "finding": "No photo received. Ask the customer to send a clear photo of the product."}

    parts = urlparse(url)
    path = parts.path.lower()
    if parts.scheme not in ("http", "https") or not path.endswith(IMAGE_EXTENSIONS):
        return {"valid": False, "photo_present": True, "label_detected": False,
                "finding": "This doesn't look like an image link (jpg, png or webp)."}

    # Mock "vision": file names containing these words simulate a bad photo.
    if "blurry" in path:
        return {"valid": False, "photo_present": True, "label_detected": False,
                "finding": "Photo is too blurry. Ask for a clearer photo in good light."}
    label_detected = "nolabel" not in path
    finding = "Photo received, product tag visible." if label_detected else \
        "Photo received, but the product tag/label is not visible. Ask for a photo showing the tag."
    if reason:
        finding += f" Customer reported: {reason}. A human will review the photo before approval."
    return {"valid": label_detected, "photo_present": True, "label_detected": label_detected, "finding": finding}


@tool
def analyze_return_photo(photo_url: str, reason: str = "") -> str:
    """Check a customer's return photo: is there a photo, is it an image, is the product tag visible?

    Returns JSON: {"valid", "photo_present", "label_detected", "finding"}.
    If valid is false, ask the customer for a better photo using the finding text.
    """
    return json.dumps(inspect_photo(photo_url, reason))
