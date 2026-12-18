"""Dashboard, reminders, expenses and reports."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, noload, selectinload

from .. import schemas
from ..config import today
from ..database import get_db
from ..models import (Branch, Complaint, Contract, Expense, Installment, Payment, Reminder, SaleReturn,
                      User)
from ..security import audit, tenant_user
from ..serializers import inst_out, payment_out, row
from ..services import jobs, notify
from ..services.cash import ensure_open
from ..services.payments import CLOSED
from ..services.schedule import add_months
from .common import check_branch, owned, scope
from .inventory import products_with_stock

router = APIRouter(prefix="/api", tags=["operations"])


def data_for(db, user, branch_id):
    contracts = db.scalars(scope(select(Contract), Contract, user, branch_id)
                           .options(selectinload(Contract.installments), noload(Contract.payments))).all()
    pays = db.scalars(scope(select(Payment), Payment, user, branch_id).options(noload(Payment.allocations)).where(Payment.voided.is_(False), Payment.kind != "opening")).all()
    return contracts, pays


@router.get("/dashboard")
def dashboard(branch_id: int | None = None, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    contracts, pays = data_for(db, user, branch_id)
    day, month = today(), today().replace(day=1)
    active = [c for c in contracts if c.status == "active"]
    # a returned contract only counts what was actually paid on it
    live = [(i, i.paid if c.status == "returned" else i.amount)
            for c in contracts if c.status not in ("cancelled", "pending", "rejected") for i in c.installments]
    open_ = [i for c in active for i in c.installments if i.balance > 0]
    overdue = [i for i in open_ if i.due_date < day]
    trend = []
    for back in range(5, -1, -1):
        start = add_months(month, -back)
        end = add_months(start, 1)
        trend.append({"month": f"{start:%b %y}",
                      "due": sum(a for i, a in live if start <= i.due_date < end),
                      "collected": sum(p.amount for p in pays if p.kind == "installment" and start <= p.paid_on < end)})
    ageing = {"1-30 days": 0, "31-60 days": 0, "61-90 days": 0, "90+ days": 0}
    for i in overdue:
        age = (day - i.due_date).days
        ageing["1-30 days" if age <= 30 else "31-60 days" if age <= 60 else "61-90 days" if age <= 90 else "90+ days"] \
            += i.balance
    due_month = [(i, a) for i, a in live if month <= i.due_date < add_months(month, 1)]
    due_total = sum(a for _, a in due_month)
    items = products_with_stock(db, user, branch_id)
    return {
        "today_collection": sum(p.amount for p in pays if p.paid_on == day),
        "month_collection": sum(p.amount for p in pays if p.paid_on >= month),
        "outstanding": sum(i.balance for i in open_),
        "overdue": sum(i.balance for i in overdue),
        "overdue_count": len(overdue),
        "active_contracts": len(active),
        "recovery_rate": round(100 * sum(i.paid for i, _ in due_month) / due_total) if due_total else 0,
        "trend": trend, "ageing": ageing,
        "stock_value": sum(p["stock_value"] for p in items),
        "low_stock": sum(1 for p in items if p["active"] and p["level"] != "in_stock"),
        "open_complaints": len(db.scalars(scope(select(Complaint.id), Complaint, user, branch_id)
                                          .where(Complaint.status.in_(("open", "in_progress")))).all()),
        "pending_returns": len(db.scalars(scope(select(SaleReturn.id), SaleReturn, user, branch_id)
                                          .where(SaleReturn.status == "pending")).all()),
        "upcoming": [inst_out(i) for i in sorted(
            (i for i in open_ if day <= i.due_date <= day + timedelta(days=7)), key=lambda x: x.due_date)[:8]],
        "recent": [payment_out(p) for p in sorted(pays, key=lambda p: p.id, reverse=True)[:6]],
    }


@router.get("/reports")
def reports(start: date, end: date, branch_id: int | None = None, user: User = Depends(tenant_user),
            db: Session = Depends(get_db)):
    contracts, pays = data_for(db, user, branch_id)
    expenses = db.scalars(scope(select(Expense), Expense, user, branch_id)).all()
    pays = [p for p in pays if start <= p.paid_on <= end]
    expenses = [e for e in expenses if start <= e.spent_on <= end]
    sales = [c for c in contracts if c.status not in CLOSED and start <= c.sale_date <= end]
    refunds = [r for r in db.scalars(scope(select(SaleReturn), SaleReturn, user, branch_id)
                                     .where(SaleReturn.status == "approved")).all() if start <= r.decided_on <= end]
    branches = db.scalars(scope_branches(user, branch_id)).all()
    per_branch = [{
        "branch": b.name,
        "sales": sum(c.total_price for c in sales if c.branch_id == b.id),
        "collected": sum(p.amount for p in pays if p.branch_id == b.id),
        "expenses": sum(e.amount for e in expenses if e.branch_id == b.id),
        "refunds": sum(r.refund_amount for r in refunds if r.branch_id == b.id),
        "outstanding": sum(i.balance for c in contracts if c.branch_id == b.id and c.status == "active"
                           for i in c.installments),
    } for b in branches]
    defaulters: dict[int, dict] = {}
    for c in contracts:
        if c.status != "active":
            continue
        late = [i for i in c.installments if i.balance > 0 and i.due_date < today()]
        if late:
            d = defaulters.setdefault(c.customer_id, {
                "customer": c.customer.name, "cnic": c.customer.cnic, "phone": c.customer.phone,
                "branch": c.branch.name, "installments": 0, "amount": 0, "days": 0,
                "guarantor": c.customer.guarantor_name, "guarantor_phone": c.customer.guarantor_phone})
            d["installments"] += len(late)
            d["amount"] += sum(i.balance for i in late)
            d["days"] = max(d["days"], (today() - min(i.due_date for i in late)).days)
    methods: dict[str, int] = {}
    for p in pays:
        methods[p.method] = methods.get(p.method, 0) + p.amount
    collected, spent = sum(p.amount for p in pays), sum(e.amount for e in expenses)
    refunded = sum(r.refund_amount for r in refunds)
    return {"collected": collected, "expenses": spent, "refunds": refunded,
            "net_cash": collected - spent - refunded,
            "sales_value": sum(c.total_price for c in sales), "sales_count": len(sales),
            "methods": methods, "branches": per_branch,
            "defaulters": sorted(defaulters.values(), key=lambda d: -d["amount"])}


def scope_branches(user, branch_id):
    q = select(Branch).where(Branch.tenant_id == user.tenant_id)
    if user.role != "admin" and user.branch_id:
        branch_id = user.branch_id
    return q.where(Branch.id == branch_id) if branch_id else q


# ---------- reminders ----------
def reminder_out(r: Reminder):
    c = r.installment.contract
    return row(r, "tenant_id") | {"customer": c.customer.name, "contract_number": c.number,
                                  "contract_id": c.id, "wa_link": notify.wa_link(r.phone, r.message)}


@router.get("/reminders")
def reminders(status: str = "pending", branch_id: int | None = None, user: User = Depends(tenant_user),
              db: Session = Depends(get_db)):
    q = scope(select(Reminder), Reminder, user, branch_id).order_by(Reminder.id.desc()).limit(5000)
    if status:
        q = q.where(Reminder.status == status)
    return [reminder_out(r) for r in db.scalars(q).all()]


@router.post("/reminders/run")
def run_now(user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    return jobs.run_for_tenant(db, user.tenant)


@router.post("/reminders/{reminder_id}/send")
def send(reminder_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    r = owned(db, Reminder, reminder_id, user)
    if not notify.configured(r.channel):
        raise HTTPException(400, f"{r.channel.upper()} gateway is not configured. Use the WhatsApp button.")
    if not jobs.deliver(db, r):
        raise HTTPException(400, r.error or "Nothing to send for this installment.")
    return reminder_out(r)


@router.post("/reminders/{reminder_id}/mark-sent")
def mark_sent(reminder_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    r = owned(db, Reminder, reminder_id, user)
    r.status, r.sent_at = "sent", jobs.now()
    audit(db, user, "reminder.manual", r.phone)
    db.commit()
    return reminder_out(r)


# ---------- expenses ----------
@router.get("/expenses")
def expenses(branch_id: int | None = None, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = scope(select(Expense), Expense, user, branch_id).order_by(Expense.spent_on.desc(), Expense.id.desc())
    return [row(e, "tenant_id") | {"branch": e.branch.name} for e in db.scalars(q.limit(5000)).all()]


@router.post("/expenses")
def add_expense(data: schemas.ExpenseIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    check_branch(db, data.branch_id, user)
    ensure_open(db, data.branch_id, data.spent_on)
    e = Expense(tenant_id=user.tenant_id, created_by=user.id, **data.model_dump())
    db.add(e)
    audit(db, user, "expense.add", f"{data.category} Rs {data.amount:,}")
    db.commit()
    return row(e, "tenant_id")
