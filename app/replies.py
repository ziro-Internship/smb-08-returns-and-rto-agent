"""Customer-facing reply text (Day 9).

Fixed templates instead of LLM-written text: a template can only say facts that are in the
state (eligibility reason, refund amount, AWB number), so the agent can never invent them.
Each status has an English and a simple Hinglish version.
"""
from __future__ import annotations

from app.config import load_config
from app.state import AgentState

TEMPLATES: dict[str, tuple[str, str]] = {
    # status: (english, hinglish)
    "need_order_id": (
        "Sure, I can help with that. Please share your order number (it looks like ORD-10231).",
        "Zaroor, main help karta hoon. Apna order number bhej dijiye (jaise ORD-10231).",
    ),
    "not_found": (
        "I couldn't find order {order_id}. Could you check the number and send it again?",
        "Order {order_id} nahi mila. Please number check karke dobara bhej dijiye.",
    ),
    "not_your_order": (
        "Order {order_id} isn't linked to this phone number, so I can't share its details. "
        "Please message from the number used for the order.",
        "Order {order_id} is phone number se linked nahi hai, isliye details share nahi kar sakte. "
        "Please order wale number se message kijiye.",
    ),
    "not_eligible": (
        "Sorry, order {order_id} can't be {request_word}: {eligibility_reason}.",
        "Sorry, order {order_id} {request_word_hi} nahi ho sakta: {eligibility_reason}.",
    ),
    "need_photo": (
        "To process your request for {order_id}, please send a clear photo of the item with its tag visible. {photo_finding}",
        "{order_id} ke liye item ki ek clear photo bhejiye jisme tag dikhe. {photo_finding}",
    ),
    "awaiting_approval": (
        "Thanks! Your request for {order_id} is with our team for approval. We'll update you here soon.",
        "Shukriya! {order_id} ki request hamari team ke paas approval ke liye hai. Jaldi update karenge.",
    ),
    "approved_done": (
        "{done_en}",
        "{done_hi}",
    ),
    "action_failed": (
        "Our team approved your request for {order_id}, but: {error}",
        "Team ne {order_id} approve kar diya, lekin: {error}",
    ),
    "rejected_by_team": (
        "Sorry, our team couldn't approve the request for {order_id}. {rejection_note}For questions, write to {support_contact}.",
        "Sorry, team {order_id} ki request approve nahi kar payi. {rejection_note}Koi sawaal ho toh {support_contact} par likhiye.",
    ),
    "order_status": (
        "Order {order_id} ({product}) is currently: {order_status}.",
        "Order {order_id} ({product}) abhi: {order_status} hai.",
    ),
    "cod_not_applicable": (
        "Order {order_id} doesn't need a COD confirmation (it is {payment_mode}, {order_status}).",
        "Order {order_id} ke liye COD confirmation ki zaroorat nahi hai ({payment_mode}, {order_status}).",
    ),
    "policy_answer": (
        "Here is our policy: {policy_text}",
        "Hamari policy yeh hai: {policy_text}",
    ),
    "policy_not_found": (
        "I couldn't find that in our return policy, so I don't want to guess. "
        "Our policy covers: {categories}. For anything else, write to {support_contact}.",
        "Yeh hamari return policy mein nahi mila, isliye main guess nahi karunga. "
        "Policy mein yeh hain: {categories}. Baaki sawaal ke liye {support_contact} par likhiye.",
    ),
    "invalid_message": (
        "Sorry, I couldn't read that message. Please send a short text about your order.",
        "Sorry, yeh message samajh nahi aaya. Apne order ke baare mein chhota sa message bhejiye.",
    ),
    "bad_order_id": (
        "That order number doesn't look right. It should be ORD- and 5 digits, like ORD-10231. Please check and send it again.",
        "Order number sahi nahi lag raha. Yeh ORD- aur 5 digits hota hai, jaise ORD-10231. Please check karke dobara bhejiye.",
    ),
    "many_orders": (
        "I can help with one order at a time. Please send one order number and what you need for it.",
        "Main ek baar mein ek order mein help kar sakta hoon. Ek order number aur uski problem bhej dijiye.",
    ),
    "complaint": (
        "I'm sorry for the trouble. I want to help you. Please send your order number and tell me what went wrong.",
        "Pareshani ke liye sorry. Main help karna chahta hoon. Apna order number aur problem bhej dijiye.",
    ),
    "help": (
        "I can help with returns, exchanges and Cash on Delivery orders. Please share your order number and what you need.",
        "Main return, exchange aur COD orders mein help kar sakta hoon. Order number aur apni problem bhej dijiye.",
    ),
}


def _done_text(state: AgentState) -> tuple[str, str]:
    """Wording for a finished action, using only what the tool actually returned."""
    result = state.get("action_result") or {}
    oid = state.get("order_id")
    if "awb_number" in result:
        en = (f"Your pickup for {oid} is booked for {result['pickup_date']}. "
              f"Tracking number: {result['awb_number']}. Please keep the item packed with its tag.")
        hi = (f"{oid} ka pickup {result['pickup_date']} ko book ho gaya hai. "
              f"Tracking number: {result['awb_number']}. Item ko tag ke saath pack karke rakhiye.")
        return en, hi
    if result.get("new_status") == "confirmed":
        return (f"Thank you! Order {oid} is confirmed and will be shipped soon.",
                f"Shukriya! Order {oid} confirm ho gaya hai, jaldi ship hoga.")
    if result.get("new_status") == "cancelled":
        return (f"Order {oid} has been cancelled as you asked.",
                f"Aapke kehne par order {oid} cancel ho gaya hai.")
    if result.get("status") == "sent":
        return (f"A confirmation message was sent for order {oid}.",
                f"Order {oid} ke liye confirmation message bhej diya gaya hai.")
    return (f"Done for order {oid}.", f"Order {oid} ka kaam ho gaya.")


def render_reply(state: AgentState) -> str:
    """Pick the template for the current status and fill it with facts from the state."""
    status = state.get("status") or "help"
    english, hinglish = TEMPLATES.get(status, TEMPLATES["help"])
    template = hinglish if state.get("language") == "hinglish" else english
    order = state.get("order") or {}
    exchange = state.get("request_type") == "exchange"
    done_en, done_hi = _done_text(state)
    rejection_note = ""
    if state.get("rejection_note"):
        rejection_note = f"Reason: {state['rejection_note']}. "
    config = load_config()
    facts = {
        "support_contact": config["support_contact"],
        "categories": ", ".join(config["categories"]),
        "rejection_note": rejection_note,
        "order_id": state.get("order_id") or "",
        "eligibility_reason": state.get("eligibility_reason") or "",
        "request_word": "exchanged" if exchange else "returned",
        "request_word_hi": "exchange" if exchange else "return",
        "photo_finding": state.get("photo_finding") or "",
        "product": order.get("product_name", ""),
        "order_status": order.get("order_status", ""),
        "payment_mode": order.get("payment_mode", ""),
        "error": (state.get("action_result") or {}).get("error", ""),
        "policy_text": state.get("policy_text") or "",
        "done_en": done_en,
        "done_hi": done_hi,
    }
    return template.format(**facts).strip()
