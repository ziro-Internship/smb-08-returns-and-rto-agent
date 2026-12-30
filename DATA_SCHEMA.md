# Data schema (Day 3)

All data is synthetic. No real people. Names are made with `faker` (locale `en_IN`), phone numbers are mock numbers in the `+91-99999xxxxx` range, and photo links point to a fake domain (`photos.example.com`).

Files live in `data/` and are created on Day 4 by `scripts/generate_data.py`: tables as CSV, the return policy as JSON.

## Tables

| Table | File | One row is... | Used by |
|---|---|---|---|
| `orders` | `data/orders.csv` | one customer order | both jobs: look up order, find new COD orders |
| `return_requests` | `data/return_requests.csv` | one return or exchange request | job 1: returns |
| `return_policy` | `data/return_policy.json` | one product category's rules | used to make the demo data. Since Day 17 the agent reads `config/client.yaml` |
| `cod_confirmations` | `data/cod_confirmations.csv` | one COD confirmation attempt | job 2: COD confirmation |
| `pincodes` | `data/pincodes.csv` | one Indian pincode | address check, reverse pickup, city tier |
| `customer_messages` | `data/customer_messages.csv` | one sample customer chat message | testing and evals (Day 14) |

### orders
| Field | Type | Example | Notes |
|---|---|---|---|
| order_id | text | ORD-10231 | primary key |
| customer_name | text | Ananya Rao | fake (faker) |
| customer_phone | text | +91-9999900001 | mock number; links a chat to the customer |
| pincode | text | 500032 | text, not integer, so leading zeros are kept; -> `pincodes.pincode` |
| city | text | Hyderabad | |
| city_tier | integer | 1 | 1 = metro, 2, 3 = small town (RTO about 2x metro) |
| address | text | Flat 402, Lake View Apts, Gachibowli | fake; some rows deliberately incomplete |
| payment_mode | text | COD | `COD` or `Prepaid` |
| category | text | apparel | -> `return_policy.category` |
| product_name | text | Cotton Kurta - Blue, M | |
| price_inr | integer | 1299 | rupees, no decimals |
| order_date | date | 2026-12-01 | |
| delivery_date | date | 2026-12-05 | empty if not delivered yet |
| order_status | text | delivered | `placed`, `confirmed`, `shipped`, `delivered`, `rto`, `cancelled`, `returned` |

