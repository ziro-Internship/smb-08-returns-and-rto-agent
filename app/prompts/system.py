"""Load the prompt texts (Day 8).

Prompts live in .md files next to this one, so a brand owner can change the wording
without touching Python. This module just reads them once and exposes them as constants.
"""
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent


def load_prompt(name: str) -> str:
    """Return the text of app/prompts/<name>.md."""
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8").strip()


SYSTEM_PROMPT = load_prompt("system")            # the agent's role, tools and hard rules
CLASSIFY_PROMPT = load_prompt("classify_intent")  # how to turn one message into an IntentClassification
