"""The agent's tools (Days 6-7)."""
from app.tools.eligibility import check_return_eligibility
from app.tools.logistics import book_reverse_pickup
from app.tools.messaging import confirm_cod_order
from app.tools.orders import lookup_order
from app.tools.photos import analyze_return_photo
from app.tools.policy_search import search_return_policy
from app.tools.shopify import update_order_status

TOOLS = [
    # read-only: safe to run any time
    lookup_order,
    check_return_eligibility,
    analyze_return_photo,
    search_return_policy,
    # risky: change something in the (mock) outside world
    confirm_cod_order,
    book_reverse_pickup,
    update_order_status,
]

# Tools that change something in the real world need a human "yes" first (approval_gate in app/graph.py).
NEEDS_APPROVAL = {"confirm_cod_order", "book_reverse_pickup", "update_order_status"}
