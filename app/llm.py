"""Picks the language model (Day 8).

With LLM_MODEL set in .env (e.g. "groq:openai/gpt-oss-120b") the real model is used.
Without it, OfflineLLM is returned: a marker that tells classify_message() to use its
keyword rules instead, so the graph, tests and evals work with no API key.
"""
import os

from langchain_core.messages import AIMessage, BaseMessage


class OfflineLLM:
    """Stand-in used when no model is configured. Good enough to test the wiring, not to ship."""

    def bind_tools(self, _tools):
        return self

    def invoke(self, _messages: list[BaseMessage]) -> AIMessage:
        return AIMessage(content="(offline mode: no LLM configured)")


def get_llm():
    """Return the chat model named in LLM_MODEL (e.g. "groq:openai/gpt-oss-120b"), or OfflineLLM.

    temperature=0 so the model gives the same answer to the same message as often as possible:
    we want consistent classification and tool calls, not creativity.
    """
    model = os.getenv("LLM_MODEL", "").strip()
    if not model:
        return OfflineLLM()
    from langchain.chat_models import init_chat_model

    return init_chat_model(model, temperature=0)
