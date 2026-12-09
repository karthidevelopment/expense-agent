"""Expense functions. These become the agent's tools.

Every function takes the connection and the **user_id** first. Every query filters
by user_id, so one user can never see or change another user's data — not even by
guessing an id. Someone else's expense looks exactly like one that doesn't exist.
"""
import json
import sqlite3
from datetime import date, datetime

EDITABLE_FIELDS = {"amount", "category", "note", "spent_on"}


class NotFoundError(ValueError):
    """Raised when an expense or change id does not exist (for this user)."""


# ---------- small helpers ----------

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _to_paise(amount) -> int:
    try:
        paise = int(round(float(amount) * 100))
    except (TypeError, ValueError):
        raise ValueError(f"Amount must be a number, got {amount!r}")
    if paise <= 0:
        raise ValueError("Amount must be greater than zero")
    return paise


def _check_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise ValueError(f"Date must be YYYY-MM-DD, got {value!r}")


def _check_month(value: str) -> str:
    try:
        datetime.strptime(value, "%Y-%m")
    except (TypeError, ValueError):
        raise ValueError(f"Month must be YYYY-MM, got {value!r}")
    return value


def _check_category(conn: sqlite3.Connection, category: str) -> str:
    row = conn.execute(
        "SELECT name FROM categories WHERE lower(name) = lower(?)", (category,)
    ).fetchone()
    if row is None:
        names = [r["name"] for r in conn.execute("SELECT name FROM categories ORDER BY name")]
        raise ValueError(f"Unknown category {category!r}. Use one of: {', '.join(names)}")
    return row["name"]  # 'food' -> 'Food'


def _snapshot(row: sqlite3.Row) -> dict:
    """Stored values of an expense, for history (amount stays in paise)."""
    return {k: row[k] for k in ("amount", "category", "note", "spent_on", "is_deleted")}


def _to_public(row: sqlite3.Row) -> dict:
    """What callers see: amount in rupees, no internal fields."""
    return {
        "id": row["id"],
        "amount": row["amount"] / 100,
        "category": row["category"],
        "note": row["note"],
        "spent_on": row["spent_on"],
    }


def _get_row(conn: sqlite3.Connection, user_id: int, expense_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id)
    ).fetchone()
    if row is None:                 # doesn't exist OR belongs to someone else: same answer
        raise NotFoundError(f"No expense with id {expense_id}")
    return row


def _log(conn, user_id, expense_id, action, old, new, undoes_id=None) -> int:
    cur = conn.execute(
        "INSERT INTO history (user_id, expense_id, action, old_value, new_value, undoes_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            expense_id,
            action,
            json.dumps(old) if old is not None else None,
            json.dumps(new) if new is not None else None,
            undoes_id,
            _now(),
        ),
    )
    return cur.lastrowid


# ---------- the tools ----------

def add_expense(conn, user_id, amount, category, note="", spent_on=None) -> dict:
    paise = _to_paise(amount)
    category = _check_category(conn, category)
    spent_on = _check_date(spent_on) if spent_on else date.today().isoformat()
    now = _now()
    with conn:  # one transaction: both rows are saved, or neither
        cur = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, note, spent_on, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, paise, category, note.strip(), spent_on, now, now),
        )
        row = _get_row(conn, user_id, cur.lastrowid)
        _log(conn, user_id, row["id"], "add", None, _snapshot(row))
    return _to_public(row)


def list_expenses(conn, user_id, month=None, category=None) -> list[dict]:
    sql = "SELECT * FROM expenses WHERE user_id = ? AND is_deleted = 0"
    params: list = [user_id]
    if month:
        sql += " AND substr(spent_on, 1, 7) = ?"
        params.append(_check_month(month))
    if category:
        sql += " AND category = ?"
        params.append(_check_category(conn, category))
    sql += " ORDER BY spent_on DESC, id DESC"
    return [_to_public(r) for r in conn.execute(sql, params)]


def find_expenses(conn, user_id, text=None, spent_on=None, category=None) -> list[dict]:
    sql = "SELECT * FROM expenses WHERE user_id = ? AND is_deleted = 0"
    params: list = [user_id]
    if text:
        sql += " AND note LIKE ?"
        params.append(f"%{text.strip()}%")
    if spent_on:
        sql += " AND spent_on = ?"
        params.append(_check_date(spent_on))
    if category:
        sql += " AND category = ?"
        params.append(_check_category(conn, category))
    sql += " ORDER BY spent_on DESC, id DESC"
    return [_to_public(r) for r in conn.execute(sql, params)]


