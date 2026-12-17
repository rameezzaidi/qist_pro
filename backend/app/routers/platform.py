"""Super admin: plans, companies (tenants) and subscriptions."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import schemas
from ..config import today
from ..database import get_db
from ..models import Branch, Customer, Plan, SubscriptionPayment, Tenant, User
from ..security import audit, hash_password, super_user
from ..serializers import row
from ..services.schedule import add_months

router = APIRouter(prefix="/api/platform", tags=["super admin"], dependencies=[Depends(super_user)])


def count(db, model, tenant_id):
    return db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant_id))


def tenant_out(db, t: Tenant):
    admin = db.scalar(select(User).where(User.tenant_id == t.id, User.role == "admin").order_by(User.id))
    state = "suspended" if t.status != "active" else "expired" if t.expires_at < today() else "active"
    return {"id": t.id, "name": t.name, "phone": t.phone, "address": t.address, "plan_id": t.plan_id,
            "plan": t.plan.name, "price": t.plan.price, "status": t.status, "state": state,
            "expires_at": t.expires_at, "days_left": (t.expires_at - today()).days,
            "admin_email": admin.email if admin else "", "branches": count(db, Branch, t.id),
            "users": count(db, User, t.id), "customers": count(db, Customer, t.id)}


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    tenants = [tenant_out(db, t) for t in db.scalars(select(Tenant).order_by(Tenant.id.desc())).all()]
    payments = db.scalars(select(SubscriptionPayment).order_by(SubscriptionPayment.id.desc())).all()
    active = [t for t in tenants if t["state"] == "active"]
    return {"total": len(tenants), "active": len(active), "mrr": sum(t["price"] for t in active),
            "collected": sum(p.amount for p in payments),
            "expiring": [t for t in active if t["days_left"] <= 15],
            "payments": [row(p) | {"tenant": p.tenant.name} for p in payments[:50]]}


@router.get("/tenants")
def tenants(db: Session = Depends(get_db)):
    return [tenant_out(db, t) for t in db.scalars(select(Tenant).order_by(Tenant.id.desc())).all()]


@router.post("/tenants")
def create_tenant(data: schemas.TenantIn, user: User = Depends(super_user), db: Session = Depends(get_db)):
    plan = db.get(Plan, data.plan_id)
    if not plan or not plan.active:
        raise HTTPException(400, "Select an active plan.")
    if db.scalar(select(User.id).where(User.email == data.admin_email)):
        raise HTTPException(400, "That email is already in use.")
    tenant = Tenant(name=data.name, phone=data.phone, address=data.address, plan_id=plan.id,
                    expires_at=add_months(today(), data.months))
    db.add(tenant)
    db.flush()
    db.add(Branch(tenant_id=tenant.id, name="Main Branch", code="MB"))
    db.add(User(tenant_id=tenant.id, name=data.admin_name, email=data.admin_email, role="admin",
                password_hash=hash_password(data.admin_password)))
    db.add(SubscriptionPayment(tenant_id=tenant.id, amount=plan.price * data.months, months=data.months,
                               note="New subscription", paid_on=today()))
    audit(db, user, "company.create", data.name)
    db.commit()
    return tenant_out(db, tenant)


def get_tenant(db, tenant_id):
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(404, "Company not found.")
    return tenant


@router.put("/tenants/{tenant_id}")
def update_tenant(tenant_id: int, data: schemas.TenantUpdate, user: User = Depends(super_user),
                  db: Session = Depends(get_db)):
    tenant = get_tenant(db, tenant_id)
    if not db.get(Plan, data.plan_id):
        raise HTTPException(400, "Plan not found.")
    for k, v in data.model_dump().items():
        setattr(tenant, k, v)
    audit(db, user, "company.update", f"{tenant.name} ({tenant.status})")
    db.commit()
    db.refresh(tenant)
    return tenant_out(db, tenant)


@router.post("/tenants/{tenant_id}/renew")
def renew(tenant_id: int, data: schemas.Renew, user: User = Depends(super_user), db: Session = Depends(get_db)):
    tenant = get_tenant(db, tenant_id)
    tenant.expires_at = add_months(max(tenant.expires_at, today()), data.months)
    tenant.status = "active"
    db.add(SubscriptionPayment(tenant_id=tenant.id, amount=data.amount, months=data.months,
                               note=data.note, paid_on=today()))
    audit(db, user, "company.renew", f"{tenant.name} +{data.months}m")
    db.commit()
    return tenant_out(db, tenant)


@router.get("/plans")
def plans(db: Session = Depends(get_db)):
    return [row(p) for p in db.scalars(select(Plan).order_by(Plan.price)).all()]


def save_plan(db, plan: Plan, data: schemas.PlanIn):
    if db.scalar(select(Plan.id).where(Plan.name == data.name, Plan.id != (plan.id or 0))):
        raise HTTPException(400, "A plan with this name already exists.")
    for k, v in data.model_dump().items():
        setattr(plan, k, v)
    db.add(plan)
    db.commit()
    return row(plan)


@router.post("/plans")
def create_plan(data: schemas.PlanIn, db: Session = Depends(get_db)):
    return save_plan(db, Plan(), data)


@router.put("/plans/{plan_id}")
def update_plan(plan_id: int, data: schemas.PlanIn, db: Session = Depends(get_db)):
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(404, "Plan not found.")
    return save_plan(db, plan, data)
