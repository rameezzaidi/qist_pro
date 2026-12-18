from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

is_sqlite = DATABASE_URL.startswith("sqlite")
import os

from sqlalchemy.pool import NullPool

serverless = bool(os.getenv("VERCEL"))
if is_sqlite:
    _args, _pool = {"connect_args": {"check_same_thread": False, "timeout": 30}}, {}
else:
    # prepare_threshold=None: Neon's pooled address (pgbouncer) does not keep prepared statements
    _args = {"connect_args": {"prepare_threshold": None}}
    # serverless functions should not hold connections open; the Neon pooler does the pooling
    _pool = {"poolclass": NullPool} if serverless else {"pool_size": 5, "max_overflow": 5}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, **_args, **_pool)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _pragma(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
