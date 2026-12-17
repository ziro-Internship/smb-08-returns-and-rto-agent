"""Day 4: make synthetic (fake) data for the Returns & RTO Agent. Never use real people's data.

Run:
    python scripts/generate_data.py --rows 200          # offline, built-in message templates
    python scripts/generate_data.py --rows 200 --llm    # also asks Groq for extra customer messages

Writes these files to data/ (tables match DATA_SCHEMA.md):
    orders.csv, return_requests.csv, return_policy.json,
    cod_confirmations.csv, pincodes.csv, customer_messages.csv

Same --seed  ->  exactly the same data every run (so tests and evals stay stable).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

from faker import Faker

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

# A fixed "today" so the data does not change when you run the script on another day.
REFERENCE_DATE = date(2026, 12, 17)

# --- Reference data -------------------------------------------------------------------
# (pincode, city, state, tier, reverse_pickup_available). Public postal codes, not personal data.
PINCODES: list[tuple[str, str, str, int, bool]] = [
    ("500032", "Hyderabad", "Telangana", 1, True),
    ("560034", "Bengaluru", "Karnataka", 1, True),
    ("400053", "Mumbai", "Maharashtra", 1, True),
    ("110017", "Delhi", "Delhi", 1, True),
    ("600040", "Chennai", "Tamil Nadu", 1, True),
    ("411014", "Pune", "Maharashtra", 1, True),
    ("700091", "Kolkata", "West Bengal", 1, True),
    ("380015", "Ahmedabad", "Gujarat", 1, True),
    ("302017", "Jaipur", "Rajasthan", 2, True),
    ("226010", "Lucknow", "Uttar Pradesh", 2, True),
    ("682024", "Kochi", "Kerala", 2, True),
    ("530017", "Visakhapatnam", "Andhra Pradesh", 2, True),
    ("452010", "Indore", "Madhya Pradesh", 2, True),
    ("641012", "Coimbatore", "Tamil Nadu", 2, True),
    ("800001", "Patna", "Bihar", 2, False),
    ("520010", "Vijayawada", "Andhra Pradesh", 2, True),
    ("845401", "Motihari", "Bihar", 3, False),
    ("274001", "Deoria", "Uttar Pradesh", 3, True),
    ("331001", "Churu", "Rajasthan", 3, False),
    ("413512", "Latur", "Maharashtra", 3, True),
    ("631502", "Kanchipuram", "Tamil Nadu", 3, True),
    ("495001", "Bilaspur", "Chhattisgarh", 3, False),
    ("854301", "Purnia", "Bihar", 3, False),
    ("508001", "Nalgonda", "Telangana", 3, True),
]
BAD_PINCODES = ["000000", "12345", "99999X"]  # wrong length, letters, all zeros

# Products per category: (name, min price, max price) in rupees.
PRODUCTS: dict[str, list[tuple[str, int, int]]] = {
    "apparel": [("Cotton Kurta", 799, 1999), ("Printed Saree", 1299, 3999), ("Denim Jeans", 999, 2499), ("Linen Shirt", 899, 1999)],
    "footwear": [("Running Shoes", 1499, 3999), ("Kolhapuri Chappal", 599, 1299), ("Sneakers", 1299, 2999)],
    "home": [("Cotton Bedsheet Set", 999, 2499), ("Ceramic Dinner Set", 1499, 4499), ("Table Lamp", 799, 1999)],
    "innerwear": [("Cotton Briefs Pack of 3", 399, 799), ("Sports Bra", 499, 999)],
    "cosmetics": [("Kajal + Lipstick Combo", 299, 699), ("Face Serum 30ml", 499, 1299), ("Sunscreen SPF 50", 349, 799)],
}
CATEGORY_WEIGHTS = {"apparel": 40, "footwear": 20, "home": 15, "innerwear": 10, "cosmetics": 15}
SIZES = ["S", "M", "L", "XL"]
SIZED_PRODUCTS = {"Cotton Kurta", "Denim Jeans", "Linen Shirt", "Sports Bra"}  # sarees, shoes etc. get no S/M/L

# Chance that an order ends as RTO, by payment mode and city tier.
# Bad addresses add a few points on top, so COD ends near 30% (target 25-37%) and prepaid near 5%.
# Tier 3 is about 2x Tier 1.
RTO_RATE = {
    ("COD", 1): 0.17, ("COD", 2): 0.25, ("COD", 3): 0.34,
    ("Prepaid", 1): 0.02, ("Prepaid", 2): 0.03, ("Prepaid", 3): 0.04,
}

RETURN_POLICY: list[dict] = [
    {"category": "apparel", "returnable": True, "exchangeable": True, "return_window_days": 7, "photo_required": True, "refund_mode": "original_payment"},
    {"category": "footwear", "returnable": True, "exchangeable": True, "return_window_days": 7, "photo_required": True, "refund_mode": "original_payment"},
    {"category": "home", "returnable": True, "exchangeable": False, "return_window_days": 10, "photo_required": True, "refund_mode": "original_payment"},
    {"category": "innerwear", "returnable": False, "exchangeable": False, "return_window_days": 0, "photo_required": True, "refund_mode": "store_credit"},
    {"category": "cosmetics", "returnable": False, "exchangeable": False, "return_window_days": 0, "photo_required": True, "refund_mode": "store_credit"},
]

# reason code -> how a customer would say it
RETURN_REASONS: dict[str, list[str]] = {
    "damaged": ["Item arrived torn at the seam", "Box was crushed and the product is broken", "Colour faded after the first wash"],
    "wrong_item": ["Received a different colour than ordered", "Got a completely different product"],
    "size_issue": ["Size too small", "Size too big, need one size smaller", "Fit is too tight around the shoulders"],
    "not_as_described": ["Fabric feels cheap, not like the photos", "Colour looks very different from the website"],
    "changed_mind": ["Don't need it anymore", "Found it cheaper elsewhere"],
}

# Message templates. {oid} is replaced by an order id. Written with LLM help, then checked by hand.
MESSAGE_TEMPLATES: list[tuple[str, str, str]] = [
    # (language, intent, text)
    ("english", "return", "Hi, the product from order {oid} arrived damaged. I want a refund."),
    ("english", "return", "I'd like to return order {oid}, it is not what was shown on the website."),
    ("english", "exchange", "Can I exchange order {oid} for a bigger size?"),
    ("hinglish", "return", "Mera order {oid} return karna hai, size chhota hai"),
    ("hinglish", "return", "Bhai {oid} ka product toota hua aaya hai, paisa wapas chahiye"),
    ("hinglish", "exchange", "{oid} exchange kar do please, colour alag aaya hai"),
    ("hinglish", "return", "Mujhe return karna hai par order number yaad nahi"),
    ("english", "return", "I want to return something I bought last week"),
    ("hinglish", "cod_confirm", "Haan confirm hai, kal ghar pe rahunga"),
    ("english", "cod_confirm", "Yes, please deliver order {oid}"),
    ("hinglish", "cod_cancel", "Nahi chahiye ab, cancel kar do {oid}"),
    ("english", "cod_cancel", "Please cancel {oid}, I ordered by mistake"),
    ("hinglish", "other", "Mera parcel kab aayega?"),
]


# --- Helpers --------------------------------------------------------------------------
def mock_phone(n: int) -> str:
    """Return a mock Indian mobile number in a reserved-looking range, never a real one."""
    return f"+91-99999{n:05d}"


def ist_timestamp(day: date, rng: random.Random) -> str:
    """Return an ISO timestamp in India time (IST, +05:30) at a random business hour on `day`."""
    moment = datetime.combine(day, time(rng.randint(9, 20), rng.choice([0, 15, 30, 45])))
    return moment.isoformat() + "+05:30"


def pick_status(payment_mode: str, tier: int, bad_address: bool, age_days: int, rng: random.Random) -> str:
    """Decide how an order ended up, using its age and the RTO risk for its mode and tier."""
    if age_days <= 1:
        return "placed" if payment_mode == "COD" else "confirmed"
    if payment_mode == "COD" and rng.random() < 0.05:
        return "cancelled"  # customer cancelled when asked to confirm
    rto_chance = 0.9 if bad_address else RTO_RATE[(payment_mode, tier)]
    if age_days >= 5 and rng.random() < rto_chance:
        return "rto"
    if age_days <= 4:
        return "shipped"
    return "delivered"


# --- Table builders -------------------------------------------------------------------
def make_customers(fake: Faker, count: int) -> list[dict]:
    """Make fake customers with unique mock phone numbers."""
    return [{"name": fake.name(), "phone": mock_phone(i)} for i in range(1, count + 1)]


def make_orders(n: int, fake: Faker, rng: random.Random) -> list[dict]:
    """Make n orders. About 10% are repeat customers (same phone appears twice)."""
    customers = make_customers(fake, n)
    orders = []
    for i in range(n):
        # repeat customer -> reuse an earlier customer's name and phone (edge case: duplicate phones)
        customer = rng.choice(customers[:i]) if i > 10 and rng.random() < 0.1 else customers[i]
        bad_address = rng.random() < 0.05
        pin, city, _state, tier, _pickup = rng.choice(PINCODES)
        pincode = rng.choice(BAD_PINCODES) if bad_address else pin
        payment_mode = "COD" if rng.random() < 0.6 else "Prepaid"
        category = rng.choices(list(CATEGORY_WEIGHTS), weights=list(CATEGORY_WEIGHTS.values()))[0]
        product, low, high = rng.choice(PRODUCTS[category])
        size = f", {rng.choice(SIZES)}" if product in SIZED_PRODUCTS else ""
        order_date = REFERENCE_DATE - timedelta(days=rng.randint(0, 30))
        status = pick_status(payment_mode, tier, bad_address, (REFERENCE_DATE - order_date).days, rng)
        delivery_date = ""
        if status == "delivered":
            delivery_date = min(order_date + timedelta(days=rng.randint(2, 6)), REFERENCE_DATE).isoformat()
        address = "Near bus stand" if bad_address else fake.street_address().replace("\n", ", ")
        orders.append({
            "order_id": f"ORD-{10001 + i}",
            "customer_name": customer["name"],
            "customer_phone": customer["phone"],
            "pincode": pincode,
            "city": city,
            "city_tier": tier,
            "address": address,
            "payment_mode": payment_mode,
            "category": category,
            "product_name": f"{product}{size}",
            "price_inr": rng.randrange(low, high + 1, 50),
            "order_date": order_date.isoformat(),
            "delivery_date": delivery_date,
            "order_status": status,
        })
    return orders


def check_eligibility(order: dict, request_type: str, reason: str, requested_on: date) -> tuple[str, str]:
    """Apply the return policy. Returns (eligibility_status, eligibility_reason)."""
    rule = next(p for p in RETURN_POLICY if p["category"] == order["category"])
    days_since = (requested_on - date.fromisoformat(order["delivery_date"])).days
    if not rule["returnable"]:
        if reason in ("damaged", "wrong_item"):
            return "needs_exception", f"{order['category']} is non-returnable, but item reported {reason}"
        return "not_eligible", f"{order['category']} is non-returnable"
    if days_since > rule["return_window_days"]:
        return "not_eligible", f"delivered {days_since} days ago, window is {rule['return_window_days']} days"
    if request_type == "exchange" and not rule["exchangeable"]:
        return "not_eligible", f"{order['category']} cannot be exchanged"
    return "eligible", f"within {rule['return_window_days']}-day window"


def make_return_requests(orders: list[dict], rng: random.Random) -> list[dict]:
    """Make return requests for about 20% of delivered orders, covering every eligibility branch."""
    requests = []
    delivered = [o for o in orders if o["order_status"] == "delivered"]
    for order in delivered:
        if rng.random() > 0.20:
            continue
        reason = rng.choice(list(RETURN_REASONS))
        if order["category"] in ("innerwear", "cosmetics") and rng.random() < 0.5:
            reason = rng.choice(["damaged", "wrong_item"])  # edge case: non-returnable but damaged -> exception
        request_type = "exchange" if reason == "size_issue" and rng.random() < 0.6 else "return"
        delivered_on = date.fromisoformat(order["delivery_date"])
        # mostly inside the window, sometimes well after it (edge case)
        requested_on = min(delivered_on + timedelta(days=rng.choice([1, 2, 3, 5, 9, 14])), REFERENCE_DATE)
        eligibility, why = check_eligibility(order, request_type, reason, requested_on)
        request_id = f"RET-{len(requests) + 1:04d}"
        has_photo = reason in ("damaged", "wrong_item") and rng.random() < 0.7
        approval = {"eligible": rng.choice(["Approved", "Approved", "Pending"]),
                    "not_eligible": "Rejected", "needs_exception": "Pending"}[eligibility]
        pickup = rng.choice(["booked", "picked_up"]) if approval == "Approved" else "not_booked"
        requests.append({
            "request_id": request_id,
            "order_id": order["order_id"],
            "request_type": request_type,
            "reason": reason,
            "customer_message": rng.choice(RETURN_REASONS[reason]),
            "photo_url": f"https://photos.example.com/{request_id}.jpg" if has_photo else "",
            "requested_at": ist_timestamp(requested_on, rng),
            "eligibility_status": eligibility,
            "eligibility_reason": why,
            "ops_approval": approval,
            "approved_by": rng.choice(["ops_executive", "founder"]) if approval != "Pending" else "",
            "refund_amount_inr": order["price_inr"] if request_type == "return" else 0,
            "pickup_status": pickup,
        })
    return requests


def make_cod_confirmations(orders: list[dict], rng: random.Random) -> list[dict]:
    """Make one confirmation record per COD order. New ones stay pending (edge case: unconfirmed COD)."""
    rows = []
    for order in (o for o in orders if o["payment_mode"] == "COD"):
        status = order["order_status"]
        if status == "placed":
            outcome = ("pending", "", 0)  # not messaged yet: waits for a human "yes" to send
        elif status == "cancelled":
            outcome = ("cancelled", "Cancelled", 1)
        elif status == "rto" and rng.random() < 0.6:
            outcome = ("unreachable", "", 3)  # tried 3 times, no reply
        else:
            outcome = ("confirmed", "Confirmed", rng.choice([1, 1, 2]))
        conf_status, response, attempts = outcome
        sent_on = date.fromisoformat(order["order_date"])
        rows.append({
            "confirmation_id": f"COD-{len(rows) + 1:04d}",
            "order_id": order["order_id"],
            "customer_phone": order["customer_phone"],
            "message_sent_at": ist_timestamp(sent_on, rng) if attempts else "",
            "attempts": attempts,
            "customer_response": response,
            "responded_at": ist_timestamp(sent_on, rng) if response else "",
            "status": conf_status,
        })
    return rows


def make_pincodes() -> list[dict]:
    """Turn the PINCODES list into table rows, with an RTO risk label per tier."""
    risk = {1: "low", 2: "medium", 3: "high"}
    return [
        {"pincode": p, "city": c, "state": s, "city_tier": t,
         "reverse_pickup_available": pickup, "cod_rto_risk": risk[t]}
        for p, c, s, t, pickup in PINCODES
    ]


def make_customer_messages(orders: list[dict], rng: random.Random) -> list[dict]:
    """Fill each message template with a real order id from our fake orders (or none)."""
    rows = []
    for language, intent, text in MESSAGE_TEMPLATES:
        pool = [o for o in orders if o["payment_mode"] == "COD"] if intent.startswith("cod") else orders
        order_id = rng.choice(pool)["order_id"] if "{oid}" in text else ""
        rows.append({
            "message_id": f"MSG-{len(rows) + 1:03d}",
            "language": language,
            "intent": intent,
            "text": text.format(oid=order_id),
            "expected_order_id": order_id,
        })
    return rows


def llm_extra_messages(orders: list[dict], count: int, rng: random.Random) -> list[dict]:
    """Optional: ask the LLM (Groq) for more realistic customer messages. Skipped if no key."""
    if not os.getenv("GROQ_API_KEY"):
        print("No GROQ_API_KEY found, skipping LLM messages.")
        return []
    from langchain_groq import ChatGroq  # imported here so the offline run does not need it

    sample_ids = [o["order_id"] for o in rng.sample(orders, k=min(count, len(orders)))]
    prompt = (
        "You write synthetic test data for an Indian D2C returns chatbot. "
        f"Write {len(sample_ids)} short WhatsApp-style customer messages, mixing English and Hinglish. "
        f"Use these order ids, one per message: {', '.join(sample_ids)}. "
        "language must be exactly \"english\" or \"hinglish\". "
        "intent must be one of: return, exchange, cod_confirm, cod_cancel. No real names or phone numbers. "
        'Reply with only a JSON list of objects with keys "language", "intent", "text", "expected_order_id".'
    )
    # LLM_MODEL in .env looks like "groq:openai/gpt-oss-120b"; keep only the part after "groq:".
    model_name = os.getenv("LLM_MODEL", "groq:openai/gpt-oss-120b").split(":", 1)[-1]
    model = ChatGroq(model=model_name, temperature=0.7)
    reply = model.invoke(prompt).content
    start, end = reply.find("["), reply.rfind("]") + 1
    try:
        items = json.loads(reply[start:end])
    except json.JSONDecodeError:
        print("LLM reply was not valid JSON, skipping LLM messages.")
        return []
    return [{"message_id": "", "language": "english" if m.get("language") in ("english", "en") else "hinglish", "intent": m.get("intent", ""),
             "text": m.get("text", ""), "expected_order_id": m.get("expected_order_id", "")} for m in items]


# --- Writing files --------------------------------------------------------------------
def write_csv(name: str, rows: list[dict]) -> None:
    """Write rows to data/<name> as CSV with a header line."""
    path = DATA_DIR / name
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):4d} rows to data/{name}")


def print_summary(orders: list[dict]) -> None:
    """Print RTO rates so we can check the data looks realistic."""
    for label, subset in [
        ("COD", [o for o in orders if o["payment_mode"] == "COD"]),
        ("Prepaid", [o for o in orders if o["payment_mode"] == "Prepaid"]),
        ("Tier 1", [o for o in orders if o["city_tier"] == 1]),
        ("Tier 3", [o for o in orders if o["city_tier"] == 3]),
    ]:
        finished = [o for o in subset if o["order_status"] in ("delivered", "rto")]
        rto = sum(o["order_status"] == "rto" for o in finished)
        rate = rto / len(finished) if finished else 0
        print(f"  RTO rate {label:8s}: {rate:5.1%}  ({rto}/{len(finished)} finished orders)")


def main() -> None:
    """Read options, build every table, and write them to data/."""
    ap = argparse.ArgumentParser(description="Generate synthetic data for the Returns & RTO Agent.")
    ap.add_argument("--rows", type=int, default=200, help="number of orders")
    ap.add_argument("--seed", type=int, default=42, help="same seed = same data")
    ap.add_argument("--llm", action="store_true", help="also ask Groq for extra customer messages")
    args = ap.parse_args()

    fake = Faker("en_IN")
    Faker.seed(args.seed)
    rng = random.Random(args.seed)
    DATA_DIR.mkdir(exist_ok=True)

    orders = make_orders(args.rows, fake, rng)
    messages = make_customer_messages(orders, rng)
    if args.llm:
        from dotenv import load_dotenv
        load_dotenv()
        messages += llm_extra_messages(orders, 10, rng)
        for i, m in enumerate(messages, start=1):
            m["message_id"] = f"MSG-{i:03d}"

    write_csv("orders.csv", orders)
    write_csv("return_requests.csv", make_return_requests(orders, rng))
    write_csv("cod_confirmations.csv", make_cod_confirmations(orders, rng))
    write_csv("pincodes.csv", make_pincodes())
    write_csv("customer_messages.csv", messages)
    (DATA_DIR / "return_policy.json").write_text(json.dumps(RETURN_POLICY, indent=2), encoding="utf-8")
    print(f"Wrote {len(RETURN_POLICY):4d} rows to data/return_policy.json")
    print_summary(orders)


if __name__ == "__main__":
    main()
