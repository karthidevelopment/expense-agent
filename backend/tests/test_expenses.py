import pytest

from app import expenses as ex


def test_add_then_list(conn, uid):
    e = ex.add_expense(conn, uid, 450, "food", "Swiggy dinner", "2026-12-23")
    assert e["amount"] == 450.0
    assert e["category"] == "Food"          # spelling normalised
    assert ex.list_expenses(conn, uid, month="2026-12") == [e]


def test_amount_stored_in_paise(conn, uid):
    e = ex.add_expense(conn, uid, 450.50, "Food", spent_on="2026-12-23")
    raw = conn.execute("SELECT amount FROM expenses WHERE id = ?", (e["id"],)).fetchone()
    assert raw["amount"] == 45050
    assert e["amount"] == 450.5


def test_edit_changes_amount_and_logs_history(conn, uid):
    e = ex.add_expense(conn, uid, 820, "Food", "Zomato", "2026-12-18")
    edited = ex.edit_expense(conn, uid, e["id"], amount=280)
    assert edited["amount"] == 280.0
    last = ex.get_history(conn, uid)[0]
    assert last["action"] == "edit"
    assert last["old_value"]["amount"] == 82000
    assert last["new_value"]["amount"] == 28000


def test_delete_is_soft(conn, uid):
    e = ex.add_expense(conn, uid, 1860, "Groceries", "BigBasket", "2026-12-21")
    ex.delete_expense(conn, uid, e["id"])
    assert ex.list_expenses(conn, uid) == []
    row = conn.execute("SELECT is_deleted FROM expenses WHERE id = ?", (e["id"],)).fetchone()
    assert row["is_deleted"] == 1          # row still exists


def test_undo_delete_restores(conn, uid):
    e = ex.add_expense(conn, uid, 1860, "Groceries", "BigBasket", "2026-12-21")
    ex.delete_expense(conn, uid, e["id"])
    delete_change = ex.get_history(conn, uid)[0]["id"]
    ex.undo(conn, uid, delete_change)
    assert [x["id"] for x in ex.list_expenses(conn, uid)] == [e["id"]]


def test_undo_edit_restores_old_amount(conn, uid):
    e = ex.add_expense(conn, uid, 820, "Food", "Zomato", "2026-12-18")
    ex.edit_expense(conn, uid, e["id"], amount=280)
    edit_change = ex.get_history(conn, uid)[0]["id"]
    restored = ex.undo(conn, uid, edit_change)
    assert restored["amount"] == 820.0


def test_undo_add_hides_expense(conn, uid):
    e = ex.add_expense(conn, uid, 230, "Transport", "Uber", "2026-12-23")
    add_change = ex.get_history(conn, uid)[0]["id"]
    ex.undo(conn, uid, add_change)
    assert ex.list_expenses(conn, uid) == []


def test_cannot_undo_twice(conn, uid):
    e = ex.add_expense(conn, uid, 820, "Food", "Zomato", "2026-12-18")
    ex.edit_expense(conn, uid, e["id"], amount=280)
    edit_change = ex.get_history(conn, uid)[0]["id"]
    ex.undo(conn, uid, edit_change)
    with pytest.raises(ValueError, match="already undone"):
        ex.undo(conn, uid, edit_change)


def test_cannot_undo_older_change_over_newer_one(conn, uid):
    e = ex.add_expense(conn, uid, 820, "Food", "Zomato", "2026-12-18")
    ex.edit_expense(conn, uid, e["id"], amount=280)
    first_edit = ex.get_history(conn, uid)[0]["id"]
    ex.edit_expense(conn, uid, e["id"], note="Zomato lunch")
    with pytest.raises(ValueError, match="most recent"):
        ex.undo(conn, uid, first_edit)


def test_total_by_category_ignores_deleted_and_other_months(conn, uid):
    ex.add_expense(conn, uid, 450, "Food", "Swiggy", "2026-12-23")
    ex.add_expense(conn, uid, 620, "Food", "Zomato", "2026-12-22")
    ex.add_expense(conn, uid, 230, "Transport", "Uber", "2026-12-23")
    gone = ex.add_expense(conn, uid, 999, "Food", "mistake", "2026-12-20")
    ex.delete_expense(conn, uid, gone["id"])
    ex.add_expense(conn, uid, 500, "Food", "November", "2026-11-30")
    assert ex.total_by_category(conn, uid, "2026-12") == {"Food": 1070.0, "Transport": 230.0}


def test_find_by_text_and_date(conn, uid):
    ex.add_expense(conn, uid, 820, "Food", "Zomato dinner", "2026-12-18")
    ex.add_expense(conn, uid, 450, "Food", "Swiggy", "2026-12-18")
    found = ex.find_expenses(conn, uid, text="zomato", spent_on="2026-12-18")
    assert len(found) == 1 and found[0]["note"] == "Zomato dinner"


@pytest.mark.parametrize("amount", [-10, 0, "abc"])
def test_bad_amount_rejected(conn, uid, amount):
    with pytest.raises(ValueError):
        ex.add_expense(conn, uid, amount, "Food")


def test_bad_category_and_date_rejected(conn, uid):
    with pytest.raises(ValueError, match="Unknown category"):
        ex.add_expense(conn, uid, 100, "Pets")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        ex.add_expense(conn, uid, 100, "Food", spent_on="23/12/2026")


def test_edit_missing_or_deleted_expense(conn, uid):
    with pytest.raises(ValueError, match="No expense"):
        ex.edit_expense(conn, uid, 999, amount=10)
    e = ex.add_expense(conn, uid, 100, "Food")
    ex.delete_expense(conn, uid, e["id"])
    with pytest.raises(ValueError, match="deleted"):
        ex.edit_expense(conn, uid, e["id"], amount=10)
