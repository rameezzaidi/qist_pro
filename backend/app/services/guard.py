"""Account lockout that survives a restart: 5 wrong passwords or PINs lock the account for 15 minutes."""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import now
from ..models import AuthGuard

LIMIT, MINUTES = 5, 15


def check(db: Session, key: str):
    g = db.get(AuthGuard, key)
    if g and g.locked_until and g.locked_until > now():
        left = int((g.locked_until - now()).total_seconds() // 60) + 1
        raise HTTPException(429, f"Account locked after too many wrong attempts. Try again in {left} minutes.")


def failed(db: Session, key: str) -> bool:
    """Counts a wrong attempt; True when this one locked the account."""
    g = db.get(AuthGuard, key)
    if not g:
        g = AuthGuard(key=key, failures=0, must_change=False)
        db.add(g)
    g.failures += 1
    locked = g.failures >= LIMIT
    if locked:
        g.failures, g.locked_until = 0, now() + timedelta(minutes=MINUTES)
    return locked


def clear(db: Session, key: str):
    g = db.get(AuthGuard, key)
    if g:
        g.failures, g.locked_until = 0, None


def require_change(db: Session, key: str, value: bool):
    g = db.get(AuthGuard, key)
    if not g:
        g = AuthGuard(key=key, failures=0, must_change=False)
        db.add(g)
    g.must_change = value
    if value:
        g.failures, g.locked_until = 0, None


def must_change(db: Session, key: str) -> bool:
    g = db.get(AuthGuard, key)
    return bool(g and g.must_change)
