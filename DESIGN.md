# Agent design (Day 5)

> This is the first plan. A few names and steps changed while building. The diagram of the finished agent is in [README.md](README.md).

## Design idea in one paragraph

The agent is a **fixed workflow with an LLM at the edges**, not a free-running LLM that decides what to do next.
- The **LLM** does only two things: it *understands* the customer's message (intent, order id, reason, yes/no, in English or Hinglish) and it *writes* the reply.
- **Plain Python tools** do everything that must be correct: date maths, the return policy, order lookups, status changes.
- **LangGraph `interrupt()`** pauses the graph wherever a person must act: the ops team approving a refund, pickup or outgoing message, or the customer sending a photo or answering a COD check.
- A **checkpointer** saves the paused state per thread (one thread per customer chat, or one per COD order), so the graph can resume hours later exactly where it stopped.

## Graph

Two entry flows share one graph. `classify_intent` decides `flow_type`. The COD flow can also start without a customer message: a new COD order starts its own thread with `flow_type = "COD"`.

```mermaid
graph TD
    START([START]) --> classify[classify_intent<br/>LLM: intent, order_id, reason]
    classify -->|RETURN / EXCHANGE| lookup[lookup_order]
    classify -->|COD| cod_load[load_cod_order]
    classify -->|other / unclear| reply_end[reply_to_customer] --> END1([END])

    %% ---------- Return / exchange flow ----------
    lookup -->|order not found or no order id| ask_id[[interrupt: ask customer for order id]] --> lookup
    lookup -->|found| elig[check_eligibility<br/>Python: window, category, exchange rules]
    elig -->|not_eligible| notify_no[reply: not eligible + reason] --> END2([END])
    elig -->|eligible / needs_exception| need_photo{photo needed<br/>and missing?}
    need_photo -->|yes| ask_photo[[interrupt: wait for customer photo]] --> photo
    need_photo -->|no| ops
    photo[analyze_photo] -->|photo unclear| ask_photo
    photo -->|photo_valid| ops[[INTERRUPT: wait_for_ops_approval<br/>ops / founder sees order, reason, photo, refund]]
    ops -->|Approved| book[book_reverse_pickup]
    ops -->|Rejected| notify_rej[reply: rejected + reason] --> END3([END])
    book --> update_r[update_order_status<br/>return_requested] --> notify_ok[reply: pickup booked] --> END4([END])

    %% ---------- COD confirmation flow ----------
    cod_load -->|already confirmed / cancelled| END5([END])
    cod_load -->|pending| send_ok[[INTERRUPT: ops approves sending<br/>COD confirmation message]]
    send_ok -->|Approved| send[send_confirmation<br/>confirm_cod_order tool]
    send_ok -->|Rejected| END6([END])
    send --> wait[[interrupt: wait_for_customer reply]]
    wait -->|reply| read_reply[classify_reply<br/>LLM: yes / no / unclear]
    wait -->|no reply after timeout| retry{attempts < 3?}
    retry -->|yes| send
    retry -->|no| unreach[update_order_status<br/>unreachable]
    read_reply -->|yes| conf[update_order_status<br/>confirmed: ready to ship]
    read_reply -->|no| cancel_ok[[INTERRUPT: ops approves cancelling<br/>the COD order]]
    cancel_ok -->|Approved| canc[update_order_status<br/>cancelled]
    cancel_ok -->|Rejected: misread| wait
    read_reply -->|unclear| wait
    conf --> END7([END])
    canc --> END7
    unreach --> END7
```

`[[double boxes]]` are places where the graph **pauses** with `interrupt()`. Boxes in CAPITALS are the **human approval points** (ops / founder). The others wait for the customer.

### Nodes

