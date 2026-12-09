"""Limits that matter once the app is on the internet."""
from datetime import datetime, timedelta

import pytest

from app import auth
PASSWORD = "long-password-1"


def test_five_wrong_passwords_lock_the_email(conn):
    auth.create_user(conn, "a@example.com", PASSWORD)
    for _ in range(auth.MAX_FAILED_LOGINS):
        with pytest.raises(auth.AuthError):
            auth.authenticate(conn, "a@example.com", "wrong-password")

    # now even the RIGHT password is refused for a while
    with pytest.raises(auth.TooManyAttempts):
        auth.authenticate(conn, "a@example.com", PASSWORD)


def test_lock_ends_after_the_waiting_time(conn):
    auth.create_user(conn, "a@example.com", PASSWORD)
    old = (datetime.now() - timedelta(minutes=auth.LOCKOUT_MINUTES + 1)).isoformat(timespec="seconds")
    with conn:
        for _ in range(auth.MAX_FAILED_LOGINS):
            conn.execute("INSERT INTO login_attempts (email, created_at) VALUES (?, ?)", ("a@example.com", old))
    assert auth.authenticate(conn, "a@example.com", PASSWORD)["email"] == "a@example.com"


def test_successful_login_resets_the_count(conn):
    auth.create_user(conn, "a@example.com", PASSWORD)
    for _ in range(auth.MAX_FAILED_LOGINS - 1):
        with pytest.raises(auth.AuthError):
            auth.authenticate(conn, "a@example.com", "wrong-password")
    auth.authenticate(conn, "a@example.com", PASSWORD)                 # resets
    with pytest.raises(auth.AuthError):                                # one more mistake is fine
        auth.authenticate(conn, "a@example.com", "wrong-password")


def test_lock_is_per_email(conn):
    auth.create_user(conn, "a@example.com", PASSWORD)
    auth.create_user(conn, "b@example.com", PASSWORD)
    for _ in range(auth.MAX_FAILED_LOGINS):
        with pytest.raises(auth.AuthError):
            auth.authenticate(conn, "a@example.com", "wrong-password")
    assert auth.authenticate(conn, "b@example.com", PASSWORD)          # b is not affected


def test_api_answers_429(make_client):
    client = make_client("a@example.com")
    client.post("/auth/logout")
    for _ in range(auth.MAX_FAILED_LOGINS):
        client.post("/auth/login", json={"email": "a@example.com", "password": "wrong-password"})
    r = client.post("/auth/login", json={"email": "a@example.com", "password": PASSWORD})
    assert r.status_code == 429
    assert "Try again" in r.json()["detail"]


def test_long_chat_message_is_refused(make_client):
    client = make_client()
    r = client.post("/chat", json={"message": "x" * 501})
    assert r.status_code == 400
    assert "too long" in r.json()["detail"]
