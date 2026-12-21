"""Tests for prompts, structured output and tool binding (Day 8). Run: pytest -q

These run offline (no API key). The live Groq check is scripts/check_llm.py.
"""
import csv

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from app.llm import OfflineLLM
from app.prompts.agent_llm import AGENT_TOOLS, build_agent_chain, classify_message, classify_offline
from app.prompts.schemas import IntentClassification
from app.prompts.system import CLASSIFY_PROMPT, SYSTEM_PROMPT
from app.tools import TOOLS
from app.tools.data import DATA_DIR


# ---------- system prompt ----------

def test_system_prompt_forbids_date_maths_and_self_approval():
    text = SYSTEM_PROMPT.lower()
    assert "never calculate dates" in text
    assert "never approve a refund" in text
    assert "check_return_eligibility" in SYSTEM_PROMPT


def test_every_tool_in_the_prompt_really_exists():
    real = {t.name for t in TOOLS}
    for name in ("lookup_order", "check_return_eligibility", "analyze_return_photo",
                 "confirm_cod_order", "book_reverse_pickup", "update_order_status"):
        assert name in SYSTEM_PROMPT
        assert name in real


def test_prompts_have_no_curly_braces():
    # ChatPromptTemplate treats {x} as a variable, so a stray brace would break the chain.
    assert "{" not in SYSTEM_PROMPT and "}" not in SYSTEM_PROMPT
    assert "{" not in CLASSIFY_PROMPT


# ---------- structured output schema ----------

def test_schema_accepts_valid_output_and_cleans_order_id():
    result = IntentClassification(intent="REQUEST_EXCHANGE", order_id="ord 10235", reason="size_issue")
    assert result.order_id == "ORD-10235"
    assert result.flow_type == "EXCHANGE"
    assert result.request_type == "exchange"


def test_schema_rejects_unknown_intent():
    with pytest.raises(ValidationError):
        IntentClassification(intent="GIVE_FREE_REFUND")


def test_schema_empty_order_id_becomes_none():
    assert IntentClassification(intent="OTHER", order_id="no idea").order_id is None


def test_cod_intents_map_to_cod_flow():
    assert IntentClassification(intent="CONFIRM_COD").flow_type == "COD"
    assert IntentClassification(intent="CANCEL_COD").request_type is None


# ---------- offline classifier ----------

@pytest.mark.parametrize("text, intent, reason, order_id, language", [
    ("Bhai shoes chhote aa gaye, ORD-10235 exchange kar do size 9 mein", "REQUEST_EXCHANGE", "size_issue", "ORD-10235", "hinglish"),
    ("Hi, the kurta from order ORD-10231 arrived torn. I want a refund.", "REQUEST_RETURN", "damaged", "ORD-10231", "english"),
    ("Haan confirm hai, kal ghar pe rahunga", "CONFIRM_COD", None, None, "hinglish"),
    ("Please cancel #10240, I ordered by mistake", "CANCEL_COD", None, "ORD-10240", "english"),
    ("Mera parcel kab aayega?", "ORDER_STATUS", None, None, "hinglish"),
    ("My number is 9999900001, return my order", "REQUEST_RETURN", None, None, "english"),
])
def test_offline_classifier_examples(text, intent, reason, order_id, language):
    result = classify_offline(text)
    assert (result.intent, result.reason, result.order_id, result.language) == (intent, reason, order_id, language)


def test_offline_classifier_on_sample_customer_messages():
    """Every message in data/customer_messages.csv gets the right intent and order id."""
    expected = {"return": {"REQUEST_RETURN"}, "exchange": {"REQUEST_EXCHANGE"},
                "cod_confirm": {"CONFIRM_COD"}, "cod_cancel": {"CANCEL_COD"},
                "other": {"OTHER", "ORDER_STATUS"}}
    with (DATA_DIR / "customer_messages.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        result = classify_offline(row["text"])
        assert result.intent in expected[row["intent"]], row["text"]
        assert (result.order_id or "") == row["expected_order_id"], row["text"]


# ---------- tool binding and structured output plumbing ----------

class RecordingChatModel(FakeMessagesListChatModel):
    """A fake chat model that remembers which tools were bound and what prompt it received."""

    bound_tool_names: list = []
    seen_messages: list = []

    def bind_tools(self, tools, **kwargs):
        self.bound_tool_names = [t.name for t in tools]
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen_messages = messages
        return super()._generate(messages, *args, **kwargs)


def test_agent_chain_binds_the_six_tools_and_sends_the_system_prompt():
    fake = RecordingChatModel(responses=[AIMessage(content="", tool_calls=[
        {"name": "lookup_order", "args": {"order_id": "ORD-10231"}, "id": "call_1"}])])
    chain = build_agent_chain(fake)
    reply = chain.invoke({"messages": [("human", "Where is ORD-10231?")]})

    assert sorted(fake.bound_tool_names) == sorted(t.name for t in AGENT_TOOLS)
    assert "lookup_record" not in fake.bound_tool_names  # Ziro's example tools are not given to the agent
    assert fake.seen_messages[0].content == SYSTEM_PROMPT
    assert reply.tool_calls[0]["name"] == "lookup_order"


def test_classify_message_uses_offline_rules_without_a_model():
    result = classify_message("ORD-10231 return karna hai, toota hua hai", OfflineLLM())
    assert result.intent == "REQUEST_RETURN"
    assert result.reason == "damaged"


def test_classify_message_falls_back_when_the_model_fails():
    class BrokenModel:
        def with_structured_output(self, _schema):
            raise RuntimeError("rate limited")

    result = classify_message("Please cancel ORD-10240", BrokenModel())
    assert result.intent == "CANCEL_COD"
    assert result.order_id == "ORD-10240"