| Node | Kind | What it does |
|---|---|---|
| `classify_intent` | LLM | reads the message and returns `{intent, order_id, reason, request_type}` as structured output. It never decides eligibility |
| `lookup_order` | Python | finds the order in `data/orders.csv` by order id. If the id is missing, it can find the order by the chat's phone number |
| `check_eligibility` | Python tool | applies the rules in `config/client.yaml`: window, non-returnable categories, exchange rules |
| `analyze_photo` | tool | checks that a photo exists and shows the problem (see Tools) |
| `wait_for_ops_approval` | **interrupt** | shows the ops/founder a summary and waits for Approved / Rejected |
| `book_reverse_pickup` | tool (risky) | books the pickup with the courier mock |
| `update_order_status` | tool (risky) | writes the new status to the order store |
| `load_cod_order` | Python | loads a COD order and its confirmation record |
| `send_confirmation` | tool (risky) | sends the COD confirmation message |
| `wait_for_customer` | interrupt | waits for the customer's reply |
| `classify_reply` | LLM | turns "haan bhej do" / "nahi chahiye" into yes / no / unclear |
| `reply_to_customer` | LLM | writes a short, polite reply using **only** facts from the state |

## State

The state is a `TypedDict` in `app/state.py`. Every node reads it and returns only the keys it changes.

```python
class AgentState(TypedDict, total=False):
    # conversation
    messages: Annotated[list[BaseMessage], add_messages]   # chat history (appended, never replaced)
    customer_phone: str                                    # who this thread belongs to

    # routing
    flow_type: Literal["RETURN", "EXCHANGE", "COD", "OTHER"]
    order_id: str | None
    order: dict | None                                     # the row from orders.csv

    # return / exchange flow
    reason: str | None                                     # damaged, wrong_item, size_issue, ...
    eligibility_status: Literal["eligible", "not_eligible", "needs_exception"] | None
    eligibility_reason: str | None                         # shown to ops and to the customer
    photo_url: str | None
    photo_valid: bool | None
    refund_amount_inr: int | None

    # human approval
    pending_action: dict | None                            # the risky action waiting for a "yes"
    ops_approval: Literal["Pending", "Approved", "Rejected"] | None
    approved_by: str | None                                # "ops_executive" or "founder"

    # COD flow
    cod_attempts: int                                      # tries so far (max 3)
    cod_status: Literal["pending", "confirmed", "cancelled", "unreachable"] | None

    # results
    pickup_id: str | None                                  # from book_reverse_pickup
```

| Key | What it holds | Set by |
|---|---|---|
| messages | chat history | every turn |
| flow_type | `RETURN`, `EXCHANGE`, `COD` or `OTHER` | `classify_intent` |
| order_id / order | which order we are talking about | `classify_intent`, `lookup_order` |
| eligibility_status / eligibility_reason | policy result + why | `check_eligibility` (Python only) |
| photo_url / photo_valid | the customer's photo and whether it shows the issue | customer, `analyze_photo` |
| pending_action | the risky tool call waiting for approval | the node before an interrupt |
| ops_approval / approved_by | the human decision | **only** the human, through `Command(resume=...)` |
| cod_attempts / cod_status | COD confirmation progress | COD nodes |
| pickup_id | reverse pickup booking id | `book_reverse_pickup` |

## Tools

All tools are plain Python functions decorated with `@tool`. They return JSON strings so the LLM and the tests read the same thing. "Mock" means they read and write our synthetic files instead of calling a real service.

| # | Tool | Input | Output (JSON) | Risky? |
|---|---|---|---|---|
| 0 | `lookup_order` | `order_id: str` or `phone: str` | `{found, orders: [...]}` newest first (a phone can have several orders) or `{found: false, error}` | no (read-only) |
| 1 | `check_return_eligibility` | `order_id: str, request_type: "return"\|"exchange", reason: str, today: date` | `{eligibility_status, eligibility_reason, days_since_delivery, photo_required, refund_amount_inr}` | no (read-only) |
| 2 | `analyze_return_photo` | `photo_url: str, reason: str` | `{photo_valid: bool, finding: str}` | no (read-only) |
| 3 | `book_reverse_pickup` | `order_id: str, pincode: str` | `{booked: bool, pickup_id, pickup_date}` or `{booked: false, why: "pincode not serviceable"}` | **yes** |
| 4 | `confirm_cod_order` | `order_id: str, phone: str, text: str` | `{sent: bool, message_id, sent_at}` | **yes** |
| 5 | `update_order_status` | `order_id: str, new_status: str` | `{order_id, old_status, new_status}` | **yes** |

