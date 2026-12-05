"""Chat with the agent in the terminal. Uses your real expenses.db (read-only tools)."""
from app.agent import run_agent
from app.db import get_connection, init_db

conn = get_connection()
init_db(conn)
print("Ask about your spending. Type 'quit' to stop.")
while True:
    text = input("\nYou: ").strip()
    if text.lower() in {"quit", "exit", ""}:
        break
    print("Agent:", run_agent(conn, text, verbose=True))
conn.close()