from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.db import get_connection, init_db
from app.main import app, get_chat_fn, get_db


def tool_call(name, args):
    return NS(message=NS(content="", tool_calls=[NS(function=NS(name=name, arguments=args))]))


def text(content):
    return NS(message=NS(content=content, tool_calls=None))


@pytest.fixture
def make_client(tmp_path):
    """Build a client whose fake model replies with the given answers, in order."""
    db_file = tmp_path / "chat.db"
    conn = get_connection(db_file)
    init_db(conn)
    conn.close()

    def override_get_db():
        c = get_connection(db_file)
        try:
            yield c
        finally:
            c.close()

    def build(*replies):
        answers = iter(replies)
        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_chat_fn] = lambda: (lambda **kwargs: next(answers))
        return TestClient(app)

    yield build
    app.dependency_overrides.clear()


def test_chat_plain_answer(make_client):
    client = make_client(text("Hello!"))
    r = client.post("/chat", json={"message": "hi"})
    assert r.json() == {"reply": "Hello!", "pending": None}


def test_add_needs_confirmation_then_saves(make_client):
    client = make_client(tool_call("add_expense", {"amount": 450, "category": "Food", "note": "Swiggy"}))
    out = client.post("/chat", json={"message": "spent 450 on swiggy"}).json()
    assert out["pending"]["tool"] == "add_expense"
    assert client.get("/expenses").json() == []             # nothing saved yet

    done = client.post("/chat/confirm", json=out["pending"]).json()
    assert done["result"]["amount"] == 450.0
    assert len(client.get("/expenses").json()) == 1         # saved after confirm


def test_confirm_rejects_unknown_tool(make_client):
    client = make_client()
    r = client.post("/chat/confirm", json={"tool": "drop_table", "args": {}})
    assert r.status_code == 400


def test_confirm_revalidates_values(make_client):
    client = make_client()
    r = client.post("/chat/confirm", json={"tool": "add_expense", "args": {"amount": -5, "category": "Food"}})
    assert r.status_code == 400


def test_empty_message_is_400(make_client):
    client = make_client()
    assert client.post("/chat", json={"message": "  "}).status_code == 400