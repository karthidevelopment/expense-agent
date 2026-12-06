"""The agent loop: the model decides which tool to call, our code runs it.

Step 4.2: read-only tools. The model can look things up, but cannot change data yet.
"""
import json
import re
from datetime import date
from app import expenses as ex
from app.fast_path import try_fast_path
from app.llm import make_session

MAX_STEPS = 5          # safety limit: stop if the model keeps calling tools

CATEGORIES = ["Food", "Groceries", "Transport", "Shopping", "Utilities", "Subscriptions", "Other"]

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "total_by_category",
            "description": "Total spending per category for one month. Use for 'how much did I spend' questions.",
            "parameters": {
                "type": "object",
                "properties": {"month": {"type": "string", "description": "Month as YYYY-MM"}},
                "required": ["month"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_expenses",
            "description": "List the expenses of one month, optionally for one category.",
            "parameters": {
                "type": "object",
                "properties": {
                    "month": {"type": "string", "description": "Month as YYYY-MM"},
                    "category": {"type": "string", "enum": CATEGORIES},
                },
                "required": ["month"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_expenses",
            "description": "Find specific expenses by text in the note and/or an exact date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Word to search in the note, e.g. 'zomato'"},
                    "spent_on": {"type": "string", "description": "Date as YYYY-MM-DD"},
                    "category": {"type": "string", "enum": CATEGORIES},
                },
            },
        },
    },
]

WRITE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "add_expense",
            "description": "Record a new expense. Groceries = vegetables, fruits, supermarket. "
                           "Food = restaurants, Swiggy, Zomato. Subscriptions = Netflix, Spotify, apps.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "number", "description": "Amount in rupees"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "note": {"type": "string", "description": "Short description, e.g. the shop or app"},
                    "spent_on": {"type": "string", "description": "Date as YYYY-MM-DD; leave out for today"},
                },
                "required": ["amount", "category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_expense",
            "description": "Change an existing expense. Call find_expenses FIRST to get its id. "
                           "Only include the fields that change.",
            "parameters": {
                "type": "object",
                "properties": {
                    "expense_id": {"type": "integer"},
                    "amount": {"type": "number"},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "note": {"type": "string"},
                    "spent_on": {"type": "string", "description": "YYYY-MM-DD"},
                },
                "required": ["expense_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_expense",
            "description": "Delete an expense (it can be undone). Call find_expenses FIRST to get its id.",
            "parameters": {
                "type": "object",
                "properties": {"expense_id": {"type": "integer"}},
                "required": ["expense_id"],
            },
        },
    },
]
WRITE_TOOL_NAMES = {"add_expense", "edit_expense", "delete_expense"}
ALL_TOOLS = TOOLS + WRITE_TOOLS

# tool name -> the real Python function (all take conn first)
TOOL_FUNCTIONS = {
    "total_by_category": ex.total_by_category,
    "list_expenses": ex.list_expenses,
    "find_expenses": ex.find_expenses,
}


def system_prompt() -> str:
    return (
        "You are a helpful assistant that tracks the user's expenses in Indian rupees (₹). "
        f"Today is {date.today().isoformat()}. "
        "Use the tools to look up real data. Never invent numbers. "
        "If a tool returns an error, read it, fix the arguments and call the tool again. "
        "Answer briefly in plain text."
    )


def strip_thinking(text: str) -> str:
    """Small models sometimes 'think out loud' even when asked not to. Remove it."""
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def run_tool(conn, name: str, args: dict) -> str:
    """Run one tool and return its result as text for the model.
    Errors are returned too, so the model can read them and correct itself."""
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return json.dumps({"error": f"Unknown tool {name!r}"})
    try:
        return json.dumps(func(conn, **args))
    except (ValueError, TypeError) as err:
        return json.dumps({"error": str(err)})


def _rupees(amount) -> str:
    return f"₹{float(amount):,.2f}".replace(".00", "")


