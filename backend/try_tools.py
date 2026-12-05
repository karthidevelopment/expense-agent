"""Experiment: let the model PREDICT a tool call. Nothing is saved."""
from datetime import date

from ollama import chat

MODEL = "qwen3:4b"

# Describe the tool in JSON Schema, so the model knows what it can call
add_expense_tool = {
    "type": "function",
    "function": {
        "name": "add_expense",
        "description": "Record a new expense the user spent money on.",
        "parameters": {
            "type": "object",
            "properties": {
                "amount": {"type": "number", "description": "Amount in rupees"},
                "category": {
                    "type": "string",
                    "enum": ["Food", "Groceries", "Transport", "Shopping",
                             "Utilities", "Subscriptions", "Other"],
                },
                "note": {"type": "string", "description": "Short description, e.g. the shop or app"},
                "spent_on": {"type": "string", "description": "Date as YYYY-MM-DD"},
            },
            "required": ["amount", "category"],
        },
    },
}

TESTS = [
    "spent 450 on swiggy yesterday",
    "paid 1250 for netflix on 3rd dec",
    "uber 230",
    "how much did I spend on food?",
    "bought vegetables and fruits for 680",
]

for text in TESTS:
    messages = [
        {"role": "system",
         "content": f"You help the user track expenses. Today is {date.today().isoformat()}."},
        {"role": "user", "content": text},
    ]
    response = chat(model=MODEL, messages=messages, tools=[add_expense_tool], think=False)

    print(f"\n> {text}")
    if response.message.tool_calls:
        for call in response.message.tool_calls:
            print("  Tool:", call.function.name, call.function.arguments)
    else:
        print("  Reply:", response.message.content)