### return_requests
| Field | Type | Example | Notes |
|---|---|---|---|
| request_id | text | RET-0001 | primary key |
| order_id | text | ORD-10231 | -> `orders.order_id` |
| request_type | text | return | `return` (refund) or `exchange` |
| reason | text | damaged | `damaged`, `wrong_item`, `size_issue`, `not_as_described`, `changed_mind` |
| customer_message | text | Kurta ka stitch khula hua hai | the customer's own words (English or Hinglish) |
| photo_url | text | https://photos.example.com/RET-0001.jpg | empty until the customer sends a photo |
| requested_at | datetime | 2026-12-07T10:15:00+05:30 | India time (IST) |
| eligibility_status | text | eligible | `eligible`, `not_eligible`, `needs_exception` |
| eligibility_reason | text | within 7-day window | why the agent decided it; shown to the approver |
| ops_approval | text | Pending | `Pending`, `Approved`, `Rejected` (human decision, never the agent's) |
| approved_by | text | founder | `ops_executive` or `founder`; empty while Pending |
| refund_amount_inr | integer | 1299 | 0 for exchanges |
| pickup_status | text | not_booked | `not_booked`, `booked`, `picked_up` (booked only after Approved) |

### return_policy
Stored as JSON (one object per category), because it is configuration the brand edits, not transaction data.

| Field | Type | Example | Notes |
|---|---|---|---|
| category | text | apparel | primary key |
| returnable | boolean | true | `false` for innerwear and cosmetics (hygiene) |
| exchangeable | boolean | true | size/colour exchange allowed |
| return_window_days | integer | 7 | days after `delivery_date` |
| photo_required | boolean | true | photo needed for `damaged` / `wrong_item` |
| refund_mode | text | original_payment | `original_payment` or `store_credit` (COD refunds usually go as store credit or bank transfer) |

### cod_confirmations
| Field | Type | Example | Notes |
|---|---|---|---|
| confirmation_id | text | COD-0001 | primary key |
| order_id | text | ORD-10240 | -> `orders.order_id` (COD orders only) |
| customer_phone | text | +91-9999900007 | copied from the order |
| message_sent_at | datetime | 2026-12-10T11:00:00+05:30 | empty until a human approves sending |
| attempts | integer | 1 | up to 3 tries before marking unreachable |
| customer_response | text | Confirmed | `Confirmed`, `Cancelled`, or empty if no reply |
| responded_at | datetime | 2026-12-10T11:42:00+05:30 | empty if no reply |
| status | text | confirmed | `pending`, `confirmed`, `cancelled`, `unreachable` |

### pincodes
| Field | Type | Example | Notes |
|---|---|---|---|
| pincode | text | 500032 | primary key; 6 digits |
| city | text | Hyderabad | |
| state | text | Telangana | |
| city_tier | integer | 1 | 1, 2 or 3 |
| reverse_pickup_available | boolean | true | if false, the customer must ship the item back themselves |
| cod_rto_risk | text | low | `low`, `medium`, `high` (Tier 3 and bad-address areas are higher) |

### customer_messages
| Field | Type | Example | Notes |
|---|---|---|---|
| message_id | text | MSG-001 | primary key |
| language | text | hinglish | `english` or `hinglish` |
| intent | text | return | `return`, `exchange`, `cod_confirm`, `cod_cancel`, `other` |
| text | text | Mera order ORD-10231 return karna hai, size chhota hai | |
| expected_order_id | text | ORD-10231 | for evals: what the agent should extract (empty if missing) |

## Sample rows

**orders**
| order_id | customer_name | customer_phone | pincode | city | city_tier | payment_mode | category | price_inr | order_date | delivery_date | order_status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ORD-10231 | Ananya Rao | +91-9999900001 | 500032 | Hyderabad | 1 | Prepaid | apparel | 1299 | 2026-12-01 | 2026-12-05 | delivered |
| ORD-10235 | Rohit Verma | +91-9999900002 | 845401 | Motihari | 3 | COD | footwear | 1899 | 2026-11-20 | 2026-11-25 | delivered |
| ORD-10238 | Sneha Kulkarni | +91-9999900003 | 411014 | Pune | 1 | COD | cosmetics | 649 | 2026-12-03 | 2026-12-06 | delivered |
| ORD-10240 | Imran Shaikh | +91-9999900007 | 274001 | Deoria | 3 | COD | apparel | 999 | 2026-12-09 | | placed |
| ORD-10244 | Kavya Nair | +91-9999900009 | 000000 | Kochi | 2 | COD | home | 1499 | 2026-11-28 | | rto |

(ORD-10244 has a deliberately bad pincode, the kind of order that ends in RTO.)

**return_requests**
| request_id | order_id | request_type | reason | photo_url | eligibility_status | eligibility_reason | ops_approval | refund_amount_inr | pickup_status |
|---|---|---|---|---|---|---|---|---|---|
| RET-0001 | ORD-10231 | return | damaged | https://photos.example.com/RET-0001.jpg | eligible | within 7-day window, photo received | Pending | 1299 | not_booked |
| RET-0002 | ORD-10235 | exchange | size_issue | | not_eligible | delivered 22 days ago, window is 7 days | Rejected | 0 | not_booked |
| RET-0003 | ORD-10238 | return | changed_mind | | not_eligible | cosmetics are non-returnable | Pending | 649 | not_booked |

**return_policy** (`data/return_policy.json`)
```json
[
  {"category": "apparel",   "returnable": true,  "exchangeable": true,  "return_window_days": 7,  "photo_required": true, "refund_mode": "original_payment"},
  {"category": "footwear",  "returnable": true,  "exchangeable": true,  "return_window_days": 7,  "photo_required": true, "refund_mode": "original_payment"},
  {"category": "home",      "returnable": true,  "exchangeable": false, "return_window_days": 10, "photo_required": true, "refund_mode": "original_payment"},
  {"category": "innerwear", "returnable": false, "exchangeable": false, "return_window_days": 0,  "photo_required": true, "refund_mode": "store_credit"},
  {"category": "cosmetics", "returnable": false, "exchangeable": false, "return_window_days": 0,  "photo_required": true, "refund_mode": "store_credit"}
]
```
(Innerwear and cosmetics still require a photo: a damaged or wrong item can be raised as an exception for the founder to approve.)

**cod_confirmations**
| confirmation_id | order_id | customer_phone | message_sent_at | attempts | customer_response | status |
|---|---|---|---|---|---|---|
| COD-0001 | ORD-10240 | +91-9999900007 | 2026-12-10T11:00:00+05:30 | 1 | Confirmed | confirmed |
| COD-0002 | ORD-10244 | +91-9999900009 | 2026-11-28T18:30:00+05:30 | 3 | | unreachable |
| COD-0003 | ORD-10238 | +91-9999900003 | 2026-12-03T12:05:00+05:30 | 1 | Cancelled | cancelled |

**pincodes**
| pincode | city | state | city_tier | reverse_pickup_available | cod_rto_risk |
|---|---|---|---|---|---|
| 500032 | Hyderabad | Telangana | 1 | true | low |
| 411014 | Pune | Maharashtra | 1 | true | low |
| 845401 | Motihari | Bihar | 3 | false | high |
| 274001 | Deoria | Uttar Pradesh | 3 | true | high |

**customer_messages**
| message_id | language | intent | text | expected_order_id |
|---|---|---|---|---|
| MSG-001 | english | return | Hi, the kurta from order ORD-10231 arrived torn. I want a refund. | ORD-10231 |
| MSG-002 | hinglish | exchange | Bhai shoes chhote aa gaye, ORD-10235 exchange kar do size 9 mein | ORD-10235 |
| MSG-003 | hinglish | return | Mujhe return karna hai par order number yaad nahi | |
| MSG-004 | hinglish | cod_confirm | Haan confirm hai, kal ghar pe rahunga | ORD-10240 |

## Planned data mix (for Day 4)
- About 200 orders: about 60% COD, 40% Prepaid; Tier 1 / 2 / 3 split about 40 / 30 / 30.
- RTO rate: COD about 25-37%, Prepaid about 5%; Tier 3 roughly double Tier 1.
- About 5% of orders with a bad pincode or incomplete address (these mostly end as `rto`).
- Return requests on about 10-15% of delivered orders, including some outside the window and some for non-returnable categories, so every eligibility branch gets tested.

## How tables connect
```
orders.order_id      -> return_requests.order_id    (one order, zero or more return requests)
orders.order_id      -> cod_confirmations.order_id  (one COD order, at most one confirmation record)
orders.category      -> return_policy.category      (which rules apply)
orders.pincode       -> pincodes.pincode            (tier, reverse pickup, RTO risk)
orders.customer_phone   links a chat thread to the customer's orders
customer_messages.expected_order_id -> orders.order_id (used only in evals)
```

Approval rule built into the schema: `return_requests.ops_approval` and the sending of `cod_confirmations.message_sent_at` are set by a human "yes", never by the agent on its own. `pickup_status` can become `booked` only after `ops_approval = Approved`.
