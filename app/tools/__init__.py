"""Your agent's tools (Days 6-7). Add each new tool to TOOLS."""
from app.tools.eligibility import check_return_eligibility
from app.tools.example_tool import lookup_record, send_message
from app.tools.logistics import book_reverse_pickup
from app.tools.messaging import confirm_cod_order
from app.tools.orders import lookup_order
from app.tools.photos import analyze_return_photo
from app.tools.shopify import update_order_status

# lookup_record and send_message are Ziro's examples; the starter graph tests still use them.
# They are removed when the real graph is built (Days 9-11).
TOOLS = [
    # read-only: safe to run any time
    lookup_order,
    check_return_eligibility,
    analyze_return_photo,
    # risky: change something in the (mock) outside world
    confirm_cod_order,
    book_reverse_pickup,
    update_order_status,
    # Ziro's examples
    lookup_record,
    send_message,
]

# Tools that change something in the real world need a human "yes" first (Day 11).
NEEDS_APPROVAL = {"confirm_cod_order", "book_reverse_pickup", "update_order_status", "send_message"}
