"""Accounts and login sessions.

Passwords are never stored: only an Argon2 hash. A login creates a random session
token for the browser cookie; only a SHA-256 hash of that token is stored, so a
leaked database can't be used to log in.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta

from pwdlib import PasswordHash

from app import settings
from app.expenses import NotFoundError

password_hasher = PasswordHash.recommended()     # Argon2id with safe settings

SESSION_DAYS = 30
MIN_PASSWORD_LENGTH = 10
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DUMMY_HASH = password_hasher.hash("dummy-password-for-timing")

MAX_FAILED_LOGINS = 5          # wrong passwords allowed per email...
LOCKOUT_MINUTES = 15           # ...within this many minutes


class AuthError(Exception):
    """Wrong email/password, or an expired/invalid session."""


class TooManyAttempts(Exception):
    """Too many wrong passwords for this email recently (slows down guessing)."""


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("Please enter a valid email address")
    return email


def create_user(conn, email: str, password: str, name: str = "") -> dict:
    email = _clean_email(email)
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise ValueError("An account with this email already exists")
    with conn:
        cur = conn.execute(
            "INSERT INTO users (email, name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (email, name.strip(), password_hasher.hash(password), _now().isoformat()),
        )
    return get_user(conn, cur.lastrowid)


def get_user(conn, user_id: int) -> dict:
    row = conn.execute("SELECT id, email, name FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"No user with id {user_id}")
    user = dict(row)
    user["is_admin"] = bool(settings.ADMIN_EMAIL) and user["email"] == settings.ADMIN_EMAIL
    return user


def _recent_failures(conn, email: str) -> int:
    since = (_now() - timedelta(minutes=LOCKOUT_MINUTES)).isoformat()
    return conn.execute(
        "SELECT COUNT(*) FROM login_attempts WHERE email = ? AND created_at >= ?", (email, since)
    ).fetchone()[0]


def _record_failure(conn, email: str) -> None:
    with conn:
        conn.execute("INSERT INTO login_attempts (email, created_at) VALUES (?, ?)", (email, _now().isoformat()))


def authenticate(conn, email: str, password: str) -> dict:
    """Return the user if email + password are right. Same error either way,
    so nobody can find out which emails have accounts. After too many wrong
    passwords for one email, refuse for a while — even the right password."""
    email = (email or "").strip().lower()
    if _recent_failures(conn, email) >= MAX_FAILED_LOGINS:
        raise TooManyAttempts(f"Too many failed attempts. Try again in {LOCKOUT_MINUTES} minutes.")

    row = conn.execute("SELECT id, password_hash FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        password_hasher.verify(password or "", DUMMY_HASH)   # take the same time as a real check
        _record_failure(conn, email)
        raise AuthError("Wrong email or password")
    if not password_hasher.verify(password or "", row["password_hash"]):
        _record_failure(conn, email)
        raise AuthError("Wrong email or password")

    with conn:                                               # success: start counting from zero again
        conn.execute("DELETE FROM login_attempts WHERE email = ?", (email,))
    return get_user(conn, row["id"])


def create_session(conn, user_id: int) -> str:
    """Start a login session. Returns the token to put in the cookie (shown only once)."""
    token = secrets.token_urlsafe(32)
    now = _now()
    with conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (_hash_token(token), user_id, now.isoformat(), (now + timedelta(days=SESSION_DAYS)).isoformat()),
        )
    return token


def user_from_session(conn, token: str | None) -> dict:
    if not token:
        raise AuthError("Please log in")
    row = conn.execute(
        "SELECT user_id, expires_at FROM sessions WHERE token_hash = ?", (_hash_token(token),)
    ).fetchone()
    if row is None or row["expires_at"] < _now().isoformat():
        raise AuthError("Your session has expired. Please log in again")
    return get_user(conn, row["user_id"])


def delete_session(conn, token: str | None) -> None:
    if token:
        with conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))
