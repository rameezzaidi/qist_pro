import base64
import hashlib
import hmac
import os
import time
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .config import SECRET_KEY, today
from .database import get_db
from .models import AuditLog, User

ROUNDS = 310_000
_failures: dict[str, list[float]] = {}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ROUNDS)
    return f"{base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = (base64.b64decode(p) for p in stored.split("$"))
    except ValueError:
        return False
    return hmac.compare_digest(digest, hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ROUNDS))


def check_rate(key: str):
    recent = [t for t in _failures.get(key, []) if time.time() - t < 300]
    _failures[key] = recent
    if len(recent) >= 8:
        raise HTTPException(429, "Too many failed attempts. Try again in 5 minutes.")


def record_failure(key: str):
    _failures.setdefault(key, []).append(time.time())


def create_token(user: User) -> str:
    payload = {"sub": str(user.id), "v": user.token_version,
               "exp": datetime.now(timezone.utc) + timedelta(hours=12)}
    return jwt.encode(payload, SECRET_KEY, algorithm="HS256")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    header = request.headers.get("authorization", "")
    try:
        data = jwt.decode(header.removeprefix("Bearer "), SECRET_KEY, algorithms=["HS256"])
        user = db.get(User, int(data["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        user = None
    if not user or not user.active or user.token_version != data["v"]:
        raise HTTPException(401, "Please sign in again.")
    return user


def subscription_block(user: User) -> str | None:
    t = user.tenant
    if t is None:
        return None
    if t.status != "active":
        return "Your company account is suspended. Contact the software provider."
    if t.expires_at < today():
        return f"Subscription expired on {t.expires_at:%d-%b-%Y}. Please renew."
    return None


def tenant_user(user: User = Depends(current_user)) -> User:
    """Company staff (admin or accountant) with a live subscription."""
    if user.role not in ("admin", "accountant"):
        raise HTTPException(403, "Company account required.")
    blocked = subscription_block(user)
    if blocked:
        raise HTTPException(402, blocked)
    return user


def admin_user(user: User = Depends(tenant_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Only an admin can do this.")
    return user


def officer_user(user: User = Depends(current_user)) -> User:
    """Recovery officer: only the field screens."""
    if user.role != "recovery":
        raise HTTPException(403, "Recovery officer account required.")
    blocked = subscription_block(user)
    if blocked:
        raise HTTPException(402, blocked)
    return user


def super_user(user: User = Depends(current_user)) -> User:
    if user.role != "super_admin":
        raise HTTPException(403, "Super admin only.")
    return user


def audit(db: Session, user: User, action: str, detail: str = ""):
    db.add(AuditLog(tenant_id=user.tenant_id, user_name=user.name, action=action, detail=detail[:300]))