def edit_expense(conn, user_id, expense_id, **changes) -> dict:
    unknown = set(changes) - EDITABLE_FIELDS
    if unknown:
        raise ValueError(f"Cannot edit: {', '.join(sorted(unknown))}")
    if not changes:
        raise ValueError("Nothing to change")

    row = _get_row(conn, user_id, expense_id)
    if row["is_deleted"]:
        raise ValueError(f"Expense {expense_id} is deleted")

    clean = {}
    if "amount" in changes:
        clean["amount"] = _to_paise(changes["amount"])
    if "category" in changes:
        clean["category"] = _check_category(conn, changes["category"])
    if "note" in changes:
        clean["note"] = str(changes["note"]).strip()
    if "spent_on" in changes:
        clean["spent_on"] = _check_date(changes["spent_on"])

    old = _snapshot(row)
    sets = ", ".join(f"{k} = ?" for k in clean)  # keys come from EDITABLE_FIELDS only
    with conn:
        conn.execute(
            f"UPDATE expenses SET {sets}, updated_at = ? WHERE id = ? AND user_id = ?",
            (*clean.values(), _now(), expense_id, user_id),
        )
        new_row = _get_row(conn, user_id, expense_id)
        _log(conn, user_id, expense_id, "edit", old, _snapshot(new_row))
    return _to_public(new_row)


def delete_expense(conn, user_id, expense_id) -> dict:
    row = _get_row(conn, user_id, expense_id)
    if row["is_deleted"]:
        raise ValueError(f"Expense {expense_id} is already deleted")
    old = _snapshot(row)
    with conn:
        conn.execute(
            "UPDATE expenses SET is_deleted = 1, updated_at = ? WHERE id = ? AND user_id = ?",
            (_now(), expense_id, user_id),
        )
        new_row = _get_row(conn, user_id, expense_id)
        _log(conn, user_id, expense_id, "delete", old, _snapshot(new_row))
    return _to_public(row)


def undo(conn, user_id, history_id) -> dict:
    """Reverse one change. Only the latest change of an expense can be undone,
    so an old undo can never overwrite newer edits."""
    h = conn.execute(
        "SELECT * FROM history WHERE id = ? AND user_id = ?", (history_id, user_id)
    ).fetchone()
    if h is None:
        raise NotFoundError(f"No change with id {history_id}")
    if h["action"] == "undo":
        raise ValueError("An undo cannot be undone; make a new edit instead")
    if conn.execute("SELECT 1 FROM history WHERE undoes_id = ?", (history_id,)).fetchone():
        raise ValueError(f"Change {history_id} was already undone")

    latest = conn.execute(
        "SELECT id FROM history WHERE expense_id = ? AND action != 'undo' "
        "AND id NOT IN (SELECT undoes_id FROM history WHERE undoes_id IS NOT NULL) "
        "ORDER BY id DESC LIMIT 1",
        (h["expense_id"],),
    ).fetchone()
    if latest["id"] != history_id:
        raise ValueError("Only the most recent change to this expense can be undone")

    row = _get_row(conn, user_id, h["expense_id"])
    before = _snapshot(row)
    if h["action"] == "add":
        target = {**before, "is_deleted": 1}           # undo add -> hide it
    else:
        target = json.loads(h["old_value"])            # undo edit/delete -> old values

    with conn:
        conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, note = ?, spent_on = ?, "
            "is_deleted = ?, updated_at = ? WHERE id = ? AND user_id = ?",
            (target["amount"], target["category"], target["note"], target["spent_on"],
             target["is_deleted"], _now(), h["expense_id"], user_id),
        )
        new_row = _get_row(conn, user_id, h["expense_id"])
        _log(conn, user_id, h["expense_id"], "undo", before, _snapshot(new_row), undoes_id=history_id)
    return {**_to_public(new_row), "is_deleted": bool(new_row["is_deleted"])}


def total_by_category(conn, user_id, month) -> dict[str, float]:
    rows = conn.execute(
        "SELECT category, SUM(amount) AS total FROM expenses "
        "WHERE user_id = ? AND is_deleted = 0 AND substr(spent_on, 1, 7) = ? "
        "GROUP BY category ORDER BY total DESC",
        (user_id, _check_month(month)),
    )
    return {r["category"]: r["total"] / 100 for r in rows}


def get_history(conn, user_id, limit=50) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM history WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
    )
    return [
        {
            "id": r["id"],
            "expense_id": r["expense_id"],
            "action": r["action"],
            "old_value": json.loads(r["old_value"]) if r["old_value"] else None,
            "new_value": json.loads(r["new_value"]) if r["new_value"] else None,
            "undoes_id": r["undoes_id"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
