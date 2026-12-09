import pytest

from app import auth
from app.db import get_connection, init_db


@pytest.fixture
def conn(tmp_path):
    c = get_connection(tmp_path / "auth.db")
    init_db(c)
    yield c
    c.close()


def test_create_user_never_stores_the_password(conn):
    user = auth.create_user(conn, "Karthik@Example.com", "correct horse battery", "Karthik")
    assert user["email"] == "karthik@example.com"            # lower-cased
    stored = conn.execute("SELECT password_hash FROM users").fetchone()["password_hash"]
    assert "correct horse" not in stored
    assert stored.startswith("$argon2")


def test_login_works_with_right_password(conn):
    auth.create_user(conn, "a@example.com", "long-password-1")
    assert auth.authenticate(conn, "A@example.com", "long-password-1")["email"] == "a@example.com"


@pytest.mark.parametrize("email, password", [
    ("a@example.com", "wrong-password"),      # wrong password
    ("nobody@example.com", "long-password-1"),  # no such account
])
def test_login_fails_with_the_same_message(conn, email, password):
    auth.create_user(conn, "a@example.com", "long-password-1")
    with pytest.raises(auth.AuthError, match="Wrong email or password"):
        auth.authenticate(conn, email, password)


def test_duplicate_email_short_password_bad_email(conn):
    auth.create_user(conn, "a@example.com", "long-password-1")
    with pytest.raises(ValueError, match="already exists"):
        auth.create_user(conn, "A@EXAMPLE.com", "long-password-2")
    with pytest.raises(ValueError, match="at least"):
        auth.create_user(conn, "b@example.com", "short")
    with pytest.raises(ValueError, match="valid email"):
        auth.create_user(conn, "not-an-email", "long-password-1")


def test_session_round_trip_and_logout(conn):
    user = auth.create_user(conn, "a@example.com", "long-password-1")
    token = auth.create_session(conn, user["id"])
    assert auth.user_from_session(conn, token)["id"] == user["id"]

    stored = conn.execute("SELECT token_hash FROM sessions").fetchone()["token_hash"]
    assert stored != token                                    # only a hash is stored

    auth.delete_session(conn, token)
    with pytest.raises(auth.AuthError):
        auth.user_from_session(conn, token)


def test_bad_or_missing_token(conn):
    for token in [None, "", "made-up-token"]:
        with pytest.raises(auth.AuthError):
            auth.user_from_session(conn, token)