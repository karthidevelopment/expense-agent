"""The most important tests in the project: one user can never see or change
another user's data — through the API, through undo, or through the AI agent."""
from types import SimpleNamespace as NS

import pytest

from app import agent, auth
from app import expenses as ex


def tool_call(name, args):
    return NS(message=NS(content="", tool_calls=[NS(function=NS(name=name, arguments=args))]))


@pytest.fixture
def alice_and_bob(make_client):
    alice = make_client("alice@example.com")
    bob = make_client("bob@example.com")
    r = alice.post("/expenses", json={"amount": 820, "category": "Food", "note": "Alice lunch",
                                      "spent_on": "2026-12-18"})
    return alice, bob, r.json()["id"]


def test_bob_sees_nothing_of_alice(alice_and_bob):
    alice, bob, _ = alice_and_bob
    assert len(alice.get("/expenses").json()) == 1
    assert bob.get("/expenses").json() == []
    assert bob.get("/expenses/search", params={"text": "Alice"}).json() == []
    assert bob.get("/summary", params={"month": "2026-12"}).json()["total"] == 0
    assert bob.get("/history").json() == []


def test_bob_cannot_edit_or_delete_alice_by_guessing_the_id(alice_and_bob):
    alice, bob, alice_expense = alice_and_bob
    assert bob.patch(f"/expenses/{alice_expense}", json={"amount": 1}).status_code == 404
    assert bob.delete(f"/expenses/{alice_expense}").status_code == 404
    assert alice.get("/expenses").json()[0]["amount"] == 820.0      # untouched


def test_bob_cannot_undo_alice_changes(alice_and_bob):
    alice, bob, _ = alice_and_bob
    alice_change = alice.get("/history").json()[0]["id"]
    assert bob.post(f"/history/{alice_change}/undo").status_code == 404
    assert len(alice.get("/expenses").json()) == 1


def test_bob_cannot_confirm_an_action_on_alice_expense(alice_and_bob):
    alice, bob, alice_expense = alice_and_bob
    r = bob.post("/chat/confirm", json={"tool": "delete_expense", "args": {"expense_id": alice_expense}})
    assert r.status_code == 404
    assert len(alice.get("/expenses").json()) == 1


def test_404_does_not_reveal_that_the_expense_exists(alice_and_bob):
    _, bob, alice_expense = alice_and_bob
    someone_elses = bob.delete(f"/expenses/{alice_expense}").json()["detail"]
    missing = bob.delete("/expenses/99999").json()["detail"].replace("99999", str(alice_expense))
    assert someone_elses == missing                      # exactly the same answer


def test_agent_cannot_reach_another_users_expense(conn):
    alice = auth.create_user(conn, "alice@example.com", "long-password-1")["id"]
    bob = auth.create_user(conn, "bob@example.com", "long-password-1")["id"]
    alice_expense = ex.add_expense(conn, alice, 820, "Food", "Alice lunch")["id"]

    # the model (in Bob's chat) tries to delete Alice's expense by id, then gives up
    replies = iter([
        tool_call("delete_expense", {"expense_id": alice_expense}),
        NS(message=NS(content="I couldn't find that.", tool_calls=None)),
    ])
    out = agent.run_agent(conn, bob, "delete expense 1", chat_fn=lambda **k: next(replies))
    assert out["pending"] is None
    assert len(ex.list_expenses(conn, alice)) == 1


def test_model_cannot_choose_the_user(conn):
    alice = auth.create_user(conn, "alice@example.com", "long-password-1")["id"]
    bob = auth.create_user(conn, "bob@example.com", "long-password-1")["id"]
    ex.add_expense(conn, alice, 820, "Food", "Alice lunch")

    # an extra "user_id" sent by the model is dropped; Bob still only sees Bob's data
    result = agent.run_tool(conn, bob, "find_expenses", {"text": "Alice", "user_id": alice})
    assert result == "[]"
