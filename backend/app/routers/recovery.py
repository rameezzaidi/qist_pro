"""Defaulter follow-up for office staff, and the field screens of recovery officers."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..config import today
from ..database import get_db
from ..models import Complaint, Contract, Customer, CustomerProfile, Payment, SaleReturn, User, Visit
from ..security import admin_user, audit, officer_user, tenant_user
from ..serializers import contract_out, inst_out, payment_out, row
from ..services import payments as pay
from ..services import risk
from .common import owned, profile, scope

router = APIRouter(prefix="/api", tags=["recovery"])


def visit_out(v: Visit):
    return row(v, "tenant_id") | {"by": v.user.name}


def case(db, c: Customer):
    info = db.get(CustomerProfile, c.id)
    contracts = db.scalars(select(Contract).where(Contract.customer_id == c.id, Contract.status == "active")).all()
    late = [i for x in contracts for i in x.installments if i.balance > 0 and i.due_date < today()]
    due = [i for x in contracts for i in x.installments if i.balance > 0 and i.due_date == today()]
    last = db.scalar(select(Visit).where(Visit.customer_id == c.id).order_by(Visit.id.desc()).limit(1))
    officer = db.get(User, info.officer_id) if info and info.officer_id else None
    return {"id": c.id, "name": c.name, "phone": c.phone, "cnic": c.cnic, "address": c.address,
            "guarantor_name": c.guarantor_name, "guarantor_phone": c.guarantor_phone, "branch": c.branch.name,
            "branch_id": c.branch_id, "overdue": sum(i.balance for i in late), "due_today": sum(i.balance for i in due),
            "days": max(((today() - i.due_date).days for i in late), default=0),
            "officer_id": info.officer_id if info else None, "officer": officer.name if officer else "",
            "blacklisted": bool(info and info.blacklisted),
            "last_note": f"{last.outcome.replace('_', ' ')}: {last.note}" if last else "",
            "promise_date": last.promise_date if last else None,
            "broken_promise": bool(last and last.promise_date and last.promise_date < today() and late)}


@router.get("/defaulters")
def defaulters(branch_id: int | None = None, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    people = db.scalars(scope(select(Customer), Customer, user, branch_id)).all()
    cases = [case(db, c) for c in people]
    return sorted((x for x in cases if x["overdue"] or x["blacklisted"]), key=lambda x: -x["overdue"])


@router.get("/customers/{customer_id}/risk")
def customer_risk(customer_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    return risk.check(db, owned(db, Customer, customer_id, user))


@router.get("/customers/{customer_id}/visits")
def visits(customer_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    owned(db, Customer, customer_id, user)
    q = select(Visit).where(Visit.customer_id == customer_id).order_by(Visit.id.desc())
    return [visit_out(v) for v in db.scalars(q)]


def add_visit(db, user, customer, data: schemas.VisitIn):
    if data.outcome == "promised" and (not data.promise_date or data.promise_date < today()):
        raise HTTPException(400, "Enter a promise date (today or later).")
    db.add(Visit(tenant_id=user.tenant_id, customer_id=customer.id, user_id=user.id, **data.model_dump()))
    audit(db, user, "followup.add", f"{customer.name}: {data.outcome}")
    db.commit()
    return {"ok": True}


@router.post("/customers/{customer_id}/visits")
def office_visit(customer_id: int, data: schemas.VisitIn, user: User = Depends(tenant_user),
                 db: Session = Depends(get_db)):
    return add_visit(db, user, owned(db, Customer, customer_id, user), data)


@router.put("/customers/{customer_id}/officer")
def assign(customer_id: int, data: schemas.Assign, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    c = owned(db, Customer, customer_id, user)
    if data.officer_id:
        officer = db.get(User, data.officer_id)
        if not officer or officer.tenant_id != user.tenant_id or officer.role != "recovery" \
                or officer.branch_id != c.branch_id or not officer.active:
            raise HTTPException(400, "Choose an active recovery officer of the customer's branch.")
    profile(db, c).officer_id = data.officer_id
    audit(db, user, "recovery.assign", c.name)
    db.commit()
    return {"ok": True}


@router.put("/customers/{customer_id}/blacklist")
def blacklist(customer_id: int, data: schemas.Blacklist, user: User = Depends(admin_user),
              db: Session = Depends(get_db)):
    c = owned(db, Customer, customer_id, user)
    if data.blacklisted and len(data.reason) < 3:
        raise HTTPException(400, "Write the reason for blacklisting.")
    info = profile(db, c)
    info.blacklisted, info.blacklist_reason = data.blacklisted, data.reason if data.blacklisted else ""
    audit(db, user, "blacklist." + ("add" if data.blacklisted else "remove"), f"{c.name} {data.reason}")
    db.commit()
    return {"ok": True}


@router.get("/customers/{customer_id}/profile")
def customer_profile(customer_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    """Everything about one customer on a single screen."""
    c = owned(db, Customer, customer_id, user)
    info = db.get(CustomerProfile, c.id)
    contracts = db.scalars(select(Contract).where(Contract.customer_id == c.id).order_by(Contract.id.desc())).all()
    ids = [x.id for x in contracts]
    payments = db.scalars(select(Payment).where(Payment.contract_id.in_(ids)).order_by(Payment.id.desc())).all()
    complaints = db.scalars(select(Complaint).where(Complaint.customer_id == c.id).order_by(Complaint.id.desc()))
    returns = db.scalars(select(SaleReturn).where(SaleReturn.contract_id.in_(ids)).order_by(SaleReturn.id.desc()))
    sales = [contract_out(x) for x in contracts]
    return case(db, c) | {
        "customer": row(c, "tenant_id") | {"branch": c.branch.name},
        "blacklist_reason": info.blacklist_reason if info else "",
        "totals": {"sales": sum(x["total_price"] for x in sales if x["status"] in ("active", "completed")),
                   "paid": sum(p.amount for p in payments if not p.voided),
                   "outstanding": sum(x["outstanding"] for x in sales),
                   "overdue": sum(x["overdue"] for x in sales)},
        "contracts": sales,
        "payments": [payment_out(p) for p in payments],
        "complaints": [row(x, "tenant_id") for x in complaints],
        "returns": [row(x, "tenant_id") | {"contract_number": x.contract.number} for x in returns],
        "visits": [visit_out(v) for v in db.scalars(
            select(Visit).where(Visit.customer_id == c.id).order_by(Visit.id.desc()))]}


# ---------- recovery officer (mobile) ----------
def assigned(db, customer_id: int, user: User) -> Customer:
    c = db.get(Customer, customer_id)
    info = db.get(CustomerProfile, customer_id)
    if not c or c.tenant_id != user.tenant_id or c.branch_id != user.branch_id or not info or info.officer_id != user.id:
        raise HTTPException(404, "This customer is not assigned to you.")
    return c


@router.get("/field/today")
def my_day(user: User = Depends(officer_user), db: Session = Depends(get_db)):
    q = select(Customer).join(CustomerProfile, CustomerProfile.customer_id == Customer.id).where(
        Customer.tenant_id == user.tenant_id, Customer.branch_id == user.branch_id,
        CustomerProfile.officer_id == user.id)
    cases = [case(db, c) for c in db.scalars(q)]
    mine = db.scalars(select(Payment).where(Payment.received_by == user.id, Payment.paid_on == today(),
                                            Payment.voided.is_(False))).all()
    return {"collected": sum(p.amount for p in mine), "receipts": [payment_out(p) for p in mine],
            "cases": sorted(cases, key=lambda x: (-(x["overdue"] + x["due_today"]), x["name"]))}


@router.get("/field/customers/{customer_id}")
def my_customer(customer_id: int, user: User = Depends(officer_user), db: Session = Depends(get_db)):
    c = assigned(db, customer_id, user)
    contracts = db.scalars(select(Contract).where(Contract.customer_id == c.id, Contract.status == "active")).all()
    return case(db, c) | {
        "contracts": [{"id": x.id, "number": x.number, "item": x.item, "outstanding": pay.outstanding(x),
                       "installments": [inst_out(i) for i in x.installments if i.balance > 0][:4]} for x in contracts],
        "visits": [visit_out(v) for v in db.scalars(
            select(Visit).where(Visit.customer_id == c.id).order_by(Visit.id.desc()).limit(10))]}


@router.post("/field/customers/{customer_id}/visits")
def my_visit(customer_id: int, data: schemas.VisitIn, user: User = Depends(officer_user), db: Session = Depends(get_db)):
    return add_visit(db, user, assigned(db, customer_id, user), data)


@router.post("/field/collect")
def collect(data: schemas.CollectIn, user: User = Depends(officer_user), db: Session = Depends(get_db)):
    db.execute(select(Contract.id).where(Contract.id == data.contract_id).with_for_update())
    c = db.get(Contract, data.contract_id)
    if not c or c.tenant_id != user.tenant_id:
        raise HTTPException(404, "Record not found.")
    customer = assigned(db, c.customer_id, user)
    payment = pay.receive(db, c, data.amount, "cash", data.note or "Field recovery", user)
    db.add(Visit(tenant_id=user.tenant_id, customer_id=customer.id, user_id=user.id, kind="visit", outcome="paid",
                 note=f"Collected Rs {data.amount:,}", lat=data.lat, lng=data.lng))
    audit(db, user, "payment.field", f"{payment.receipt_no} Rs {data.amount:,} ({c.number})")
    db.commit()
    db.refresh(payment)
    return payment_out(payment)
