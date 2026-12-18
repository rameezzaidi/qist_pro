from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas, security
from ..database import get_db
from ..models import User
from ..serializers import row
from ..services import guard

router = APIRouter(prefix="/api/auth", tags=["auth"])


def profile(u: User) -> dict:
    tenant = None
    if u.tenant:
        t = u.tenant
        tenant = {"name": t.name, "phone": t.phone, "address": t.address, "plan": row(t.plan),
                  "expires_at": t.expires_at, "blocked": security.subscription_block(u)}
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "branch_id": u.branch_id,
            "branch_name": u.branch.name if u.branch else None, "tenant": tenant}


@router.post("/login")
def login(data: schemas.Login, request: Request, db: Session = Depends(get_db)):
    key = f"{request.client.host}:{data.email.lower()}"
    security.check_rate(key)
    account = f"staff:{data.email.lower()}"
    guard.check(db, account)
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not user or not user.active or not security.verify_password(data.password, user.password_hash):
        security.record_failure(key)
        if user:
            locked = guard.failed(db, account)
            security.audit(db, user, "login.locked" if locked else "login.failed", request.client.host)
            db.commit()
        raise HTTPException(401, "Email or password is incorrect.")
    guard.clear(db, account)
    security.audit(db, user, "login", request.client.host)
    db.commit()
    return {"token": security.create_token(user), "user": profile(user)}


@router.get("/me")
def me(user: User = Depends(security.current_user)):
    return profile(user)


@router.post("/password")
def change_password(data: schemas.PasswordChange, user: User = Depends(security.current_user),
                    db: Session = Depends(get_db)):
    if not security.verify_password(data.current, user.password_hash):
        raise HTTPException(400, "Current password is incorrect.")
    user.password_hash = security.hash_password(data.new)
    user.token_version += 1
    security.audit(db, user, "password.change")
    db.commit()
    return {"token": security.create_token(user)}