def describe_action(conn, name: str, args: dict) -> str:
    """Check a write action BEFORE asking the user, and describe it in plain words.
    Raises ValueError if the action is invalid (the model then gets the error and can retry)."""
    if name == "add_expense":
        ex._to_paise(args.get("amount"))
        category = ex._check_category(conn, args.get("category", ""))
        day = ex._check_date(args["spent_on"]) if args.get("spent_on") else date.today().isoformat()
        note = f" · {args['note']}" if args.get("note") else ""
        return f"Add {_rupees(args['amount'])} · {category}{note} · {day}"

    if name in {"edit_expense", "delete_expense"}:
        row = ex._get_row(conn, int(args.get("expense_id", 0)))
        if row["is_deleted"]:
            raise ValueError(f"Expense {row['id']} is already deleted")
        current = f"{_rupees(row['amount'] / 100)} · {row['category']} · {row['note'] or '-'} · {row['spent_on']}"
        if name == "delete_expense":
            return f"Delete: {current}"
        changes = {k: v for k, v in args.items() if k != "expense_id"}
        if not changes:
            raise ValueError("Nothing to change")
        if "amount" in changes:
            ex._to_paise(changes["amount"])
        if "category" in changes:
            changes["category"] = ex._check_category(conn, changes["category"])
        if "spent_on" in changes:
            ex._check_date(changes["spent_on"])
        after = ", ".join(f"{k} → {v}" for k, v in changes.items())
        return f"Edit: {current}\n  Change: {after}"

    raise ValueError(f"Unknown tool {name!r}")


def run_agent(conn, user_message: str, chat_fn=None, verbose: bool = False) -> dict:
    """Loop: ask the model -> run read tools -> give it the results -> repeat.
    Returns {"reply": text, "pending": None} or, for a write tool,
    {"reply": text, "pending": {"tool": name, "args": args, "summary": text}}."""
    # 1. Simple "spent X on Y"? Answer instantly with rules, no AI call.
    args = try_fast_path(user_message)
    if args:
        try:
            summary = describe_action(conn, "add_expense", args)
        except ValueError:
            pass                                     # e.g. category missing in DB -> use the AI
        else:
            if verbose:
                print(f"  [fast path] add_expense({args})")
            return {
                "reply": "Please confirm:",
                "pending": {"tool": "add_expense", "args": args, "summary": summary},
            }

    # 2. Everything else: the AI agent loop (Claude or Ollama, see app/llm.py).
    session = make_session(system_prompt(), user_message, ALL_TOOLS, chat_fn=chat_fn)
    for _ in range(MAX_STEPS):
        text, calls = session.next()
        if not calls:                                # no tool needed -> final answer
            return {"reply": strip_thinking(text), "pending": None}

        results = []
        for call in calls:
            if call.name in WRITE_TOOL_NAMES:
                try:
                    summary = describe_action(conn, call.name, call.args)
                except (ValueError, TypeError, KeyError) as err:
                    result = json.dumps({"error": str(err)})       # let the model fix it
                else:
                    if verbose:
                        print(f"  [pending] {call.name}({call.args})")
                    return {
                        "reply": "Please confirm:",
                        "pending": {"tool": call.name, "args": call.args, "summary": summary},
                    }
            else:
                result = run_tool(conn, call.name, call.args)

            if verbose:
                print(f"  [tool] {call.name}({call.args}) -> {result[:120]}")
            results.append((call, result))
        session.add_results(results)

    return {"reply": "Sorry, I couldn't finish that. Please try asking in a simpler way.", "pending": None}

def confirm_action(conn, pending: dict) -> dict:
    """Run a write action the user confirmed. Returns the result and the history id for undo."""
    name, args = pending["tool"], dict(pending["args"])
    if name == "add_expense":
        result = ex.add_expense(conn, **args)
    elif name == "edit_expense":
        result = ex.edit_expense(conn, int(args.pop("expense_id")), **args)
    elif name == "delete_expense":
        result = ex.delete_expense(conn, int(args["expense_id"]))
    else:
        raise ValueError(f"Unknown tool {name!r}")
    history_id = ex.get_history(conn, limit=1)[0]["id"]
    return {"result": result, "history_id": history_id}