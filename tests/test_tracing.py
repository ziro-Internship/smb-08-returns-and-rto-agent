"""Tracing and Day 15 fixes. Nothing is sent to Langfuse: traces go to a list in memory."""
from datetime import date

import langfuse
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import tracing
from app.graph import approve, build_graph, chat
from app.llm import OfflineLLM
from app.prompts import agent_llm
from app.prompts.agent_llm import classify_message, classify_offline
from app.tools import mock_services as mock

CHAT_ID = "1234567890"  # made up
PHONE = "9999900003"
THREAD = f"telegram-{CHAT_ID}-{PHONE}"


@pytest.fixture
def graph():
    mock.reset()
    yield build_graph(OfflineLLM(), today=date(2026, 12, 17))
    mock.reset()


# ---------------- tracing ----------------

def test_tracing_is_off_without_keys():
    assert tracing.get_callbacks() == []


def test_private_numbers_are_hidden():
    data = {"phone": "+91-9999900003", "list": [THREAD, 5, None], "order": "ORD-10003"}
    hidden = tracing.mask(data)
    assert PHONE not in str(hidden)
    assert CHAT_ID not in str(hidden)
    assert hidden["order"] == "ORD-10003"  # still useful for finding problems


def test_trace_has_the_steps_but_no_private_numbers(graph, monkeypatch):
    memory = InMemorySpanExporter()
    real_langfuse = langfuse.Langfuse

    def langfuse_in_memory(mask):
        return real_langfuse(mask=mask, span_exporter=memory)

    monkeypatch.setattr(langfuse, "Langfuse", langfuse_in_memory)
    monkeypatch.setattr(tracing, "_handlers", [])
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setenv("LANGFUSE_HOST", "http://127.0.0.1:9")

    chat(graph, THREAD, f"exchange ORD-10003, size too small, call {PHONE}", f"+91-{PHONE}")
    approve(graph, THREAD)
    tracing.send_traces()

    names = []
    everything = ""
    for span in memory.get_finished_spans():
        names.append(span.name)
        everything += span.to_json()
    for step in ("classify", "lookup", "check_eligibility", "approval_gate", "execute"):
        assert step in names
    assert PHONE not in everything
    assert CHAT_ID not in everything


# ---------------- fixes for the Day 14 failures ----------------

def test_angry_customer_gets_an_apology(graph):
    state = chat(graph, "t", "I am so angry, nobody is answering me!!")
    assert state["status"] == "complaint"
    assert "sorry" in state["messages"][-1].content


def test_anger_keeps_the_open_request(graph):
    chat(graph, "t", "I want to return my kurta, the size is too small")
    chat(graph, "t", "You people are useless")
    assert chat(graph, "t", "ORD-10003")["status"] == "awaiting_approval"


def test_angry_return_is_still_a_return():
    result = classify_offline("WORST service ever!!! ORD-10003 came torn. Give me my money back NOW")
    assert result.intent == "REQUEST_RETURN"
    assert result.reason == "damaged"


@pytest.mark.parametrize("text, intent", [
    ("ORD-10003 ki shirt phati hui aayi hai, paise wapas chahiye", "REQUEST_RETURN"),
    ("bhai ordr 10022 wapis krna h, size chota h", "REQUEST_RETURN"),
    ("The kurta from ORD-10022 is bad, please take it back", "REQUEST_RETURN"),
    ("Please don't cancel ORD-10164", "CONFIRM_COD"),
])
def test_backup_rules_know_more_words(text, intent):
    assert classify_offline(text).intent == intent


def test_team_sees_the_reason(graph):
    state = chat(graph, "t", "return ORD-10003")
    assert "reason: not given" in state["pending_action"]["summary"]


def test_model_failure_reason_is_counted(monkeypatch):
    class BrokenModel:
        def with_structured_output(self, _schema):
            raise TimeoutError("too slow")

    monkeypatch.setattr(agent_llm, "model_failures", {})
    classify_message("hello", BrokenModel())
    assert agent_llm.model_failures == {"TimeoutError": 1}
