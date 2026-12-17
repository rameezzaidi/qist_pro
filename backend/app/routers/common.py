"""Tenant + branch isolation helpers used by every business endpoint."""
from fastapi import HTTPException
from sqlalchemy import select

from ..models import Branch, CompanyOption, CustomerProfile, User


def scope(q, model, user: User, branch_id: int | None = None):
    q = q.where(model.tenant_id == user.tenant_id)
    if user.role != "admin" and user.branch_id:
        branch_id = user.branch_id  # branch staff can never widen their scope
    if branch_id:
        q = q.where(model.branch_id == branch_id)
    return q


def owned(db, model, obj_id: int, user: User):
    q = scope(select(model).where(model.id == obj_id), model, user)
    obj = db.scalar(q)
    if not obj:
        raise HTTPException(404, "Record not found.")
    return obj


def check_branch(db, branch_id: int, user: User) -> Branch:
    branch = db.get(Branch, branch_id)
    if not branch or branch.tenant_id != user.tenant_id or not branch.active \
            or (user.role != "admin" and user.branch_id and user.branch_id != branch_id):
        raise HTTPException(400, "Branch is not available.")
    return branch


def options(db, tenant_id: int) -> CompanyOption:
    opt = db.get(CompanyOption, tenant_id)
    if not opt:
        opt = CompanyOption(tenant_id=tenant_id, approval_limit=0, settle_discount=50, pay_instructions="")
        db.add(opt)
        db.flush()
    return opt


def profile(db, customer) -> CustomerProfile:
    p = db.get(CustomerProfile, customer.id)
    if not p:
        p = CustomerProfile(customer_id=customer.id, tenant_id=customer.tenant_id, blacklisted=False, pin_version=0)
        db.add(p)
        db.flush()
    return p
