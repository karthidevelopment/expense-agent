"""Fast path: handle simple 'spent X on Y' messages with plain rules, no AI call.

Anything that isn't clearly simple returns None, and the AI handles it instead.
"""
import re
from datetime import date, timedelta

# known shops/apps -> category (extend this list as you use the app)
KEYWORDS = {
    "swiggy": "Food", "zomato": "Food", "restaurant": "Food", "lunch": "Food",
    "dinner": "Food", "breakfast": "Food", "tea": "Food", "coffee": "Food",
    "bigbasket": "Groceries", "blinkit": "Groceries", "zepto": "Groceries",
    "vegetables": "Groceries", "fruits": "Groceries", "milk": "Groceries",
    "uber": "Transport", "ola": "Transport", "rapido": "Transport", "auto": "Transport",
    "metro": "Transport", "bus": "Transport", "petrol": "Transport", "fuel": "Transport",
    "amazon": "Shopping", "flipkart": "Shopping", "myntra": "Shopping",
    "electricity": "Utilities", "recharge": "Utilities", "wifi": "Utilities", "gas": "Utilities",
    "netflix": "Subscriptions", "spotify": "Subscriptions", "hotstar": "Subscriptions",
    "prime": "Subscriptions", "youtube": "Subscriptions",
}

# words that mean "this is NOT a simple new expense" -> let the AI decide
NOT_SIMPLE = {
    "was", "actually", "wrong", "change", "edit", "fix", "delete", "remove", "undo",
    "how", "what", "when", "which", "show", "list", "total", "much", "did", "not",
}

AMOUNT = re.compile(r"(?:₹|rs\.?\s*)?(\d+(?:\.\d{1,2})?)")


def try_fast_path(text: str, today: date | None = None) -> dict | None:
    today = today or date.today()
    clean = text.lower().strip()
    words = set(re.findall(r"[a-z]+", clean))

    if "?" in clean or words & NOT_SIMPLE:
        return None
    amounts = AMOUNT.findall(clean)
    if len(amounts) != 1:                 # no amount, or several -> not simple
        return None
    found = [w for w in words if w in KEYWORDS]
    if len(found) != 1:                   # unknown shop, or two shops -> not simple
        return None

    keyword = found[0]
    spent_on = today - timedelta(days=1) if "yesterday" in words else today
    return {
        "amount": float(amounts[0]),
        "category": KEYWORDS[keyword],
        "note": keyword.capitalize(),
        "spent_on": spent_on.isoformat(),
    }