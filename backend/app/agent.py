"""The agent loop: the model decides which tool to call, our code runs it.

Step 4.2: read-only tools. The model can look things up, but cannot change data yet.
"""
import json
import re
from datetime import date

from ollama import chat

from app import expenses as ex

MODEL = "qwen3:4b"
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
        "Answer briefly."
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


def run_agent(conn, user_message: str, chat_fn=chat, verbose: bool = False) -> str:
    """Loop: ask the model -> run any tools it asks for -> give it the results -> repeat."""
    messages = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": user_message},
    ]
    for _ in range(MAX_STEPS):
        response = chat_fn(model=MODEL, messages=messages, tools=TOOLS, think=False)
        msg = response.message

        if not msg.tool_calls:                       # no tool needed -> final answer
            return strip_thinking(msg.content or "")

        messages.append(msg)                         # remember what the model asked for
        for call in msg.tool_calls:
            name, args = call.function.name, dict(call.function.arguments)
            result = run_tool(conn, name, args)
            if verbose:
                print(f"  [tool] {name}({args}) -> {result[:120]}")
            messages.append({"role": "tool", "tool_name": name, "content": result})

    return "Sorry, I couldn't finish that. Please try asking in a simpler way."