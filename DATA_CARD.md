# Data card (Day 4)

- **What:** the synthetic "world" of a small Indian D2C brand: its orders, return requests, return policy, COD confirmation attempts, delivery pincodes and sample customer chat messages. The Returns & RTO Agent reads this data to check return eligibility and confirm COD orders.
- **How made:** `scripts/generate_data.py` (Faker `en_IN`, seed 42, fixed reference date 2026-12-17) + an LLM for customer messages (details below).
- **Rows:** 200 orders · 28 return requests · 127 COD confirmations · 24 pincodes · 13 customer messages · 5 policy rules
- **Real data?** No. Every name, number and record is fake. 100% synthetic, no real customer PII.
- **Known gaps:** listed at the end.

## Dataset summary

| File | Rows | What one row is |
|---|---|---|
| `data/orders.csv` | 200 | one customer order (COD or prepaid) |
| `data/return_requests.csv` | 28 | one return or exchange request on a delivered order |
| `data/return_policy.json` | 5 | the return rules used to make this data. The agent reads its rules from `config/client.yaml` (Day 17) |
| `data/cod_confirmations.csv` | 127 | one confirmation record per COD order |
| `data/pincodes.csv` | 24 | one delivery pincode with city tier and pickup availability |
| `data/customer_messages.csv` | 13 | one sample customer message (English or Hinglish) for testing |

Field names and types follow `DATA_SCHEMA.md` exactly.

## Generation method

```powershell
python scripts/generate_data.py --rows 200          # offline, uses built-in message templates
python scripts/generate_data.py --rows 200 --llm    # also asks the LLM for 10 extra messages
```

1. **Faker (`en_IN`)** makes Indian customer names and street addresses.
2. **Rules in the script** decide everything else, using a seeded random generator so the same seed always gives the same data:
   - payment mode: about 60% COD, 40% prepaid
   - order dates spread over the last 30 days before 2026-12-17
   - order status from order age plus an **RTO chance by payment mode and city tier** (see "Realism checks")
   - return eligibility is computed from the real policy rules (window, non-returnable categories, exchange rules), not picked at random
3. **LLM for text:**
   - The 13 built-in message templates and the return-reason phrases ("Size too small", "Colour faded after the first wash") were drafted with an LLM, then checked by hand.
   - With `--llm`, the script also calls Groq (`LLM_MODEL` from `.env`, currently `openai/gpt-oss-120b`) with this prompt:
     > You write synthetic test data for an Indian D2C returns chatbot. Write N short WhatsApp-style customer messages, mixing English and Hinglish. Use these order ids, one per message: … language must be exactly "english" or "hinglish". intent must be one of: return, exchange, cod_confirm, cod_cancel. No real names or phone numbers. Reply with only a JSON list…
   - The committed data uses the **offline** run, so it is reproducible. LLM output changes every run.

## Fields and formats (key constraints)

| Field | Format / constraint |
|---|---|
| `order_id` | `ORD-10001` … `ORD-10200`, unique |
| `customer_phone` | mock only: `+91-99999xxxxx` (never `fake.phone_number()`, which can produce real numbers) |
| `pincode` | text, 6 digits; a few deliberately invalid |
| `city_tier` | 1 (metro), 2, 3 (small town) |
| `payment_mode` | `COD` or `Prepaid` |
| `price_inr`, `refund_amount_inr` | whole rupees (₹299 - ₹4,499), no decimals |
| `order_date`, `delivery_date` | `YYYY-MM-DD`; `delivery_date` empty unless delivered |
| `requested_at`, `message_sent_at`, `responded_at` | ISO time in IST, e.g. `2026-12-07T10:15:00+05:30` |
| `order_status` | `placed`, `confirmed`, `shipped`, `delivered`, `rto`, `cancelled` |
| `eligibility_status` | `eligible`, `not_eligible`, `needs_exception` |
| `ops_approval` | `Pending`, `Approved`, `Rejected` |
| `pickup_status` | `booked` / `picked_up` **only** when `ops_approval = Approved` |
| `photo_url` | fake domain `photos.example.com`; empty if no photo sent |

## Realism checks (from the seed-42 run)

| Measure | Target | Generated |
|---|---|---|
| COD RTO rate | 25-37% | **28.8%** (32 of 111 finished COD orders) |
| Prepaid RTO rate | about 5% | **5.0%** (3 of 60) |
| Tier 3 vs Tier 1 RTO | about 2x | **24.4% vs 12.1%** (2.0x) |
| COD share | about 60% | 127 of 200 (63.5%) |

The script prints these numbers at the end of every run, so a change to the rules is easy to check.

## Edge cases included

| Edge case | Where | Why it matters |
|---|---|---|
| Return requested after the window (9-14 days after delivery) | `return_requests`, `not_eligible` | agent must refuse politely, not approve |
| Non-returnable category (innerwear, cosmetics) | `return_requests`, `not_eligible` | policy check |
| Non-returnable **but damaged / wrong item** | 6 rows, `needs_exception`, `Pending` | must go to the founder, never auto-approved |
| Damage claim without a photo yet | `photo_url` empty | agent must ask for a photo |
| Missing delivery date | every order not yet delivered (`placed`, `shipped`, `rto`) | can't compute a window, so no return yet |
| Duplicate phone numbers | 16 repeat customers | one chat thread can have several orders |
| Bad pincode / incomplete address | 3 orders (`000000`, `12345`, `99999X`, address "Near bus stand") | these mostly end as RTO |
| Unconfirmed COD orders | `cod_confirmations.status = pending`, no `message_sent_at` | waiting for a human "yes" to send |
| Unreachable customer | `status = unreachable`, 3 attempts | job 2's third outcome |
| Message without an order number | `customer_messages`, empty `expected_order_id` | agent must ask for it |
| Hinglish messages | `customer_messages` | real customers write like this |

## Privacy declaration

- **100% synthetic.** No real customer, order or brand data was used or copied.
- Names and addresses come from Faker and match no real person.
- Phone numbers are mock `+91-99999xxxxx` numbers made from a counter.
- Photo links point to `photos.example.com`, a reserved example domain.
- Pincodes, cities and states are public postal information, not personal data.
- The LLM prompt asks for no real names or phone numbers. Only order IDs from this fake data are sent to it.

## Known gaps (what real data would have that this does not)

- No real seasonality (sale days, festival peaks, RTO spikes during monsoon).
- Only 24 pincodes and 5 categories; a real brand has thousands of pincodes and many SKUs.
- No real photos: `photo_url` is a placeholder, so image checks can't be tested yet.
- Courier events (out for delivery, failed attempt reasons) are not modelled.
- Customer messages are short and tidy; real chats have typos, voice notes and long back-and-forth threads.
- RTO chance depends only on payment mode, tier and address; real RTO also depends on customer history and order value.
