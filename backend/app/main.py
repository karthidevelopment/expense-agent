"""FastAPI app: the web API in front of the expense functions.

Every endpoint except /health and /auth/* needs a logged-in user. The user id
always comes from the session cookie (current_user) — never from the request body or URL.
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import agent, auth, usage
from app import expenses as ex
from app.auth_routes import current_user
from app.auth_routes import router as auth_router
from app.db import get_connection, get_db, init_db
from app.llm import LLMUnavailable


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = get_connection()
    init_db(conn)          # create tables / run migrations once, when the server starts
    conn.close()
    yield


app = FastAPI(title="Expense Agent API", lifespan=lifespan)


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    """Our validation errors are the caller's fault: 400, with the message."""
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(auth.AuthError)
async def auth_error_handler(request: Request, exc: auth.AuthError):
    return JSONResponse(status_code=401, content={"detail": str(exc)})


@app.exception_handler(auth.TooManyAttempts)
async def too_many_handler(request: Request, exc: auth.TooManyAttempts):
    return JSONResponse(status_code=429, content={"detail": str(exc)})


@app.exception_handler(ex.NotFoundError)
async def not_found_handler(request: Request, exc: ex.NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


app.include_router(auth_router)


# ---------- request bodies ----------

class ExpenseIn(BaseModel):
    amount: float
    category: str
    note: str = ""
    spent_on: str | None = None      # YYYY-MM-DD, blank = today


class ExpenseUpdate(BaseModel):
    amount: float | None = None
    category: str | None = None
    note: str | None = None
    spent_on: str | None = None


# ---------- endpoints (all need login, except /health) ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/expenses")
def list_expenses(month: str | None = None, category: str | None = None,
                  user=Depends(current_user), conn=Depends(get_db)):
    return ex.list_expenses(conn, user["id"], month=month, category=category)


@app.get("/expenses/search")
def find_expenses(text: str | None = None, spent_on: str | None = None, category: str | None = None,
                  user=Depends(current_user), conn=Depends(get_db)):
    return ex.find_expenses(conn, user["id"], text=text, spent_on=spent_on, category=category)


@app.post("/expenses", status_code=201)
def add_expense(body: ExpenseIn, user=Depends(current_user), conn=Depends(get_db)):
    return ex.add_expense(conn, user["id"], body.amount, body.category, body.note, body.spent_on)


@app.patch("/expenses/{expense_id}")
def edit_expense(expense_id: int, body: ExpenseUpdate, user=Depends(current_user), conn=Depends(get_db)):
    changes = body.model_dump(exclude_unset=True)   # only the fields the caller sent
    return ex.edit_expense(conn, user["id"], expense_id, **changes)


@app.delete("/expenses/{expense_id}")
def delete_expense(expense_id: int, user=Depends(current_user), conn=Depends(get_db)):
    return ex.delete_expense(conn, user["id"], expense_id)


@app.get("/summary")
def summary(month: str, user=Depends(current_user), conn=Depends(get_db)):
    totals = ex.total_by_category(conn, user["id"], month)
    return {"month": month, "total": sum(totals.values()), "by_category": totals}


@app.get("/history")
def history(limit: int = 50, user=Depends(current_user), conn=Depends(get_db)):
    return ex.get_history(conn, user["id"], limit=limit)


@app.post("/history/{history_id}/undo")
def undo(history_id: int, user=Depends(current_user), conn=Depends(get_db)):
    return ex.undo(conn, user["id"], history_id)


# ---------- admin ----------

@app.get("/admin/credit")
def credit(user=Depends(current_user), conn=Depends(get_db)):
    """Estimated Claude credit left, across ALL users. Only the admin may see it."""
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Admins only")
    return usage.credit_status(conn)


# ---------- the agent ----------

MAX_MESSAGE_CHARS = 500        # expense messages are short; long ones cost more and invite tricks


class ChatIn(BaseModel):
    message: str


class ConfirmIn(BaseModel):
    tool: str
    args: dict


def get_chat_fn():
    """None = use the provider from backend/.env. Tests replace this with a fake model."""
    return None


@app.post("/chat")
def chat(body: ChatIn, user=Depends(current_user), conn=Depends(get_db), chat_fn=Depends(get_chat_fn)):
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message is empty")
    if len(body.message) > MAX_MESSAGE_CHARS:
        raise HTTPException(status_code=400, detail=f"Message is too long (max {MAX_MESSAGE_CHARS} characters)")
    try:
        return agent.run_agent(conn, user["id"], body.message, chat_fn=chat_fn)
    except LLMUnavailable as err:
        raise HTTPException(status_code=503, detail=str(err)) from err


@app.post("/chat/confirm")
def confirm(body: ConfirmIn, user=Depends(current_user), conn=Depends(get_db)):
    # Never trust the browser: only allow our write tools, and re-check the values for THIS user.
    if body.tool not in agent.WRITE_TOOL_NAMES:
        raise HTTPException(status_code=400, detail=f"Not an allowed action: {body.tool}")
    agent.describe_action(conn, user["id"], body.tool, body.args)     # raises ValueError -> 400/404
    done = agent.confirm_action(conn, user["id"], {"tool": body.tool, "args": body.args})
    return {**done, "reply": "Saved. You can undo this from History."}
