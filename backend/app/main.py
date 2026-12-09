"""FastAPI app: the web API in front of the expense functions."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import expenses as ex
from app import auth
from app.auth_routes import router as auth_router
from app.db import get_connection, get_db, init_db
from app import agent
from app.llm import LLMUnavailable


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = get_connection()
    init_db(conn)          # create tables once, when the server starts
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


app.include_router(auth_router)

@app.exception_handler(ex.NotFoundError)
async def not_found_handler(request: Request, exc: ex.NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})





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


# ---------- endpoints ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/expenses")
def list_expenses(month: str | None = None, category: str | None = None, conn=Depends(get_db)):
    return ex.list_expenses(conn, month=month, category=category)


@app.get("/expenses/search")
def find_expenses(text: str | None = None, spent_on: str | None = None,
                  category: str | None = None, conn=Depends(get_db)):
    return ex.find_expenses(conn, text=text, spent_on=spent_on, category=category)


@app.post("/expenses", status_code=201)
def add_expense(body: ExpenseIn, conn=Depends(get_db)):
    return ex.add_expense(conn, body.amount, body.category, body.note, body.spent_on)


@app.patch("/expenses/{expense_id}")
def edit_expense(expense_id: int, body: ExpenseUpdate, conn=Depends(get_db)):
    changes = body.model_dump(exclude_unset=True)   # only the fields the caller sent
    return ex.edit_expense(conn, expense_id, **changes)


@app.delete("/expenses/{expense_id}")
def delete_expense(expense_id: int, conn=Depends(get_db)):
    return ex.delete_expense(conn, expense_id)


@app.get("/summary")
def summary(month: str, conn=Depends(get_db)):
    totals = ex.total_by_category(conn, month)
    return {"month": month, "total": sum(totals.values()), "by_category": totals}


@app.get("/history")
def history(limit: int = 50, conn=Depends(get_db)):
    return ex.get_history(conn, limit=limit)


@app.post("/history/{history_id}/undo")
def undo(history_id: int, conn=Depends(get_db)):
    return ex.undo(conn, history_id)

# ---------- the agent ----------

class ChatIn(BaseModel):
    message: str


class ConfirmIn(BaseModel):
    tool: str
    args: dict


def get_chat_fn():
    """None = use the provider from backend/.env. Tests replace this with a fake model."""
    return None


@app.post("/chat")
def chat(body: ChatIn, conn=Depends(get_db), chat_fn=Depends(get_chat_fn)):
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message is empty")
    try:
        return agent.run_agent(conn, body.message, chat_fn=chat_fn)
    except LLMUnavailable as err:
        raise HTTPException(status_code=503, detail=str(err)) from err


@app.post("/chat/confirm")
def confirm(body: ConfirmIn, conn=Depends(get_db)):
    # Never trust the browser: only allow our write tools, and re-check the values.
    if body.tool not in agent.WRITE_TOOL_NAMES:
        raise HTTPException(status_code=400, detail=f"Not an allowed action: {body.tool}")
    agent.describe_action(conn, body.tool, body.args)          # raises ValueError -> 400
    done = agent.confirm_action(conn, {"tool": body.tool, "args": body.args})
    return {**done, "reply": "Saved. You can undo this from History."}