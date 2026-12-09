"""Settings read from backend/.env (one place for all of them)."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

# Sign-up needs this code (share it privately with family & friends). Empty = sign-up closed.
INVITE_CODE = os.getenv("INVITE_CODE", "")

# Send the login cookie only over HTTPS. Set COOKIE_SECURE=false only for plain-http local testing.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() != "false"

# The one account that may see the AI credit card in the app
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()

# Credit tracker: what you put into the Claude Console, and when to pause the AI
CREDIT_START_USD = float(os.getenv("CREDIT_START_USD", "0"))
CREDIT_PAUSE_BELOW_USD = float(os.getenv("CREDIT_PAUSE_BELOW_USD", "0.50"))

# Claude Haiku price in USD per million tokens (prompts up to 100k tokens)
CLAUDE_INPUT_USD_PER_MTOK = float(os.getenv("CLAUDE_INPUT_USD_PER_MTOK", "0.10"))
CLAUDE_OUTPUT_USD_PER_MTOK = float(os.getenv("CLAUDE_OUTPUT_USD_PER_MTOK", "0.50"))