Notes on each tool:
- **`check_return_eligibility`:** pure Python. It is the same logic as `scripts/generate_data.py`, moved into `app/tools/`. It takes `today` as an input so tests can fix the date. The LLM never does date maths.
- **`analyze_return_photo`:** version 1 is a rule check (a photo exists, the link is valid, it was sent after delivery), because our photos are placeholder links. The tool's interface is ready for a vision model later. Whatever it says, a human still sees the photo at approval.
- **`book_reverse_pickup`:** a Shiprocket-style mock. It checks `pincodes.csv` (`reverse_pickup_available`) and returns a fake `PKP-xxxx` id. If the pincode isn't serviceable, it returns `booked: false` and the reply tells the customer to self-ship.
- **`confirm_cod_order`:** a messaging mock. On Day 12 it sends through the Telegram bot. It only ever sends to mock `+91-99999` numbers.
- **`update_order_status`:** a Shopify-style mock. It only allows valid changes (for example `placed -> confirmed` or `placed -> cancelled`, never `delivered -> placed`).

## Human approval points

The graph **pauses with `interrupt()`** before every action that moves money, books something or contacts a customer on our own initiative. Nothing on this list runs until a human resumes the graph with `Command(resume={"decision": "Approved", "by": "founder"})`.

| # | Where it pauses | What the human sees | Who decides | Why |
|---|---|---|---|---|
| 1 | `wait_for_ops_approval`, before **`book_reverse_pickup`** | order, product, reason, photo, eligibility reason, refund ₹ | ops executive | a pickup costs courier fees and starts a refund |
| 2 | same node, when **`eligibility_status = needs_exception`** (e.g. damaged cosmetics) | the same, flagged as a policy exception | **founder only** | breaks the written policy, so the owner must agree |
| 3 | before any **refund** amount is confirmed to the customer | refund amount and mode (original payment / store credit) | ops executive | money leaves the business |
| 4 | before **`confirm_cod_order`** sends COD messages | the list of new COD orders to message (approved as a batch, so ops isn't asked 50 times) | ops executive | contacting customers first is an outgoing message |
| 5 | before **`update_order_status` = cancelled** for a COD order | order, the customer's reply | ops executive | cancelling an order loses a sale if the reply was misread |

How it works in code (Day 11):

```python
def wait_for_ops_approval(state: AgentState) -> dict:
    decision = interrupt({                       # graph stops here and saves state
        "action": "book_reverse_pickup",
        "order_id": state["order_id"],
        "eligibility": state["eligibility_reason"],
        "photo": state["photo_url"],
        "refund_inr": state["refund_amount_inr"],
    })
    return {"ops_approval": decision["decision"], "approved_by": decision["by"]}
```

The Telegram channel (Day 12) shows this summary to the ops chat with **Approve / Reject** buttons, and the button calls `graph.invoke(Command(resume=...), config)`.

Not risky (no approval needed): reading orders, checking eligibility, checking photos, and **replying inside a chat the customer started**, since they asked a question. These are read-only or expected answers.

## What the agent must never do

- **Never decide eligibility, dates or amounts itself.** These always come from the Python tools. If a tool fails, it says "let me check with the team" instead of guessing.
- **Never book a pickup, confirm a refund, send a COD message or cancel an order without a human "yes".** There is no code path around the interrupt.
- **Never approve a policy exception** (non-returnable item, outside the window). It can only *flag* one for the founder.
- **Never make up** order details, prices, refund amounts, pickup dates or tracking ids.
- **Never share another customer's data.** It only talks about orders whose phone number matches the chat (`customer_phone`).
- **Never promise a refund before approval.** It says "your request is with our team" until `ops_approval = Approved`.
- **Never message a real phone number.** Synthetic `+91-99999` numbers only, during the whole internship.

## How this maps to the build days

| Day | Builds |
|---|---|
| 6-7 | the 6 tools in `app/tools/` with tests in `tests/` |
| 8 | prompts in `app/prompts/` (classify intent, classify reply, write reply) and `app/llm.py` |
| 9-10 | `app/state.py` and `app/graph.py` with the nodes and edges above; checkpointer memory per thread |
| 11 | the `interrupt()` approval points and resume with `Command` |
| 12 | Telegram channel and `app/api.py` |
