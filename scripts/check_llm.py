"""Day 8 live check: does the real LLM classify messages and call the right tools?

Run (needs LLM_MODEL and GROQ_API_KEY in .env):
    python scripts/check_llm.py

Nothing is sent or booked: we only print which tool the model ASKS for. Running the tool
(and the human approval before risky ones) is the graph's job from Day 9.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so "import app" works
sys.stdout.reconfigure(encoding="utf-8")  # Windows terminals choke on some characters LLMs write

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from app.llm import OfflineLLM, get_llm  # noqa: E402
from app.prompts.agent_llm import build_agent_chain, classify_message  # noqa: E402

MESSAGES = [
    "Bhai shoes chhote aa gaye, ORD-10235 exchange kar do size 9 mein",
    "Hi, the kurta from order ORD-10001 arrived torn. I want a refund.",
    "Mujhe return karna hai par order number yaad nahi",
    "Haan confirm hai ORD-10098, kal ghar pe rahunga",
]


def main() -> None:
    """Classify each message, then show which tool calls the agent chain asks for."""
    llm = get_llm()
    if isinstance(llm, OfflineLLM):
        print("LLM_MODEL is not set in .env, so this would only test the offline rules. Stopping.")
        return
    chain = build_agent_chain(llm)
    for text in MESSAGES:
        print(f"\nCustomer: {text}")
        intent = classify_message(text, llm)
        print(f"  Structured: intent={intent.intent} order_id={intent.order_id} "
              f"reason={intent.reason} language={intent.language}")
        reply = chain.invoke({"messages": [("human", text)]})
        if reply.tool_calls:
            for call in reply.tool_calls:
                print(f"  Tool call:  {call['name']}({call['args']})")
        else:
            print(f"  Reply:      {reply.content}")


if __name__ == "__main__":
    main()
