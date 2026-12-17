"""SQLite backups. For PostgreSQL use pg_dump or your host's backups."""
import sqlite3

from ..config import BASE_DIR, DATABASE_URL, now

FOLDER = BASE_DIR / "backups"
KEEP = 14


def available() -> bool:
    return DATABASE_URL.startswith("sqlite:///")


def create() -> str:
    FOLDER.mkdir(exist_ok=True)
    name = f"qistpro-{now():%Y%m%d-%H%M%S}.db"
    source = sqlite3.connect(DATABASE_URL.removeprefix("sqlite:///"))
    target = sqlite3.connect(FOLDER / name)
    try:
        source.backup(target)  # consistent copy even while the app is writing
    finally:
        target.close()
        source.close()
    for old in sorted(FOLDER.glob("qistpro-*.db"))[:-KEEP]:
        old.unlink()
    return name


def daily():
    if available() and not list(FOLDER.glob(f"qistpro-{now():%Y%m%d}-*.db")):
        create()
