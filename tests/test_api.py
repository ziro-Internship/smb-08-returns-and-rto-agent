"""API tests (Day 9: /chat and /approve call the new graph)."""
import importlib
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.tools import mock_services as mock
from app.tools.data import load_orders, load_pincodes


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("AGENT_TODAY", "2026-12-17")  # match the synthetic data's date
    import app.api
    importlib.reload(app.api)  # rebuild the graph with that date
    mock.reset()
    yield TestClient(app.api.app)
    mock.reset()


def test_health(client):
    assert client.get("/health").json() == {"ok": True}


def recent_apparel_order() -> str:
    """An apparel order delivered 1-5 days before 2026-12-17, in a pincode with reverse pickup."""
    pincodes = load_pincodes()
    return next(o["order_id"] for o in load_orders()
                if o["order_status"] == "delivered" and o["category"] == "apparel"
                and 1 <= (date(2026, 12, 17) - date.fromisoformat(o["delivery_date"])).days <= 5
                and pincodes[o["pincode"]]["reverse_pickup_available"] == "True")


def test_chat_then_approve(client):
    order_id = recent_apparel_order()
    r = client.post("/chat", json={"thread_id": "api1", "message": f"{order_id} return karna hai, size chhota hai"}).json()
    assert r["status"] == "awaiting_approval"
    assert r["pending_action"]["tool"] == "book_reverse_pickup"
    r = client.post("/approve", json={"thread_id": "api1", "approve": True}).json()
    assert r["status"] == "approved_done"
    assert "SR-RET-" in r["reply"]


def test_approve_with_nothing_pending(client):
    r = client.post("/approve", json={"thread_id": "empty", "approve": True}).json()
    assert r["reply"] == "Nothing is waiting for approval."
