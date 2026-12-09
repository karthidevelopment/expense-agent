import pytest
from fastapi.testclient import TestClient

from app import settings
from app.db import get_connection, init_db
from app.main import app, get_db

INVITE = "family-2026"


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "auth_api.db"
    conn = get_connection(db_file)
    init_db(conn)
    conn.close()

    def override_get_db():
        c = get_connection(db_file)
        try:
            yield c
        finally:
            c.close()

    monkeypatch.setattr(settings, "INVITE_CODE", INVITE)
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)     # the test client uses plain http
    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def register(client, email="a@example.com", password="long-password-1", invite=INVITE):
    return client.post("/auth/register", json={
        "email": email, "password": password, "name": "A", "invite_code": invite,
    })


def test_register_logs_you_in(client):
    r = register(client)
    assert r.status_code == 201
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/auth/me").json()["email"] == "a@example.com"


def test_wrong_invite_code_is_rejected(client):
    assert register(client, invite="guess").status_code == 401
    assert client.get("/auth/me").status_code == 401


def test_signup_closed_when_no_invite_code_set(client, monkeypatch):
    monkeypatch.setattr(settings, "INVITE_CODE", "")
    assert register(client, invite="").status_code == 401


def test_login_logout(client):
    register(client)
    client.post("/auth/logout")
    assert client.get("/auth/me").status_code == 401

    assert client.post("/auth/login", json={"email": "a@example.com", "password": "wrong-pass-123"}).status_code == 401
    assert client.post("/auth/login", json={"email": "a@example.com", "password": "long-password-1"}).status_code == 200
    assert client.get("/auth/me").status_code == 200


def test_me_without_cookie_is_401(client):
    r = client.get("/auth/me")
    assert r.status_code == 401
    assert r.json()["detail"] == "Please log in"


def test_bad_signup_data_is_400(client):
    assert register(client, password="short").status_code == 400
    assert register(client, email="nope").status_code == 400