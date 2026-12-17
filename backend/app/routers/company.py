"""Company administration: branches, users, settings, audit log (admin role)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..models import AuditLog, Branch, PricingPolicy, User
from ..security import admin_user, audit, hash_password, tenant_user
from ..serializers import row, user_out
from ..services import notify, pricing
from .common import options

router = APIRouter(prefix="/api", tags=["company"])


@router.get("/branches")
def branches(user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = select(Branch).where(Branch.tenant_id == user.tenant_id).order_by(Branch.id)
    if user.role != "admin" and user.branch_id:
        q = q.where(Branch.id == user.branch_id)
    return [row(b) for b in db.scalars(q).all()]


def save_branch(db, user, branch: Branch, data: schemas.BranchIn):
    data.code = data.code.upper()
    if db.scalar(select(Branch.id).where(Branch.tenant_id == user.tenant_id, Branch.code == data.code,
                                         Branch.id != (branch.id or 0))):
        raise HTTPException(400, "Branch code already used.")
    for k, v in data.model_dump().items():
        setattr(branch, k, v)
    db.add(branch)
    audit(db, user, "branch.save", data.name)
    db.commit()
    return row(branch)


@router.post("/branches")
def create_branch(data: schemas.BranchIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    limit = user.tenant.plan.max_branches
    if db.scalar(select(func.count(Branch.id)).where(Branch.tenant_id == user.tenant_id)) >= limit:
        raise HTTPException(400, f"Your plan allows {limit} branch(es). Upgrade the plan to add more.")
    return save_branch(db, user, Branch(tenant_id=user.tenant_id), data)


@router.put("/branches/{branch_id}")
def update_branch(branch_id: int, data: schemas.BranchIn, user: User = Depends(admin_user),
                  db: Session = Depends(get_db)):
    branch = db.get(Branch, branch_id)
    if not branch or branch.tenant_id != user.tenant_id:
        raise HTTPException(404, "Branch not found.")
    return save_branch(db, user, branch, data)


@router.get("/users")
def users(user: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(User).where(User.tenant_id == user.tenant_id).order_by(User.id))]


def save_user(db, admin: User, target: User, data: schemas.UserIn):
    if db.scalar(select(User.id).where(User.email == data.email, User.id != (target.id or 0))):
        raise HTTPException(400, "That email is already in use.")
    if data.branch_id:
        branch = db.get(Branch, data.branch_id)
        if not branch or branch.tenant_id != admin.tenant_id:
            raise HTTPException(400, "Branch not found.")
    if data.role == "recovery" and not data.branch_id:
        raise HTTPException(400, "Select a branch for the recovery officer.")
    if target.id == admin.id and (data.role != "admin" or not data.active):
        raise HTTPException(400, "You cannot remove your own admin access.")
    if data.password and len(data.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    target.name, target.email, target.role, target.active = data.name, data.email, data.role, data.active
    target.branch_id = data.branch_id if data.role != "admin" else None
    if data.password:
        target.password_hash = hash_password(data.password)
        if target.id and target.id != admin.id:
            target.token_version += 1
    db.add(target)
    audit(db, admin, "user.save", f"{data.email} ({data.role})")
    db.commit()
    db.refresh(target)
    return user_out(target)


@router.post("/users")
def create_user(data: schemas.UserIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    limit = user.tenant.plan.max_users
    if db.scalar(select(func.count(User.id)).where(User.tenant_id == user.tenant_id)) >= limit:
        raise HTTPException(400, f"Your plan allows {limit} users. Upgrade the plan to add more.")
    if not data.password:
        raise HTTPException(400, "Password is required.")
    return save_user(db, user, User(tenant_id=user.tenant_id), data)


@router.put("/users/{user_id}")
def update_user(user_id: int, data: schemas.UserIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if not target or target.tenant_id != user.tenant_id:
        raise HTTPException(404, "User not found.")
    return save_user(db, user, target, data)


@router.get("/settings")
def settings(user: User = Depends(admin_user)):
    data = row(user.tenant, "id", "plan_id", "status", "expires_at", "created_at")
    return data | {"gateway_ready": {c: notify.configured(c) for c in ("whatsapp", "sms")}}


@router.put("/settings")
def save_settings(data: schemas.SettingsIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    for k, v in data.model_dump().items():
        setattr(user.tenant, k, v)
    audit(db, user, "settings.update")
    db.commit()
    return {"ok": True}


def pricing_out(db, user):
    p = pricing.policy(db, user.tenant_id)
    opt = options(db, user.tenant_id)
    data = row(p, "tenant_id") | {"approval_limit": opt.approval_limit, "settle_discount": opt.settle_discount,
                                  "late_fee_type": user.tenant.late_fee_type,
                                  "late_fee_value": user.tenant.late_fee_value,
                                  "grace_days": user.tenant.grace_days}
    frequencies = ("monthly", "fortnightly", "weekly")
    return data | {"first_due": {f: pricing.first_due(p, f) for f in frequencies},
                   "percent": {f: {n: pricing.percent(p, n, f) for n in range(1, 121)} for f in frequencies}}


@router.get("/pricing")
def get_pricing(user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    return pricing_out(db, user)


@router.put("/pricing")
def save_pricing(data: schemas.PricingIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    pricing.parse_plan_rates(data.plan_rates)
    p = db.get(PricingPolicy, user.tenant_id)
    if not p:
        p = PricingPolicy(tenant_id=user.tenant_id)
        db.add(p)
    values = data.model_dump()
    opt = options(db, user.tenant_id)
    for key in ("approval_limit", "settle_discount"):
        setattr(opt, key, values.pop(key))
    for key in ("late_fee_type", "late_fee_value", "grace_days"):
        setattr(user.tenant, key, values.pop(key))
    for key, value in values.items():
        setattr(p, key, value)
    audit(db, user, "pricing.update", f"{data.charge_type} {data.rate:g}%")
    db.commit()
    return pricing_out(db, user)


@router.get("/audit")
def audit_log(user: User = Depends(admin_user), db: Session = Depends(get_db)):
    q = select(AuditLog).where(AuditLog.tenant_id == user.tenant_id).order_by(AuditLog.id.desc()).limit(5000)
    return [row(a) for a in db.scalars(q).all()]
