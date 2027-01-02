# SMB-08 · Returns & RTO Agent

An AI agent that handles return and exchange requests for small online brands. It also asks customers to confirm Cash on Delivery (COD) orders, so fewer parcels come back unpaid.

Built in the Ziro.digital 20-Day Agent Internship.

- **Live demo:** https://returns-rto-agent.onrender.com, or search **@rto_cod_bot** in Telegram
- **Demo video:** https://drive.google.com/file/d/1bIob8NR0_Ngy6z7LZRrcbev0t9z1VHeW/view?usp=sharing

The free server sleeps when nobody uses it, so the first answer can take about a minute.

## The problem
- D2C brands lose 15-30% of COD orders to RTO (Return to Origin). The customer refuses the parcel or can't be reached, and the brand pays for shipping both ways. (Figure from the Ziro project brief.)
- Every return is checked by hand over WhatsApp, which is slow.

**Who uses it:** the operations executive approves normal requests, the founder approves exceptions, and the shopper chats with the agent.

## What it does
- **Returns and exchanges:** finds the order, checks the shop's policy, asks for a photo when it's needed, and books the pickup after a human says yes.
- **COD confirmation:** prepares a message that asks the customer to confirm, then marks the order confirmed or cancelled after a human says yes.
- **Policy questions:** answers from the shop's own rules, in English or Hinglish.

## Architecture

```mermaid
flowchart TD
    Customer([Customer message]) --> Input[Check the message]
    Input --> LLM[Understand it<br/>AI model]
    LLM -->|policy question| Policy[Search the policy]
    LLM -->|no order number| Reply
    LLM -->|return, exchange or COD answer| Order[Find the order<br/>and check who owns it]
    Shop([New COD order]) --> Order

    Order -->|not found or not theirs| Reply
    Order -->|return or exchange| Rules[Check the rules<br/>Python]
    Rules -->|not allowed| Reply
    Rules -->|damaged or wrong item| Photo[Check the photo]
    Photo -->|no good photo yet| Reply
    Photo -->|photo is fine| Human
    Rules -->|allowed| Human
    Order -->|COD| Cod[Prepare the COD message<br/>or status change]
    Cod --> Human

    Human{{PAUSE<br/>a human approves or rejects}}
    Human -->|approved| Act[Book the pickup, send the message<br/>or update the order]
    Human -->|rejected| Reply[Reply to the customer]
    Act --> Reply
    Policy --> Reply
```

- The pause is LangGraph's `interrupt()`. The waiting request is saved in Postgres, so it survives a restart.
- The customer is told "your request is with our team" before the pause.
- Channel: Telegram webhook -> FastAPI (`app/api.py`) -> the graph (`app/graph.py`) -> Postgres.

## Who decides what

| Decision | Who |
|---|---|
| What does the customer want? | The AI model |
| Is it inside the return days? Can it be returned? | Python, with the rules in `config/client.yaml` |
| Is this order linked to this phone number? | Python |
| Book a pickup, change an order, send a COD message | A human must approve first |
| A damaged item from a non-returnable category | Only the founder |

The AI model never counts days, approves anything or writes amounts. Replies are fixed templates filled with facts from the tools.

## Tools

| Tool | What it does | Needs a human "yes" |
|---|---|---|
| `lookup_order` | Finds an order by its number or phone | No |
| `check_return_eligibility` | Checks the return rules and dates | No |
| `analyze_return_photo` | Checks that a photo was sent (simulated) | No |
| `search_return_policy` | Finds the matching policy text | No |
| `book_reverse_pickup` | Books the courier pickup (simulated) | **Yes** |
| `update_order_status` | Changes the order's status (simulated) | **Yes** |
| `confirm_cod_order` | Sends the COD message (simulated) | **Yes** |

## Set up and run
You need Python 3.12. Without a model key the agent uses simple keyword rules, so you can try it for free.

```bash
git clone https://github.com/ziro-Internship/smb-08-returns-and-rto-agent.git
cd smb-08-returns-and-rto-agent
python -m venv .venv
.venv\Scripts\activate             # Mac or Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env             # Mac or Linux: cp .env.example .env
```

In `.env`, set `AGENT_TODAY=2026-12-17`, because the demo orders were made for that date.
For the real model, also set `LLM_MODEL=groq:openai/gpt-oss-120b` and `GROQ_API_KEY`.

```bash
python -m app.graph                # chat in the terminal, you also play the team
python scripts/demo_cod.py         # the Cash on Delivery flow
uvicorn app.api:app --reload       # the API on http://localhost:8000
python -m app.telegram_bot         # Telegram on your own computer (use a separate test bot)
```

Try: `I want to exchange ORD-10003, the size is too small`

## Deploy
On one computer, with its own Postgres database (needs Docker):
```bash
docker compose up --build
```
On the internet: Render builds the `Dockerfile`, and Neon keeps the Postgres database.
Set these in the host's dashboard, never in git: `LLM_MODEL`, `GROQ_API_KEY`, `DATABASE_URL`, `API_KEY`,
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_OPS_CHAT_ID`, `TELEGRAM_FOUNDER_CHAT_ID`, `TELEGRAM_WEBHOOK_SECRET`, `AGENT_TODAY`.

- When the server starts, it connects the Telegram webhook by itself.
- `/chat` and `/approve` need the `X-API-Key` header. `/webhook` needs Telegram's secret header.

To use it for another shop, change the settings, not the code: see [ADOPTION.md](ADOPTION.md).

## Tests and results
```bash
pytest -q
python evals/run_evals.py          # 50 conversations, offline
python evals/run_evals.py --live   # the same with the real model
```
- With the Groq model: **49 of 50** test conversations passed (28 December 2026). Offline keyword rules: 48 of 50.
- In these tests, no risky action ran without a human's approval.
- Details and failures: [EVALS.md](EVALS.md). With Langfuse keys in `.env`, every step can be seen as a trace.

## What is simulated
This is a demo. Please don't use it with real customers yet.
- All orders, names and phone numbers are made up.
- The courier, the shop system and the COD message are simulated. Nothing real is booked or sent.
- The photo check doesn't look at the damage. A human must look at the photo.
- `/login` doesn't prove that the phone number is yours.
- If a customer never answers a COD message, the order is not cancelled automatically.

## Repo map
| Path | What | Day |
|---|---|---|
| `PROBLEM.md` | Users, pain, user stories | 2 |
| `DATA_SCHEMA.md` | Tables, fields, sample rows | 3 |
| `scripts/generate_data.py`, `data/`, `DATA_CARD.md` | Synthetic data | 4 |
| `DESIGN.md` | The first design: graph, state, tools, approvals | 5 |
| `app/tools/` + `tests/` | Tools with tests | 6-7 |
| `app/prompts/`, `app/llm.py` | Prompts and model | 8 |
| `app/graph.py`, `app/state.py` | The agent graph | 9-11 |
| `app/api.py`, `app/telegram_bot.py` | Channel / API | 12 |
| `EVALS.md`, `evals/`, `app/tracing.py` | Test conversations, pass rate and traces | 14-15 |
| `Dockerfile`, `docker-compose.yml`, `app/storage.py` | Deploy and database | 16 |
| `ADOPTION.md`, `config/client.yaml`, `config/client_b.yaml`, `app/config.py` | Adoption kit: a new shop changes settings, not code | 17 |
| `README.md`, `scripts/demo_cod.py` | Docs and demo | 18 |

## Rules
- Never commit `.env`, API keys or real people's data.
- Risky actions (messages, pickups, order changes) wait for a human "yes".
