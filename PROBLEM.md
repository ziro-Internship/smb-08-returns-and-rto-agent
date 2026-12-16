# Problem & users (Day 2)

## Who uses this agent

| User | Organisation | How many | Tech-savvy? | What they do |
|---|---|---|---|---|
| **Operations executive** (primary) | Small/medium Indian D2C brand (fashion, footwear, beauty, home), about 1,000-10,000 orders a month | 1-3 per brand | Medium: lives in WhatsApp, Excel and the Shopify/courier dashboards, does not code | Handles every return, exchange and COD follow-up by hand |
| **D2C founder / owner** (approver) | Same brand | 1 | Medium to high, but has very little time | Approves refunds, policy exceptions and damaged-goods claims |
| **Online shopper** (end customer) | Buys from the brand, often on Cash on Delivery | Thousands | Low to medium: uses WhatsApp/Telegram, writes in English or Hinglish | Asks for a return or exchange; confirms COD orders |

The agent talks to the **shopper** in chat and hands decisions to the **ops executive** and **founder**.

## Their pain today

**1. COD orders turn into RTO.** Indian D2C brands lose **15-30% of Cash-on-Delivery orders to RTO** (Return to Origin): the customer refuses the parcel, gave a wrong address or pincode, or is unreachable. COD orders cost the customer nothing to refuse, so RTO on COD (about 25-37%) is many times higher than on prepaid (about 5%), and in Tier 3 towns it is roughly double the metro rate. Every RTO costs the brand forward **and** return shipping (about Rs 80-150 per parcel), stock stuck in transit for 1-2 weeks, and sometimes damaged goods. Nobody confirms COD orders before they ship because calling every customer takes too long.

**2. Returns are handled by hand over WhatsApp.** For each return the ops executive:
- reads a WhatsApp message (often in Hinglish, often missing the order number),
- finds the order in Shopify, checks the delivery date and the return window,
- checks the category against the policy (innerwear and cosmetics cannot be returned),
- asks for photos, waits, and looks at them to judge "damaged" or "wrong item",
- asks the founder for approval on refunds and exceptions,
- books a reverse pickup on the courier portal and messages the customer back.

This takes **about 10-15 minutes per return**. On a busy day (30-50 returns) that is **5-8 hours** of one person's time. Mistakes happen: returns accepted outside the window, non-returnable items picked up, refunds sent twice, customers left without replies for days and leaving 1-star reviews.

## User stories

1. As an **online shopper**, I want to start a return or exchange by sending a chat message (English or Hinglish) with my order number, so that I don't have to wait for someone to answer WhatsApp.
2. As an **operations executive**, I want the agent to check every return automatically against the policy (return window, non-returnable categories, exchange rules), so that I stop wasting time on ineligible requests and stop accepting them by mistake.
3. As an **operations executive**, I want the agent to collect product photos from the customer before a damaged or wrong-item return goes ahead, so that I have proof before any pickup is booked.
4. As a **D2C founder**, I want every refund, policy exception and damaged-goods claim to wait for my "yes" before the reverse pickup is booked or money goes out, so that no refund or pickup happens without a human checking it.
5. As a **D2C founder**, I want the agent to message every new COD customer to confirm the order and mark it confirmed, cancelled or unreachable before it ships, so that we stop paying shipping both ways on parcels that will be refused.

## What success looks like

| Measure | Today | Target with the agent |
|---|---|---|
| Ops time per return | 10-15 min | under 2 min (only approve/reject) |
| First reply to a return request | hours to days | under 1 minute |
| Ineligible returns accepted by mistake | happens every week | 0 (policy checked every time) |
| Refunds or pickups without human approval | possible | 0 (every one waits for a "yes") |
| COD orders confirmed before shipping | about 0% | 90%+ contacted |
| COD RTO rate | 25-37% | cut by about a third, by cancelling unconfirmed and unreachable orders before they ship |
