import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import DataError

from . import models  # noqa: F401  (register tables)
from .config import BASE_DIR
from .database import Base, engine, is_sqlite
from .routers import (auth, company, files, finance, inventory, operations, platform, portal, profit, recovery, sales,
                      service, accounting)
from .services import crypto, english, jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.write_lock = asyncio.Lock()
    Base.metadata.create_all(engine)
    crypto.encrypt_existing(engine)
    crypto.cipher()  # create the key file now, so it can be copied to a safe place
    english.apply()
    stop = None if os.getenv("DISABLE_SCHEDULER") else jobs.start_scheduler()
    yield
    if stop:
        stop.set()


app = FastAPI(title="QistPro API", version="1.0", lifespan=lifespan)
for r in (auth, platform, company, sales, operations, inventory, service, finance, recovery, files, portal, profit, accounting):
    app.include_router(r.router)

# these POSTs change nothing in the database, so they never need to wait
NO_WRITE = {"/api/auth/login", "/api/portal/login", "/api/schedule/preview"}


@app.middleware("http")
async def one_writer_at_a_time(request: Request, call_next):
    """SQLite has no row locks: two payments arriving together would overwrite each other's totals.
    Changes are therefore applied one after another. PostgreSQL uses row locks instead."""
    if not is_sqlite or request.method in ("GET", "HEAD", "OPTIONS") or request.url.path in NO_WRITE:
        return await call_next(request)
    # scripts such as seed_all.py call the app without starting it, so the lock may not exist yet
    if not hasattr(request.app.state, "write_lock"):
        request.app.state.write_lock = asyncio.Lock()
    async with request.app.state.write_lock:
        return await call_next(request)

@app.get("/api/cron/run", include_in_schema=False)
def cron(request: Request):
    """Called by Vercel Cron (no background thread on serverless). Needs CRON_SECRET."""
    secret = os.getenv("CRON_SECRET", "")
    if not secret or request.headers.get("authorization") != f"Bearer {secret}":
        raise HTTPException(401, "Not allowed")
    jobs.run_all(with_backup=False)
    return {"ok": True}


@app.exception_handler(crypto.WrongKey)
def wrong_key(_, error):
    return JSONResponse({"detail": str(error)}, status_code=500)


@app.exception_handler(OverflowError)
@app.exception_handler(DataError)
def too_large(_, __):
    """A number bigger than the database can hold (SQLite raises OverflowError, PostgreSQL DataError)."""
    return JSONResponse({"detail": "One of the numbers is too large."}, status_code=400)


DIST = (BASE_DIR.parent / "frontend" / "dist").resolve()


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    """Serves the built React app from the same server."""
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    file = (DIST / path).resolve()
    if path and file.is_relative_to(DIST) and file.is_file():
        return FileResponse(file)
    if (DIST / "index.html").exists():
        return FileResponse(DIST / "index.html")
    raise HTTPException(404, "Frontend is not built. Run: npm run build")
