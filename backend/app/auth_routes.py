"""Sign up, log in, log out, 'who am I' — and the current_user dependency."""
import secrets

from fastapi import APIRouter, Cookie, Depends, Response
from pydantic import BaseModel

from app import auth, settings
from app.db import get_db

COOKIE_NAME = "session"

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: str
    password: str
    name: str = ""
    invite_code: str


class LoginIn(BaseModel):
    email: str
    password: str


def current_user(session: str | None = Cookie(default=None), conn=Depends(get_db)) -> dict:
    """Dependency: the logged-in user, from the session cookie. No valid session -> 401."""
    return auth.user_from_session(conn, session)


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=auth.SESSION_DAYS * 24 * 60 * 60,
        httponly=True,                   # JavaScript can't read it -> safer against XSS
        secure=settings.COOKIE_SECURE,   # only sent over HTTPS
        samesite="lax",                  # not sent with requests from other websites
        path="/",
    )


@router.post("/register", status_code=201)
def register(body: RegisterIn, response: Response, conn=Depends(get_db)):
    # compare_digest takes the same time whatever the input -> no guessing by timing
    if not settings.INVITE_CODE or not secrets.compare_digest(body.invite_code, settings.INVITE_CODE):
        raise auth.AuthError("Invalid invite code")
    user = auth.create_user(conn, body.email, body.password, body.name)
    _set_session_cookie(response, auth.create_session(conn, user["id"]))
    return user


@router.post("/login")
def login(body: LoginIn, response: Response, conn=Depends(get_db)):
    user = auth.authenticate(conn, body.email, body.password)
    _set_session_cookie(response, auth.create_session(conn, user["id"]))
    return user


@router.post("/logout")
def logout(response: Response, session: str | None = Cookie(default=None), conn=Depends(get_db)):
    auth.delete_session(conn, session)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return user