"""AI credit tracker: cost per message, total across all users, admin-only, auto-pause."""
from types import SimpleNamespace as NS

import pytest

from app import agent, auth, settings, usage
from app.llm import ClaudeSession


class FakeClaude:
    """Answers with plain text and reports token usage, like the real API."""

    def __init__(self, input_tokens=3000, output_tokens=100):
        self.calls = 0
        self.messages = self
        self.usage = NS(input_tokens=input_tokens, output_tokens=output_tokens)

    def create(self, **kwargs):
        self.calls += 1
        return NS(content=[NS(type="text", text="You spent ₹450.")], usage=self.usage)


@pytest.fixture(autouse=True)
def credit_settings(monkeypatch):
    monkeypatch.setattr(settings, "CREDIT_START_USD", 4.89)
    monkeypatch.setattr(settings, "CREDIT_PAUSE_BELOW_USD", 0.50)
    monkeypatch.setattr(settings, "CLAUDE_INPUT_USD_PER_MTOK", 0.10)
    monkeypatch.setattr(settings, "CLAUDE_OUTPUT_USD_PER_MTOK", 0.50)
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "admin@example.com")


def use_fake_claude(monkeypatch, fake):
    monkeypatch.setattr(
        agent, "make_session",
        lambda system, user, tools, chat_fn=None: ClaudeSession(system, user, tools, client=fake),
    )


def test_cost_of_one_message():
    # 3,000 tokens in x $0.10/M + 100 out x $0.50/M = $0.00035 = 350 micro-dollars
    assert usage.cost_micro_usd("claude", 3000, 100) == 350
    assert usage.cost_micro_usd("ollama", 3000, 100) == 0          # local model is free


def test_credit_adds_up_all_users(conn):
    a = auth.create_user(conn, "a@example.com", "long-password-1")["id"]
    b = auth.create_user(conn, "b@example.com", "long-password-1")["id"]
    usage.record(conn, a, "claude", 3000, 100)
    usage.record(conn, b, "claude", 3000, 100)
    status = usage.credit_status(conn)
    assert status["month_messages"] == 2
    assert status["spent_usd"] == 0.0007
    assert status["remaining_usd"] == round(4.89 - 0.0007, 4)
    assert status["paused"] is False


def test_agent_records_each_claude_conversation(conn, uid, monkeypatch):
    use_fake_claude(monkeypatch, FakeClaude())
    agent.run_agent(conn, uid, "how much did I spend on food?")
    row = conn.execute("SELECT * FROM ai_usage").fetchone()
    assert (row["user_id"], row["provider"], row["input_tokens"], row["cost_micro_usd"]) == (uid, "claude", 3000, 350)


def test_fast_path_costs_nothing(conn, uid):
    agent.run_agent(conn, uid, "spent 120 on tea")
    assert conn.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0


def test_ai_pauses_when_credit_is_low_but_fast_path_still_works(conn, uid, monkeypatch):
    monkeypatch.setattr(settings, "CREDIT_START_USD", 0.40)          # already below $0.50
    fake = FakeClaude()
    use_fake_claude(monkeypatch, fake)

    out = agent.run_agent(conn, uid, "how much did I spend on food?")
    assert "paused" in out["reply"]
    assert fake.calls == 0                                            # Claude was never called

    out = agent.run_agent(conn, uid, "spent 120 on tea")
    assert out["pending"]["tool"] == "add_expense"                   # still works


def test_only_admin_sees_the_credit(make_client):
    family = make_client("family@example.com")
    assert family.get("/admin/credit").status_code == 403
    assert family.get("/auth/me").json()["is_admin"] is False

    admin = make_client("admin@example.com")
    assert admin.get("/auth/me").json()["is_admin"] is True
    r = admin.get("/admin/credit")
    assert r.status_code == 200
    assert r.json()["start_usd"] == 4.89
