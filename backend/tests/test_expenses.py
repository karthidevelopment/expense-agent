import pytest

from app.db import get_connection, init_db
from app import expenses as ex


@pytest.fixture
def conn(tmp_path):
    """A fresh, empty database for every test."""
    c = get_connection(tmp_path / "test.db")
    init_db(c)
    yield c
    c.close()


def test_add_then_list(conn):
    e = ex.add_expense(conn, 450, "food", "Swiggy dinner", "2026-12-23")
    assert e["amount"] == 450.0
    assert e["category"] == "Food"          # spelling normalised
    assert ex.list_expenses(conn, month="2026-12") == [e]


def test_amount_stored_in_paise(conn):
    e = ex.add_expense(conn, 450.50, "Food", spent_on="2026-12-23")
    raw = conn.execute("SELECT amount FROM expenses WHERE id = ?", (e["id"],)).fetchone()
    assert raw["amount"] == 45050
    assert e["amount"] == 450.5


def test_edit_changes_amount_and_logs_history(conn):
    e = ex.add_expense(conn, 820, "Food", "Zomato", "2026-12-18")
    edited = ex.edit_expense(conn, e["id"], amount=280)
    assert edited["amount"] == 280.0
    last = ex.get_history(conn)[0]
    assert last["action"] == "edit"
    assert last["old_value"]["amount"] == 82000
    assert last["new_value"]["amount"] == 28000


def test_delete_is_soft(conn):
    e = ex.add_expense(conn, 1860, "Groceries", "BigBasket", "2026-12-21")
    ex.delete_expense(conn, e["id"])
    assert ex.list_expenses(conn) == []
    row = conn.execute("SELECT is_deleted FROM expenses WHERE id = ?", (e["id"],)).fetchone()
    assert row["is_deleted"] == 1          # row still exists


def test_undo_delete_restores(conn):
    e = ex.add_expense(conn, 1860, "Groceries", "BigBasket", "2026-12-21")
    ex.delete_expense(conn, e["id"])
    delete_change = ex.get_history(conn)[0]["id"]
    ex.undo(conn, delete_change)
    assert [x["id"] for x in ex.list_expenses(conn)] == [e["id"]]


def test_undo_edit_restores_old_amount(conn):
    e = ex.add_expense(conn, 820, "Food", "Zomato", "2026-12-18")
    ex.edit_expense(conn, e["id"], amount=280)
    edit_change = ex.get_history(conn)[0]["id"]
    restored = ex.undo(conn, edit_change)
    assert restored["amount"] == 820.0


def test_undo_add_hides_expense(conn):
    ex.add_expense(conn, 230, "Transport", "Uber", "2026-12-23")
    add_change = ex.get_history(conn)[0]["id"]
    ex.undo(conn, add_change)
    assert ex.list_expenses(conn) == []


def test_cannot_undo_twice(conn):
    e = ex.add_expense(conn, 820, "Food", "Zomato", "2026-12-18")
    ex.edit_expense(conn, e["id"], amount=280)
    edit_change = ex.get_history(conn)[0]["id"]
    ex.undo(conn, edit_change)
    with pytest.raises(ValueError, match="already undone"):
        ex.undo(conn, edit_change)


def test_cannot_undo_older_change_over_newer_one(conn):
    e = ex.add_expense(conn, 820, "Food", "Zomato", "2026-12-18")
    ex.edit_expense(conn, e["id"], amount=280)
    first_edit = ex.get_history(conn)[0]["id"]
    ex.edit_expense(conn, e["id"], note="Zomato lunch")
    with pytest.raises(ValueError, match="most recent"):
        ex.undo(conn, first_edit)


def test_total_by_category_ignores_deleted_and_other_months(conn):
    ex.add_expense(conn, 450, "Food", "Swiggy", "2026-12-23")
    ex.add_expense(conn, 620, "Food", "Zomato", "2026-12-22")
    ex.add_expense(conn, 230, "Transport", "Uber", "2026-12-23")
    gone = ex.add_expense(conn, 999, "Food", "mistake", "2026-12-20")
    ex.delete_expense(conn, gone["id"])
    ex.add_expense(conn, 500, "Food", "November", "2026-11-30")
    assert ex.total_by_category(conn, "2026-12") == {"Food": 1070.0, "Transport": 230.0}


def test_find_by_text_and_date(conn):
    ex.add_expense(conn, 820, "Food", "Zomato dinner", "2026-12-18")
    ex.add_expense(conn, 450, "Food", "Swiggy", "2026-12-18")
    found = ex.find_expenses(conn, text="zomato", spent_on="2026-12-18")
    assert len(found) == 1 and found[0]["note"] == "Zomato dinner"


@pytest.mark.parametrize("amount", [-10, 0, "abc"])
def test_bad_amount_rejected(conn, amount):
    with pytest.raises(ValueError):
        ex.add_expense(conn, amount, "Food")


def test_bad_category_and_date_rejected(conn):
    with pytest.raises(ValueError, match="Unknown category"):
        ex.add_expense(conn, 100, "Pets")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        ex.add_expense(conn, 100, "Food", spent_on="23/12/2026")


def test_edit_missing_or_deleted_expense(conn):
    with pytest.raises(ValueError, match="No expense"):
        ex.edit_expense(conn, 999, amount=10)
    e = ex.add_expense(conn, 100, "Food")
    ex.delete_expense(conn, e["id"])
    with pytest.raises(ValueError, match="deleted"):
        ex.edit_expense(conn, e["id"], amount=10)