"""Database connection, table setup and small migrations."""
import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "expenses.db"

DEFAULT_CATEGORIES = ["Food", "Groceries", "Transport", "Shopping", "Utilities", "Subscriptions", "Other", "Loans", "Gifts", "Medical", "Education", "Entertainment", "Travel", "Charity"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    name TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT    NOT NULL UNIQUE,         -- stored lower-case
    name          TEXT    NOT NULL DEFAULT '',
    password_hash TEXT    NOT NULL,                -- never the password itself
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT    PRIMARY KEY,               -- hash of the cookie value
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT    NOT NULL,
    expires_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS login_attempts (
    email       TEXT    NOT NULL,                  -- failed logins only
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id),          -- who owns this expense
    amount      INTEGER NOT NULL CHECK (amount > 0),   -- stored in paise
    category    TEXT    NOT NULL REFERENCES categories(name),
    note        TEXT    NOT NULL DEFAULT '',
    spent_on    TEXT    NOT NULL,                      -- YYYY-MM-DD
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    is_deleted  INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1))
);

CREATE TABLE IF NOT EXISTS ai_usage (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id),
    provider       TEXT    NOT NULL,                   -- 'claude' or 'ollama'
    input_tokens   INTEGER NOT NULL,
    output_tokens  INTEGER NOT NULL,
    cost_micro_usd INTEGER NOT NULL,                   -- millionths of a dollar (exact integers)
    created_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id),          -- who made this change
    expense_id  INTEGER NOT NULL REFERENCES expenses(id),
    action      TEXT    NOT NULL CHECK (action IN ('add', 'edit', 'delete', 'undo')),
    old_value   TEXT,                                  -- JSON or NULL
    new_value   TEXT,                                  -- JSON or NULL
    undoes_id   INTEGER REFERENCES history(id),        -- set only on 'undo' rows
    created_at  TEXT    NOT NULL
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_expenses_user_day ON expenses(user_id, spent_on);
CREATE INDEX IF NOT EXISTS idx_history_user ON history(user_id);
CREATE INDEX IF NOT EXISTS idx_history_expense ON history(expense_id);
CREATE INDEX IF NOT EXISTS idx_login_attempts ON login_attempts(email, created_at);
"""


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a connection with dict-like rows and foreign keys switched on."""
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _add_column_if_missing(conn, table: str, column: str, definition: str) -> None:
    """Small migration: databases created before Step 6.3 have no user_id column."""
    columns = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(conn: sqlite3.Connection) -> None:
    """Create tables (if missing), run migrations, seed the default categories."""
    conn.executescript(SCHEMA)
    _add_column_if_missing(conn, "expenses", "user_id", "INTEGER REFERENCES users(id)")
    _add_column_if_missing(conn, "history", "user_id", "INTEGER REFERENCES users(id)")
    conn.executescript(INDEXES)
    conn.executemany(
        "INSERT OR IGNORE INTO categories (name) VALUES (?)",
        [(c,) for c in DEFAULT_CATEGORIES],
    )
    conn.commit()


def get_db():
    """FastAPI dependency: one connection per request, closed afterwards."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()
