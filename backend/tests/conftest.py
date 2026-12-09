"""Shared test fixtures. pytest loads this file automatically for every test."""
import pytest
from fastapi.testclient import TestClient

from app import auth, settings
from app.db import get_connection, init_db
from app.main import app, get_chat_fn, get_db

INVITE = "test-invite-code"
PASSWORD = "long-password-1"


@pytest.fixture
def db_file(tmp_path):
    """A fresh, empty database file for each test."""
    path = tmp_path / "test.db"
    c = get_connection(path)
    init_db(c)
    c.close()
    return path


@pytest.fixture
def conn(db_file):
    c = get_connection(db_file)
    yield c
    c.close()


@pytest.fixture
def uid(conn):
    """The id of a user who owns the expenses in data-layer tests."""
    return auth.create_user(conn, "owner@example.com", PASSWORD)["id"]


@pytest.fixture
def make_client(db_file, monkeypatch):
    """Build a logged-in test client: make_client("a@example.com", replies=[...]).
    Each client keeps its own cookies, so two clients = two different users.
    `replies` are what the fake AI model answers, in order."""
    def override_get_db():
        c = get_connection(db_file)
        try:
            yield c
        finally:
            c.close()

    monkeypatch.setattr(settings, "INVITE_CODE", INVITE)
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)     # the test client uses plain http
    app.dependency_overrides[get_db] = override_get_db

    def build(email="a@example.com", replies=()):
        if replies:
            answers = iter(replies)
            app.dependency_overrides[get_chat_fn] = lambda: (lambda **kwargs: next(answers))
        client = TestClient(app)
        r = client.post("/auth/register", json={
            "email": email, "password": PASSWORD, "name": "", "invite_code": INVITE,
        })
        assert r.status_code == 201, r.text
        return client

    yield build
    app.dependency_overrides.clear()
