"""AI credit tracker.

The Claude API has no "remaining credit" endpoint, so we add up the cost of every
Claude reply ourselves (tokens x price) and subtract it from the starting credit
set in .env. It's an estimate: the Claude Console's Billing page is the true figure.
"""
from datetime import datetime

from app import settings


def cost_micro_usd(provider: str, input_tokens: int, output_tokens: int) -> int:
    """Cost of one conversation, in millionths of a dollar. Local Ollama is free."""
    if provider != "claude":
        return 0
    return round(input_tokens * settings.CLAUDE_INPUT_USD_PER_MTOK
                 + output_tokens * settings.CLAUDE_OUTPUT_USD_PER_MTOK)


def record(conn, user_id: int, provider: str, input_tokens: int, output_tokens: int) -> None:
    """Save one AI conversation (one chat message that used the model)."""
    with conn:
        conn.execute(
            "INSERT INTO ai_usage (user_id, provider, input_tokens, output_tokens, cost_micro_usd, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, provider, input_tokens, output_tokens,
             cost_micro_usd(provider, input_tokens, output_tokens),
             datetime.now().isoformat(timespec="seconds")),
        )


def credit_status(conn) -> dict:
    """Spending across ALL users — the credit is shared, it's your Claude account."""
    spent = conn.execute("SELECT COALESCE(SUM(cost_micro_usd), 0) FROM ai_usage").fetchone()[0] / 1_000_000
    month = datetime.now().strftime("%Y-%m")
    m = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(cost_micro_usd), 0) AS cost FROM ai_usage "
        "WHERE substr(created_at, 1, 7) = ?", (month,),
    ).fetchone()
    remaining = settings.CREDIT_START_USD - spent
    return {
        "start_usd": settings.CREDIT_START_USD,
        "spent_usd": round(spent, 4),
        "remaining_usd": round(remaining, 4),
        "month_messages": m["n"],
        "month_cost_usd": round(m["cost"] / 1_000_000, 4),
        "pause_below_usd": settings.CREDIT_PAUSE_BELOW_USD,
        "paused": ai_paused(remaining),
    }


def ai_paused(remaining: float) -> bool:
    """Pause the AI when the estimated credit is low. Only matters when using Claude."""
    return settings.CREDIT_START_USD > 0 and remaining < settings.CREDIT_PAUSE_BELOW_USD


def is_paused(conn) -> bool:
    spent = conn.execute("SELECT COALESCE(SUM(cost_micro_usd), 0) FROM ai_usage").fetchone()[0] / 1_000_000
    return ai_paused(settings.CREDIT_START_USD - spent)
