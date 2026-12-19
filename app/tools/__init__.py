"""Your agent's tools (Days 6-7). Add each new tool to TOOLS."""
from app.tools.eligibility import check_return_eligibility
from app.tools.example_tool import lookup_record, send_message
from app.tools.orders import lookup_order

# lookup_record and send_message are Ziro's examples; the starter graph tests still use them.
# They are removed when the real graph is built (Days 9-11).
TOOLS = [lookup_order, check_return_eligibility, lookup_record, send_message]

# Tools that change something in the real world need a human "yes" first (Day 11).
NEEDS_APPROVAL = {"send_message"}
