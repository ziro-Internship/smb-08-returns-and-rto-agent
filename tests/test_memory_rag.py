"""Tests for Day 10: conversation memory and return policy search. Run: python -m pytest -q"""
from datetime import date

import pytest

from app.graph import approve, build_graph, chat
from app.llm import OfflineLLM
from app.prompts.schemas import IntentClassification
from app.tools import mock_services as mock
from app.tools.data import load_policy
from app.tools.policy_search import search_policy, search_return_policy

ORDER = "ORD-10003"  # apparel, delivered a few days before 2026-12-17


@pytest.fixture(autouse=True)
def clean_mocks():
    mock.reset()
    yield
    mock.reset()


@pytest.fixture
def graph():
    return build_graph(OfflineLLM(), today=date(2026, 12, 17))


def reply(state) -> str:
    return state["messages"][-1].content


# ---------- policy search (RAG) ----------

@pytest.mark.parametrize("question, title", [
    ("Can I return perfume?", "cosmetics"),
    ("How many days to return shoes?", "footwear"),
    ("Can I exchange a bedsheet?", "home"),
    ("kya innerwear return ho sakta hai", "innerwear"),
    ("What is your return policy?", "all categories"),
])
def test_search_finds_the_right_rule(question, title):
    assert search_policy(question)[0]["title"] == title


def test_policy_text_uses_the_days_from_the_json():
    days = load_policy()["footwear"]["return_window_days"]
    assert f"within {days} days" in search_policy("shoes")[0]["text"]


def test_search_returns_nothing_for_an_unknown_product():
    assert search_policy("Can I return a laptop?") == []


def test_search_tool_returns_json():
    assert '"found": true' in search_return_policy.invoke({"question": "perfume"})


def test_agent_answers_perfume_from_the_policy(graph):
    out = chat(graph, "p1", "Can I return perfume?")
    assert out["status"] == "policy_answer"
    assert "cannot be returned" in reply(out)


def test_agent_does_not_invent_a_rule(graph):
    out = chat(graph, "p2", "Can I return a laptop?")
    assert out["status"] == "policy_not_found"


# ---------- memory ----------

def test_same_thread_remembers_and_other_thread_does_not(graph):
    chat(graph, "user-a", "I want to exchange, the size is too small")
    out_a = chat(graph, "user-a", ORDER)
    out_b = chat(graph, "user-b", ORDER)
    assert out_a["status"] == "awaiting_approval"  # remembered the exchange
    assert out_b["status"] == "help"               # new customer: nothing to remember


def test_policy_question_does_not_lose_the_open_request(graph):
    chat(graph, "m1", f"{ORDER} arrived damaged, I want a refund")
    chat(graph, "m1", "Can I return perfume?")
    out = chat(graph, "m1", "https://photos.example.com/good.jpg")
    assert out["order_id"] == ORDER
    assert out["status"] == "awaiting_approval"


def test_policy_question_keeps_the_pending_approval(graph):
    chat(graph, "m2", f"{ORDER} exchange please, size is too small")
    chat(graph, "m2", "Can I return perfume?")
    out = approve(graph, "m2")
    assert out["status"] == "approved_done"


def test_general_question_uses_the_remembered_order(graph):
    chat(graph, "m3", f"{ORDER} exchange please, size is too small")
    out = chat(graph, "m3", "How many days do I have?")
    assert "Apparel" in reply(out)
    assert "Footwear" not in reply(out)


def test_bare_order_id_continues_even_if_the_llm_mislabels_it(graph, monkeypatch):
    """Found on live Groq: 'ORD-10003' alone was labelled ORDER_STATUS and the return was forgotten."""
    chat(graph, "m4", "I want to return my order, the size is too small")

    def wrong_label(text, llm=None):
        return IntentClassification(intent="ORDER_STATUS", order_id=text)

    monkeypatch.setattr("app.nodes.classify_message", wrong_label)
    out = chat(graph, "m4", ORDER)
    assert out["flow_type"] == "RETURN"
    assert out["status"] == "awaiting_approval"
