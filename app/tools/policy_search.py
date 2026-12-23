"""Tool: search_return_policy (Day 10). Read-only, so it never needs approval.

This is the "R" (retrieval) in RAG:
1. Turn data/return_policy.json into short text pieces ("chunks"), each with search keywords.
2. Compare the customer's words with each chunk's keywords.
3. Return the text of the best matching chunks.

The policy text is built from the same JSON file that check_return_eligibility uses,
so the answer a customer reads can never disagree with the rule we apply.
"""
from __future__ import annotations

import json
import re

from langchain_core.tools import tool

from app.tools.data import load_policy

MAX_RESULTS = 2

# Words a customer may use for each product category (English and Hinglish).
CATEGORY_KEYWORDS = {
    "apparel": ["apparel", "clothes", "clothing", "kapde", "kurta", "kurti", "saree", "shirt",
                "tshirt", "jeans", "dress", "jacket", "top", "hoodie"],
    "footwear": ["footwear", "shoe", "sneaker", "sandal", "slipper", "heel", "joote", "chappal"],
    "home": ["home", "bedsheet", "curtain", "cushion", "pillow", "towel", "lamp", "dinner"],
    "innerwear": ["innerwear", "underwear", "bra", "brief", "boxer", "vest", "sock", "lingerie"],
    "cosmetics": ["cosmetic", "makeup", "perfume", "lipstick", "cream", "serum", "kajal",
                  "facewash", "sunscreen"],
}


def category_text(rule: dict) -> str:
    """Write one category's rule from the JSON as a plain English sentence."""
    name = rule["category"].capitalize()
    days = rule["return_window_days"]

    if not rule["returnable"]:
        return f"{name} items cannot be returned or exchanged."

    text = f"{name} items can be returned within {days} days of delivery."
    if rule["exchangeable"]:
        text = text + f" They can also be exchanged within {days} days."
    else:
        text = text + " They cannot be exchanged."
    return text


def build_chunks() -> list[dict]:
    """Build the searchable policy document: one chunk per category, plus two general chunks."""
    policy = load_policy()
    chunks = []
    all_rules = []

    for category in policy:
        text = category_text(policy[category])
        all_rules.append(text)
        keywords = CATEGORY_KEYWORDS.get(category, [category])
        chunks.append({"title": category, "keywords": keywords, "text": text})

    chunks.append({
        "title": "damaged or wrong item",
        "keywords": ["damaged", "damage", "broken", "torn", "defective", "wrong", "photo", "toota", "phata"],
        "text": "If an item arrives damaged or is the wrong item, we need a clear photo of it. "
                "Our team reviews every such request before it is approved.",
    })
    chunks.append({
        "title": "all categories",
        "keywords": ["policy", "rule", "window", "day", "din"],
        "text": " ".join(all_rules),
    })
    return chunks


def get_words(text: str) -> set[str]:
    """Split text into lowercase words. 'Shoes' gives both 'shoes' and 'shoe'."""
    cleaned = text.lower().replace("t-shirt", "tshirt")
    words = set()
    for word in re.findall(r"[a-z]+", cleaned):
        words.add(word)
        if word.endswith("s"):
            words.add(word[:-1])
    return words


def search_policy(question: str) -> list[dict]:
    """Return the best matching policy chunks (at most 2), or an empty list if nothing matches."""
    words = get_words(question)
    matches = []

    for chunk in build_chunks():
        score = 0
        for keyword in chunk["keywords"]:
            if keyword in words:
                score = score + 1
        if score > 0:
            matches.append({"title": chunk["title"], "text": chunk["text"], "score": score})

    # A specific answer (perfume) is better than the full list of rules.
    specific = []
    for match in matches:
        if match["title"] != "all categories":
            specific.append(match)
    if specific:
        matches = specific

    matches.sort(key=get_score, reverse=True)
    return matches[:MAX_RESULTS]


def get_score(match: dict) -> int:
    """Used to sort matches: the highest score comes first."""
    return match["score"]


@tool
def search_return_policy(question: str) -> str:
    """Search the brand's return policy. Use it for general questions with no order number,
    for example "Can I return perfume?" or "How many days do I have to return shoes?".

    Args:
        question: the customer's question, in English or Hinglish.

    Returns JSON with found (true/false) and results (title and policy text).
    Answer only from this text. For a real order use check_return_eligibility instead.
    """
    results = search_policy(question)
    return json.dumps({"found": len(results) > 0, "results": results})
