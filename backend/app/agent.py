"""The agent loop: the model decides which tool to call, our code runs it.

Read tools run straight away. Write tools (add/edit/delete) are NOT run:
the agent stops and returns a "pending action" that the user must confirm.

Every function gets the logged-in user's id from the server. The model never sees
or chooses a user id, so it can only ever work on that user's own expenses.
"""
import json
import re
from datetime import date

from app import expenses as ex
from app import usage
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

TOOL_FUNCTIONS = {
    "total_by_category": ex.total_by_category,
    "list_expenses": ex.list_expenses,
    "find_expenses": ex.find_expenses,
}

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

# The argument names each tool accepts, taken from the tool descriptions above
ALLOWED_ARGS = {t["function"]["name"]: set(t["function"]["parameters"]["properties"]) for t in ALL_TOOLS}


def clean_args(name: str, args: dict) -> dict:
    """Keep only the arguments this tool is supposed to have. If the model (or a
    browser) sends extra ones — like "user_id" — they are dropped, never used."""
    allowed = ALLOWED_ARGS.get(name, set())
    return {k: v for k, v in (args or {}).items() if k in allowed}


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


def run_tool(conn, user_id: int, name: str, args: dict) -> str:
    """Run one read tool for this user and return its result as text for the model.
    Errors are returned too, so the model can read them and correct itself."""
    func = TOOL_FUNCTIONS.get(name)
    if func is None:
        return json.dumps({"error": f"Unknown tool {name!r}"})
    try:
        return json.dumps(func(conn, user_id, **clean_args(name, args)))     # user_id from the session, not the model
    except (ValueError, TypeError) as err:
        return json.dumps({"error": str(err)})


def _rupees(amount) -> str:
    return f"₹{float(amount):,.2f}".replace(".00", "")


def describe_action(conn, user_id: int, name: str, args: dict) -> str:
    """Check a write action BEFORE asking the user, and describe it in plain words.
    Raises ValueError if the action is invalid (the model then gets the error and can retry)."""
    args = clean_args(name, args)
    if name == "add_expense":
        ex._to_paise(args.get("amount"))
        category = ex._check_category(conn, args.get("category", ""))
        day = ex._check_date(args["spent_on"]) if args.get("spent_on") else date.today().isoformat()
        note = f" · {args['note']}" if args.get("note") else ""
        return f"Add {_rupees(args['amount'])} · {category}{note} · {day}"

    if name in {"edit_expense", "delete_expense"}:
        row = ex._get_row(conn, user_id, int(args.get("expense_id", 0)))   # only this user's rows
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


def run_agent(conn, user_id: int, user_message: str, chat_fn=None, verbose: bool = False) -> dict:
    """Loop: ask the model -> run read tools -> give it the results -> repeat.
    Returns {"reply": text, "pending": None} or, for a write tool,
    {"reply": text, "pending": {"tool": name, "args": args, "summary": text}}."""
    # 1. Simple "spent X on Y"? Answer instantly with rules, no AI call.
    args = try_fast_path(user_message)
    if args:
        try:
            summary = describe_action(conn, user_id, "add_expense", args)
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
    if session.provider == "claude" and usage.is_paused(conn):
        return {
            "reply": "The AI is paused because the credit is low. Simple entries like "
                     "'spent 120 on tea' still work.",
            "pending": None,
        }
    try:
        return _agent_loop(conn, user_id, session, verbose)
    finally:
        # count this conversation for the credit tracker (all users share one Claude account);
        # a Claude call that failed before answering used no tokens, so it isn't counted
        if session.provider != "claude" or session.input_tokens:
            usage.record(conn, user_id, session.provider, session.input_tokens, session.output_tokens)


def _agent_loop(conn, user_id: int, session, verbose: bool) -> dict:
    for _ in range(MAX_STEPS):
        text, calls = session.next()
        if not calls:                                # no tool needed -> final answer
            return {"reply": strip_thinking(text), "pending": None}

        results = []
        for call in calls:
            if call.name in WRITE_TOOL_NAMES:
                try:
                    summary = describe_action(conn, user_id, call.name, call.args)
                except (ValueError, TypeError, KeyError) as err:
                    result = json.dumps({"error": str(err)})       # let the model fix it
                else:
                    if verbose:
                        print(f"  [pending] {call.name}({call.args})")
                    return {
                        "reply": "Please confirm:",
                        "pending": {"tool": call.name, "args": clean_args(call.name, call.args), "summary": summary},
                    }
            else:
                result = run_tool(conn, user_id, call.name, call.args)

            if verbose:
                print(f"  [tool] {call.name}({call.args}) -> {result[:120]}")
            results.append((call, result))
        session.add_results(results)

    return {"reply": "Sorry, I couldn't finish that. Please try asking in a simpler way.", "pending": None}


def confirm_action(conn, user_id: int, pending: dict) -> dict:
    """Run a write action the user confirmed. Returns the result and the history id for undo."""
    name = pending["tool"]
    args = clean_args(name, pending["args"])
    if name == "add_expense":
        result = ex.add_expense(conn, user_id, **args)
    elif name == "edit_expense":
        result = ex.edit_expense(conn, user_id, int(args.pop("expense_id")), **args)
    elif name == "delete_expense":
        result = ex.delete_expense(conn, user_id, int(args["expense_id"]))
    else:
        raise ValueError(f"Unknown tool {name!r}")
    history_id = ex.get_history(conn, user_id, limit=1)[0]["id"]
    return {"result": result, "history_id": history_id}
