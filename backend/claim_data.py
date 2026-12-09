"""One-time script: give your existing expenses (from before accounts existed) to your account.

Run from the backend folder:   python claim_data.py you@example.com
"""
import sys

from app.db import get_connection, init_db

if len(sys.argv) != 2:
    sys.exit("Usage: python claim_data.py you@example.com")

conn = get_connection()
init_db(conn)                                   # makes sure the user_id columns exist
email = sys.argv[1].strip().lower()
user = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
if user is None:
    sys.exit(f"No account for {email}. Sign up first.")

with conn:
    e = conn.execute("UPDATE expenses SET user_id = ? WHERE user_id IS NULL", (user["id"],)).rowcount
    h = conn.execute("UPDATE history SET user_id = ? WHERE user_id IS NULL", (user["id"],)).rowcount
print(f"Done: {e} expenses and {h} history rows now belong to {email} (user #{user['id']}).")
