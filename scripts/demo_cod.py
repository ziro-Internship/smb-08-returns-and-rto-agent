"""Show the Cash on Delivery flow in the terminal (Day 18), for the demo video.

You play both people: the customer and the team. Nothing real is sent, and nothing is saved.
Run: python scripts/demo_cod.py              (uses ORD-10164)
     python scripts/demo_cod.py ORD-10098    (another order)
"""
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from app.graph import approve, build_graph, chat, reject, start_cod_outreach  # noqa: E402
from app.tools import mock_services as mock  # noqa: E402
from app.tools.data import find_order  # noqa: E402


def ask_team(graph, thread_id: str, state: dict) -> dict:
    """Show the waiting action and let a human decide."""
    print(f"\n[TEAM]     Approval needed: {state['pending_action']['summary']}")
    answer = input("[TEAM]     Approve? (y/n) ").strip().lower()
    if answer == "y":
        return approve(graph, thread_id)
    return reject(graph, thread_id)


def main() -> None:
    order_id = "ORD-10164"
    if len(sys.argv) > 1:
        order_id = sys.argv[1]
    order = find_order(order_id)
    if order is None:
        print(f"No order found for {order_id}.")
        return
    graph = build_graph()

    print(f"\n[SHOP]     Order {order_id}: {order['product_name']}, Rs {order['price_inr']}, "
          f"{order['payment_mode']}, status: {mock.current_status(order)}")

    # Step 1: the agent prepares the message, but a human must approve it first.
    state = start_cod_outreach(graph, order_id)
    if state.get("pending_action") is None:
        print(f"[AGENT]    {state['messages'][-1].content}")
        return
    ask_team(graph, f"cod-{order_id}", state)
    if len(mock.SENT_MESSAGES) == 0:
        print("[AGENT]    No message was sent.")
        return
    message = mock.SENT_MESSAGES[-1]
    print(f"\n[AGENT]    {message['text']}")
    print(f"[AGENT]    Buttons: {message['buttons']}")

    # Step 2: the customer answers, and a human approves the change.
    print(f"\nType the customer's answer, for example: Yes, confirm {order_id}")
    print(f"                                     or: Please cancel {order_id}")
    text = input("[CUSTOMER] ")
    state = chat(graph, "customer", text, customer_phone=order["customer_phone"])
    print(f"[AGENT]    {state['messages'][-1].content}")
    if state.get("pending_action"):
        state = ask_team(graph, "customer", state)
        print(f"\n[AGENT]    {state['messages'][-1].content}")
    print(f"[SHOP]     Order {order_id} is now: {mock.current_status(order)}\n")


if __name__ == "__main__":
    main()
