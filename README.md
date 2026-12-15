# SMB-08 · Returns & RTO Agent

Handles return and exchange requests end to end, and confirms COD orders before they ship, so D2C brands lose less money to RTO.

Built in the Ziro.digital 20-Day Agent Internship.

## Who uses it

- **Operations executive**: handles return and exchange requests every day, mostly by hand over WhatsApp.
- **D2C founder**: approves refunds and policy exceptions.

**The pain:** D2C brands lose 15-30% of Cash-on-Delivery (COD) orders to RTO (Return to Origin): the customer refuses the parcel or can't be reached, and the brand pays shipping both ways. Returns are slow because every one is checked by hand.

## What it does

- **Checks return eligibility:** looks up the order and checks it against the return policy (return window, non-returnable categories like innerwear and cosmetics, exchange rules).
- **Collects proof:** asks the customer for photos of the product before a return goes ahead.
- **Books the reverse pickup after a human "yes":** refunds, policy exceptions and outgoing messages wait for approval from the founder or ops executive.
- **Confirms COD orders:** messages customers on new COD orders and marks each one confirmed, cancelled or unreachable, which cuts RTO.

## How it works

_Coming on Day 5 with DESIGN.md: the graph diagram, state, tools and approval steps._


## How it works
<Short explanation + the graph diagram from DESIGN.md.>

```
START -> agent -> (tool call?) -> approval -> tools -> agent -> END
```

## Run it
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # add your model + key (optional: works offline without)
python scripts/generate_data.py --rows 200
python -m app.graph             # chat in the terminal
uvicorn app.api:app --reload    # or run the API on http://localhost:8000
```

## Tests and evals
```bash
pytest -q
python evals/run_evals.py       # writes evals/report.md
```

## Deploy
```bash
docker compose up --build
```
Live demo: <link> · Demo video: <link>

## Repo map
| Path | What | Day |
|---|---|---|
| `PROBLEM.md` | Users, pain, user stories | 2 |
| `DATA_SCHEMA.md` | Tables, fields, sample rows | 3 |
| `scripts/generate_data.py`, `data/`, `DATA_CARD.md` | Synthetic data | 4 |
| `DESIGN.md` | Graph diagram, state, tools, approvals | 5 |
| `app/tools/` + `tests/` | Tools with tests | 6-7 |
| `app/prompts/`, `app/llm.py` | Prompts and model | 8 |
| `app/graph.py`, `app/state.py` | The agent graph | 9-11 |
| `app/api.py` | Channel / API | 12 |
| `EVALS.md`, `evals/` | Test conversations and pass rate | 14-15 |
| `Dockerfile`, `docker-compose.yml` | Deploy | 16 |
| `ADOPTION.md`, `config/client.yaml` | Adoption kit | 17 |

## Rules
- Never commit `.env`, API keys or real people's data.
- Risky actions (messages, payments) wait for a human "yes".

# SMB-08 · Returns & RTO Agent

Handles return and exchange requests end to end, and confirms COD orders before they ship, so D2C brands lose less money to RTO.

Built in the Ziro.digital 20-Day Agent Internship.

## Who uses it

- **Operations executive**: handles return and exchange requests every day, mostly by hand over WhatsApp.
- **D2C founder**: approves refunds and policy exceptions.

**The pain:** D2C brands lose 15-30% of Cash-on-Delivery (COD) orders to RTO (Return to Origin): the customer refuses the parcel or can't be reached, and the brand pays shipping both ways. Returns are slow because every one is checked by hand.

## What it does

- **Checks return eligibility:** looks up the order and checks it against the return policy (return window, non-returnable categories like innerwear and cosmetics, exchange rules).
- **Collects proof:** asks the customer for photos of the product before a return goes ahead.
- **Books the reverse pickup after a human "yes":** refunds, policy exceptions and outgoing messages wait for approval from the founder or ops executive.
- **Confirms COD orders:** messages customers on new COD orders and marks each one confirmed, cancelled or unreachable, which cuts RTO.

## How it works

_Coming on Day 5 with DESIGN.md: the graph diagram, state, tools and approval steps._
