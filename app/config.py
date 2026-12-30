"""Load the shop's settings (Day 17).

config/client.yaml holds everything that changes from one shop to the next.
Set CLIENT_CONFIG in .env to use another file, for example config/client_b.yaml.
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILE = "config/client.yaml"

# Every setting the agent needs, and the type of value it must have.
REQUIRED_SETTINGS = {
    "client_name": str,
    "support_contact": str,
    "return_window_days": int,
    "non_returnable": list,
    "photo_required": bool,
    "categories": dict,
    "cod_confirm_within_hours": int,
    "cod_max_attempts": int,
}


def load_config() -> dict:
    """Read the shop's settings file, check it, and return it as a dict."""
    file_name = os.getenv("CLIENT_CONFIG", "").strip() or DEFAULT_FILE
    path = ROOT / file_name
    if not path.exists():
        raise ValueError(f"Settings file not found: {file_name}")
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    check_config(config, file_name)
    return config


def check_config(config: dict, file_name: str) -> None:
    """Stop with a clear message if a setting is missing or wrong. A wrong rule is worse than no agent."""
    if type(config) is not dict:
        raise ValueError(f"{file_name}: the file is empty or not in the right format")

    for name, expected_type in REQUIRED_SETTINGS.items():
        if name not in config:
            raise ValueError(f"{file_name}: {name} is missing")
        if type(config[name]) is not expected_type:
            raise ValueError(f"{file_name}: {name} has the wrong kind of value (expected: {expected_type.__name__})")
        if expected_type is int and config[name] < 1:
            raise ValueError(f"{file_name}: {name} must be 1 or more")

    for category, settings in config["categories"].items():
        if type(settings) is not dict or type(settings.get("exchangeable")) is not bool:
            raise ValueError(f"{file_name}: {category} needs exchangeable: true or false")
        if type(settings.get("keywords")) is not list:
            raise ValueError(f"{file_name}: {category} needs a list of keywords")
        window = settings.get("return_window_days", config["return_window_days"])
        if type(window) is not int or window < 1:
            raise ValueError(f"{file_name}: return_window_days of {category} must be a number, 1 or more")

    for category in config["non_returnable"]:
        if category not in config["categories"]:
            raise ValueError(f"{file_name}: {category} is in non_returnable but not in categories")


def load_policy() -> dict[str, dict]:
    """Return the return rules for each category, e.g. policy["apparel"]["return_window_days"]."""
    config = load_config()
    policy = {}
    for category, settings in config["categories"].items():
        returnable = category not in config["non_returnable"]
        policy[category] = {
            "category": category,
            "returnable": returnable,
            "exchangeable": returnable and settings["exchangeable"],
            "return_window_days": settings.get("return_window_days", config["return_window_days"]),
            "photo_required": config["photo_required"],
            "keywords": settings["keywords"],
        }
    return policy
