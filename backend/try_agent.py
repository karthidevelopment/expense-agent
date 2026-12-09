"""Chat with the agent in the terminal as one of the accounts. Changes need your confirmation.

Run from the backend folder:   python try_agent.py you@example.com
"""
import sys

from app.agent import confirm_action, run_agent
from app.db import get_connection, init_db

if len(sys.argv) != 2:
    sys.exit("Usage: python try_agent.py you@example.com")

conn = get_connection()
init_db(conn)
user = conn.execute("SELECT id FROM users WHERE email = ?", (sys.argv[1].strip().lower(),)).fetchone()
if user is None:
    sys.exit("No account with that email.")
uid = user["id"]

print("Add, fix or ask about your spending. Type 'quit' to stop.")
while True:
    text = input("\nYou: ").strip()
    if text.lower() in {"quit", "exit", ""}:
        break
    out = run_agent(conn, uid, text, verbose=True)
    print("Agent:", out["reply"])

    if out["pending"]:
        print("  " + out["pending"]["summary"])
        if input("  Confirm? (y/n): ").strip().lower() == "y":
            done = confirm_action(conn, uid, out["pending"])
            print(f"  ✓ Saved. (change #{done['history_id']} — can be undone)")
        else:
            print("  Cancelled. Nothing was changed.")
conn.close()
