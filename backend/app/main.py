import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from . import models  # noqa: F401  (register tables)
from .config import BASE_DIR
from .database import Base, engine
from .routers import (auth, company, files, finance, inventory, operations, platform, portal, profit, recovery, sales,
                      service)
from .services import english, jobs


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    english.apply()
    stop = None if os.getenv("DISABLE_SCHEDULER") else jobs.start_scheduler()
    yield
    if stop:
        stop.set()


app = FastAPI(title="QistPro API", version="1.0", lifespan=lifespan)
for r in (auth, platform, company, sales, operations, inventory, service, finance, recovery, files, portal, profit):
    app.include_router(r.router)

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
