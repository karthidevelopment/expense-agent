from datetime import date

import pytest

from app.fast_path import try_fast_path

TODAY = date(2026, 12, 6)


@pytest.mark.parametrize("text, amount, category, note, day", [
    ("spent 450 on swiggy today", 450.0, "Food", "Swiggy", "2026-12-06"),
    ("uber 230", 230.0, "Transport", "Uber", "2026-12-06"),
    ("paid ₹1250 for netflix", 1250.0, "Subscriptions", "Netflix", "2026-12-06"),
    ("zomato 380 yesterday", 380.0, "Food", "Zomato", "2026-12-05"),
    ("Rs. 99.50 milk", 99.5, "Groceries", "Milk", "2026-12-06"),
])
def test_simple_messages_are_handled(text, amount, category, note, day):
    assert try_fast_path(text, TODAY) == {
        "amount": amount, "category": category, "note": note, "spent_on": day,
    }


@pytest.mark.parametrize("text", [
    "the swiggy today was actually 380",      # a fix, not a new expense
    "how much did I spend on food?",          # a question
    "delete the uber from today",             # a delete
    "spent 500 on a gift",                    # unknown shop
    "swiggy 200 and uber 100",                # two amounts
    "spent on swiggy",                        # no amount
])
def test_everything_else_goes_to_the_ai(text):
    assert try_fast_path(text, TODAY) is None