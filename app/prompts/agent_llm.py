"""Connect the LLM to the prompts and tools (Day 8).

Two jobs:
1. build_agent_chain(): system prompt + chat history -> LLM that can call our 7 tools (.bind_tools).
2. classify_message(): one customer message -> IntentClassification (structured output).

If no model is configured (tests, offline) or the model call fails, classify_message falls back
to simple keyword rules, so the chat never crashes because of the LLM.
"""
from __future__ import annotations

import re

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate

from app.llm import OfflineLLM, get_llm
from app.prompts.schemas import IntentClassification
from app.prompts.system import CLASSIFY_PROMPT, SYSTEM_PROMPT
from app.tools import TOOLS


# Why the model failed and how often, for example {"RateLimitError": 7}. The eval report shows this.
model_failures: dict[str, int] = {}


def build_agent_chain(llm=None):
    """Return prompt | model-with-tools. Invoke it with {"messages": [...chat history...]}."""
    prompt = ChatPromptTemplate.from_messages([
        ("system", SYSTEM_PROMPT),
        ("placeholder", "{messages}"),  # the conversation so far goes here
    ])
    model = (llm or get_llm()).bind_tools(TOOLS)
    return prompt | model


def classify_message(text: str, llm=None) -> IntentClassification:
    """Turn one customer message into an IntentClassification. Never raises."""
    llm = llm or get_llm()
    if isinstance(llm, OfflineLLM):
        return classify_offline(text)
    try:
        structured = llm.with_structured_output(IntentClassification)
        result = structured.invoke([SystemMessage(content=CLASSIFY_PROMPT), HumanMessage(content=text)])
        if isinstance(result, IntentClassification):
            return result
        return IntentClassification.model_validate(result)
    except Exception as error:  # bad JSON, network error, rate limit...: fall back, don't crash the chat
        name = type(error).__name__
        model_failures[name] = model_failures.get(name, 0) + 1
        return classify_offline(text)


# ---------- offline fallback: simple keyword rules ----------

# (intent, words that signal it), checked top to bottom: first match wins.
INTENT_KEYWORDS: list[tuple[str, list[str]]] = [
    ("CONFIRM_COD", ["don't cancel", "dont cancel", "do not cancel", "cancel mat"]),  # must come before "cancel"
    ("REQUEST_EXCHANGE", ["exchange", "badal", "replace", "bigger size", "smaller size"]),
    ("REQUEST_RETURN", ["return", "refund", "paisa wapas", "money back", "wapas", "wapis", "vapas",
                        "take it back", "send it back", "send back"]),
    ("CANCEL_COD", ["cancel", "nahi chahiye", "don't want", "mat bhejo", "by mistake"]),
    ("CONFIRM_COD", ["confirm", "haan", "yes", "bhej do", "please deliver"]),
    ("ORDER_STATUS", ["kab aayega", "where is", "status", "track", "kab tak"]),
    ("COMPLAINT", ["angry", "worst", "terrible", "pathetic", "useless", "nobody is", "bakwas", "bekaar", "gussa"]),
]
REASON_KEYWORDS: list[tuple[str, list[str]]] = [
    ("damaged", ["damaged", "broken", "torn", "toota", "toot", "phata", "phati", "phate", "phat ga", "tooti", "kharab", "faded", "stain"]),
    ("wrong_item", ["wrong", "different product", "alag", "galat"]),
    ("size_issue", ["size", "chhota", "chhote", "bada", "bade", "tight", "loose", "fit"]),
    ("not_as_described", ["not as shown", "not what was shown", "cheap", "different from"]),
    ("changed_mind", ["don't need", "dont need", "changed my mind", "cheaper"]),
]
HINGLISH_WORDS = {"hai", "mera", "mujhe", "kar", "karna", "bhai", "nahi", "chahiye", "haan", "kab", "ka", "ke", "ko", "do"}
# exactly 5 digits, not part of a longer number like a phone (the (?<!\d) and \b check that)
ORDER_ID_PATTERN = re.compile(r"(?:ord[\s-]*|#)?(?<!\d)(\d{5})\b", re.IGNORECASE)


def _first_match(text: str, table: list[tuple[str, list[str]]]) -> str | None:
    """Return the label of the first row whose keywords appear in the text."""
    return next((label for label, words in table if any(w in text for w in words)), None)


# Phrases that mean "tell me the rules", not "return my order".
POLICY_PHRASES = ["policy", "can i return", "can i exchange", "return ho sakta", "exchange ho sakta",
                  "how many days", "kitne din", "return window"]


def is_policy_question(text: str) -> bool:
    """True for a general question about the rules. A message with an order number is never one."""
    if ORDER_ID_PATTERN.search(text):
        return False
    lowered = text.lower()
    for phrase in POLICY_PHRASES:
        if phrase in lowered:
            return True
    return False


def classify_offline(text: str) -> IntentClassification:
    """Keyword-based classifier. Used in tests and whenever the real LLM is unavailable."""
    lowered = text.lower()
    intent = _first_match(lowered, INTENT_KEYWORDS) or "OTHER"
    if is_policy_question(text):
        intent = "POLICY_QUESTION"
    reason = _first_match(lowered, REASON_KEYWORDS) if intent in ("REQUEST_RETURN", "REQUEST_EXCHANGE") else None
    found = ORDER_ID_PATTERN.search(text)
    language = "hinglish" if HINGLISH_WORDS & set(re.findall(r"[a-z]+", lowered)) else "english"
    return IntentClassification(intent=intent, order_id=found.group(1) if found else None,
                                reason=reason, language=language)
