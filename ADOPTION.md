# Adoption kit (Day 17)

How a new shop can start using the Returns & RTO Agent.
A new shop changes **settings and data, not code**.

## What works today, and what is still a demo

| Part | Today | Before real customers use it |
|---|---|---|
| Return rules, policy answers, human approval | Works | Check the rules with the shop owner |
| Telegram chat | Works | Add a real login, such as an OTP. `/login` does not check the number |
| Orders | Read from `data/orders.csv` | Connect the shop's order system in `app/tools/data.py` |
| Pickups and order tags | Simulated in `app/tools/mock_services.py` | Connect Shiprocket and Shopify |
| Photo check | Simulated, it does not look at the photo | A person must look at every photo |
| Cash on Delivery message | Simulated, nothing is sent | Connect WhatsApp or Telegram. Orders are not cancelled automatically |

So a shop can try the agent with demo data now. It should not be used with real customers until the last column is done.

## What you need
- The shop's return policy, and one person who can approve requests
- A Telegram bot token from @BotFather
- A Groq API key
- A Postgres database (for example Neon) and a place to run Docker (for example Render)

## Step 1: Fill in the shop's settings
Copy `config/client.yaml` to a new file, for example `config/my_shop.yaml`, and change the values:

| Setting | What it does | Example |
|---|---|---|
| `client_name` | Name in the welcome message, home page and COD message | `Demo Fashion Store` |
| `support_contact` | Where customers can ask for more help | `support@demo-fashion.example` |
| `return_window_days` | Days after delivery to ask for a return | `7` |
| `non_returnable` | Categories with no returns. If damaged or wrong, the founder decides | `[innerwear, cosmetics]` |
| `photo_required` | Ask for a photo when an item is damaged, wrong or not as described | `true` |
| `categories` | Every product category: can it be exchanged, its own return days, customers' words for it | see the file |
| `cod_confirm_within_hours` | Time given in the COD message. It is only text: nothing is cancelled automatically | `24` |
| `cod_max_attempts` | Most COD messages for one order | `3` |

Keep the names on the left the same. If a setting is missing or wrong, the agent does not start and says which one.

**Human approval is not a setting.** No shop can switch it off in this file.

## Step 2: Add the shop's orders
Replace the rows in `data/orders.csv` and `data/pincodes.csv`. Keep the same columns (see `DATA_SCHEMA.md`).
Every `category` in the orders must also be in the settings file.
Use made-up data for a trial. Never put real customers' data in git.

## Step 3: Add the secrets
Copy `.env.example` to `.env`, or use the host's dashboard. Never commit `.env`.

| Name | What it is |
|---|---|
| `CLIENT_CONFIG` | The settings file, for example `config/my_shop.yaml` |
| `LLM_MODEL`, `GROQ_API_KEY` | The AI model |
| `TELEGRAM_BOT_TOKEN` | The shop's bot |
| `TELEGRAM_OPS_CHAT_ID`, `TELEGRAM_FOUNDER_CHAT_ID` | Who gets the Approve buttons. Send `/id` to the bot to see your number |
| `TELEGRAM_WEBHOOK_SECRET`, `API_KEY` | Two different long random texts |
| `DATABASE_URL` | The Postgres address |
| `AGENT_TODAY` | Leave empty, so the real date is used. Only our demo data needs `2026-12-17` |

Shopify and WhatsApp keys are not needed yet, because those parts are simulated.

## Step 4: Start it
```bash
docker compose up --build
```
On a host like Render, choose Docker and set the health check to `/health`.
With a public https address, the agent connects the Telegram webhook by itself when it starts.

## Step 5: Check it before anyone uses it
1. Send `/start`. The welcome message must show the shop's name.
2. Ask "Can I return shoes?". The answer must match the shop's policy.
3. Try an order inside the return days. It must wait for approval.
4. Press Reject once and Approve once.
5. Try an order that is too late. It must be refused.
6. Run `pytest -q`. The tests use our demo shop and demo orders, so run them before you replace the data.

## Step 6: Show the team
- **Operations executive:** gets normal requests and presses Approve or Reject.
- **Founder:** gets exceptions, such as a damaged item from a non-returnable category.
- Look at the photo before you approve. The agent cannot judge the damage.
- If the agent gives a wrong answer, write down the order number and the message, and check the settings file first.

## Swap test
Two demo shops run on the same code. Only the settings file is different.

| Question | Shop A: `config/client.yaml` | Shop B: `config/client_b.yaml` |
|---|---|---|
| Exchange a shirt 10 days after delivery | Refused, 7 days | Goes to the team, 14 days |
| Can I return perfume? | No | Yes, within 14 days |
| Exchange home items | No | Yes, within 30 days |
| COD messages for one order | At most 3 | At most 2 |
| Pickup without human approval | Never | Never |

Run it:
```bash
pytest -q tests/test_adoption.py
```
Or try it yourself: set `CLIENT_CONFIG=config/client_b.yaml` in `.env` and restart the agent.
