"""Swap test (Day 17): a second shop uses the same code. Only the settings file is different."""
from datetime import date

import pytest
import yaml

import app.telegram_bot as bot
from app.config import ROOT, check_config, load_config, load_policy
from app.graph import approve, build_graph, chat
from app.tools import mock_services as mock
from app.tools.messaging import send_cod_confirmation
from app.tools.policy_search import search_policy

PHONE = "+91-9999900003"
EXCHANGE = "I want to exchange ORD-10003, the size is too small"
TEN_DAYS_LATER = date(2026, 12, 23)  # ORD-10003 (apparel) was delivered on 2026-12-13


@pytest.fixture(autouse=True)
def clean_mocks():
    mock.reset()
    yield
    mock.reset()


@pytest.fixture
def shop_b(monkeypatch):
    monkeypatch.setenv("CLIENT_CONFIG", "config/client_b.yaml")


def test_shop_a_refuses_after_10_days():
    state = chat(build_graph(today=TEN_DAYS_LATER), "t", EXCHANGE, customer_phone=PHONE)
    assert state["status"] == "not_eligible"
    assert "7 days" in state["messages"][-1].content


def test_shop_b_accepts_the_same_order(shop_b):
    graph = build_graph(today=TEN_DAYS_LATER)
    state = chat(graph, "t", EXCHANGE, customer_phone=PHONE)
    assert state["status"] == "awaiting_approval"
    assert len(mock.PICKUPS) == 0  # shop B also needs a human "yes"
    state = approve(graph, "t")
    assert state["status"] == "approved_done"
    assert "ORD-10003" in mock.PICKUPS


def test_shop_b_has_its_own_category_rules(shop_b):
    policy = load_policy()
    assert policy["home"]["return_window_days"] == 30
    assert policy["cosmetics"]["returnable"] is True
    assert policy["footwear"]["exchangeable"] is False
    assert policy["innerwear"]["returnable"] is False


def test_policy_answers_change_too(monkeypatch):
    assert "cannot be returned" in search_policy("Can I return perfume?")[0]["text"]
    monkeypatch.setenv("CLIENT_CONFIG", "config/client_b.yaml")
    assert "within 14 days" in search_policy("Can I return perfume?")[0]["text"]


def test_welcome_uses_the_shop_name(shop_b, monkeypatch):
    texts = []

    def fake_send(_chat_id, text):
        texts.append(text)

    monkeypatch.setattr(bot, "send_message", fake_send)
    bot.send_welcome("1")
    assert "Demo Home Living" in texts[0]


def test_cod_message_and_limit_change(shop_b):
    order_id = "ORD-10164"
    first = send_cod_confirmation(order_id)
    assert "Demo Home Living" in first["text"]
    assert "within 48 hours" in first["text"]
    assert send_cod_confirmation(order_id)["status"] == "sent"
    assert send_cod_confirmation(order_id)["status"] == "blocked"  # shop B allows only 2


# ---------------- mistakes in the settings file ----------------

@pytest.mark.parametrize("name, value, message", [
    ("return_window_days", "7 days", "return_window_days has the wrong kind of value"),
    ("return_window_days", 0, "must be 1 or more"),
    ("non_returnable", ["inerwear"], "not in categories"),
    ("categories", {"apparel": {"keywords": []}}, "exchangeable"),
])
def test_wrong_setting_gives_a_clear_error(name, value, message):
    config = load_config()
    config[name] = value
    with pytest.raises(ValueError, match=message):
        check_config(config, "client.yaml")


def test_missing_setting_gives_a_clear_error():
    config = load_config()
    del config["support_contact"]
    with pytest.raises(ValueError, match="support_contact is missing"):
        check_config(config, "client.yaml")


def test_agent_does_not_start_with_a_missing_file(monkeypatch):
    monkeypatch.setenv("CLIENT_CONFIG", "config/no_such_shop.yaml")
    with pytest.raises(ValueError, match="not found"):
        build_graph()


def test_both_shops_have_the_same_settings():
    """A new setting must be added to both files."""
    shop_a = yaml.safe_load((ROOT / "config/client.yaml").read_text(encoding="utf-8"))
    shop_b = yaml.safe_load((ROOT / "config/client_b.yaml").read_text(encoding="utf-8"))
    assert set(shop_a) == set(shop_b)
