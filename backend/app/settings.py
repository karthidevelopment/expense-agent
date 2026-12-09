"""Settings read from backend/.env (one place for all of them)."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

# Sign-up needs this code (share it privately with family & friends). Empty = sign-up closed.
INVITE_CODE = os.getenv("INVITE_CODE", "")

# Send the login cookie only over HTTPS. Set COOKIE_SECURE=false only for plain-http local testing.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() != "false"