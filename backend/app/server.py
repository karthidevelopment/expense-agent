"""Production server: the built Angular app at /, the API at /api.

Run with:  fastapi run app/server.py
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.db import get_connection, init_db
from app.main import app as api_app

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist" / "frontend" / "browser"


class SPAStaticFiles(StaticFiles):
    """Serve the Angular files; for unknown paths like /history, serve index.html
    so Angular's router can show the right page (needed when you refresh)."""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as err:
            if err.status_code == 404:
                return await super().get_response("index.html", scope)
            raise


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = get_connection()
    init_db(conn)      # a mounted app's own lifespan doesn't run, so do it here
    conn.close()
    yield


app = FastAPI(lifespan=lifespan)        # the name "app" is what `fastapi run` looks for
app.mount("/api", api_app)                     # same URLs the Angular app already uses
app.mount("/", SPAStaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")