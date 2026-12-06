"""Chat with the agent in the terminal. Changes need your confirmation."""
from app.agent import confirm_action, run_agent
from app.db import get_connection, init_db

conn = get_connection()
init_db(conn)
print("Add, fix or ask about your spending. Type 'quit' to stop.")
while True:
    text = input("\nYou: ").strip()
    if text.lower() in {"quit", "exit", ""}:
        break
    out = run_agent(conn, text, verbose=True)
    print("Agent:", out["reply"])

    if out["pending"]:
        print("  " + out["pending"]["summary"])
        if input("  Confirm? (y/n): ").strip().lower() == "y":
            done = confirm_action(conn, out["pending"])
            print(f"  ✓ Saved. (change #{done['history_id']} — can be undone)")
        else:
            print("  Cancelled. Nothing was changed.")
conn.close()