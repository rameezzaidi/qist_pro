import os
import secrets
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env():
    env = BASE_DIR / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"'))


_load_env()


def _secret():
    if os.getenv("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = BASE_DIR / ".secret"
    if not path.exists():
        try:
            path.write_text(secrets.token_hex(32))
        except OSError:  # read-only host such as Vercel
            raise RuntimeError("Set the SECRET_KEY environment variable (this host cannot store files).")
    return path.read_text().strip()


def _database_url() -> str:
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        return f"sqlite:///{(BASE_DIR / 'qistpro.db').as_posix()}"
    # Neon / Heroku style addresses; use the psycopg 3 driver
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


DATABASE_URL = _database_url()
SECRET_KEY = _secret()
TIMEZONE = os.getenv("TIMEZONE") or "Asia/Karachi"
JOB_INTERVAL_MINUTES = int(os.getenv("JOB_INTERVAL_MINUTES") or 60)


def now() -> datetime:
    return datetime.now(ZoneInfo(TIMEZONE)).replace(tzinfo=None)


def today() -> date:
    return now().date()
