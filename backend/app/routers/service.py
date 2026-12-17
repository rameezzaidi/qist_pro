"""Sale returns (with admin approval) and customer complaints."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..config import now, today
from ..database import get_db
from ..models import (Complaint, ComplaintNote, Contract, Customer, Reminder, SaleReturn, User)
from ..security import admin_user, audit, tenant_user
from ..serializers import row
from ..services import stock, units
from ..services.cash import ensure_open
from ..services.payments import CLOSED, outstanding
from ..services.schedule import add_months
from .common import owned, scope

router = APIRouter(prefix="/api", tags=["returns and complaints"])
SLA_DAYS = {"high": 1, "medium": 3, "low": 7}


# ---------- returns ----------
def received(c: Contract) -> int:
    return sum(p.amount for p in c.payments if not p.voided)


def return_out(r: SaleReturn):
    c = r.contract
    return row(r, "tenant_id") | {
        "customer": c.customer.name, "contract_number": c.number, "item": c.item, "branch": c.branch.name,
        "received": received(c), "balance": r.written_off if r.status == "approved" else outstanding(c)}


@router.get("/returns")
def returns(branch_id: int | None = None, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = scope(select(SaleReturn), SaleReturn, user, branch_id).order_by(SaleReturn.id.desc())
    return [return_out(r) for r in db.scalars(q.limit(5000)).all()]


@router.post("/returns")
def request_return(data: schemas.ReturnIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    c = owned(db, Contract, data.contract_id, user)
    if c.status in CLOSED:
        raise HTTPException(400, f"This contract is already {c.status}.")
    if db.scalar(select(SaleReturn.id).where(SaleReturn.contract_id == c.id, SaleReturn.status == "pending")):
        raise HTTPException(400, "A return request for this contract is already pending.")
    if data.refund_amount > received(c):
        raise HTTPException(400, f"Refund cannot be more than the amount received (Rs {received(c):,}).")
    r = SaleReturn(tenant_id=user.tenant_id, branch_id=c.branch_id, requested_by=user.name,
                   requested_on=today(), **data.model_dump())
    db.add(r)
    db.flush()
    r.number = f"{c.branch.code}-RT{r.id:05d}"
    audit(db, user, "return.request", f"{r.number} {c.number}")
    db.commit()
    return return_out(r)


@router.post("/returns/{return_id}/decide")
def decide(return_id: int, data: schemas.Decision, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    db.execute(select(SaleReturn.id).where(SaleReturn.id == return_id).with_for_update())
    r = owned(db, SaleReturn, return_id, user)
    if r.status != "pending":
        raise HTTPException(400, f"This request is already {r.status}.")
    c = r.contract
    if data.approve:
        if c.status == "cancelled":
            raise HTTPException(400, "The contract has been cancelled. Reject this request.")
        if r.refund_amount > received(c):
            raise HTTPException(400, "Refund is now more than the amount received.")
        if r.refund_amount:
            ensure_open(db, c.branch_id, today())
        r.written_off = outstanding(c)
        c.status = "returned"
        for inst in c.installments:
            db.query(Reminder).filter(Reminder.installment_id == inst.id, Reminder.status == "pending") \
                .update({"status": "skipped"})
        if r.condition == "resellable":
            stock.restock(db, user, c, "return", r.number)
        else:
            units.damaged(db, c.id)
    r.status = "approved" if data.approve else "rejected"
    r.decided_by, r.decided_on, r.decision_note = user.name, today(), data.note
    audit(db, user, "return." + r.status, f"{r.number} {c.number}")
    db.commit()
    return return_out(r)


# ---------- complaints ----------
def complaint_out(db, x: Complaint):
    warranty_until = None
    if x.contract:
        sale = stock.sold_movement(db, x.contract)
        if sale and sale.product.warranty_months:
            warranty_until = add_months(x.contract.sale_date, sale.product.warranty_months)
    done = x.status in ("resolved", "closed")
    return row(x, "tenant_id") | {
        "customer": x.customer.name, "phone": x.customer.phone, "branch": x.branch.name,
        "contract_number": x.contract.number if x.contract else "",
        "item": x.contract.item if x.contract else "", "warranty_until": warranty_until,
        "assignee": x.assignee.name if x.assignee else "",
        "late": (x.resolved_at or now()) > x.due_at if done else now() > x.due_at}


def check_assignee(db, user_id: int | None, user: User, branch_id: int):
    if user_id:
        person = db.get(User, user_id)
        if not person or person.tenant_id != user.tenant_id or not person.active \
                or (person.role != "admin" and person.branch_id and person.branch_id != branch_id):
            raise HTTPException(400, "This user cannot be assigned to that branch.")


@router.get("/staff")
def staff(user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = select(User).where(User.tenant_id == user.tenant_id, User.active.is_(True), User.role != "recovery").order_by(User.name)
    return [{"id": u.id, "name": u.name, "branch_id": u.branch_id} for u in db.scalars(q).all()]


@router.get("/complaints")
def complaints(status: str = "", branch_id: int | None = None, user: User = Depends(tenant_user),
               db: Session = Depends(get_db)):
    q = scope(select(Complaint), Complaint, user, branch_id).order_by(Complaint.id.desc())
    if status:
        q = q.where(Complaint.status == status)
    return [complaint_out(db, x) for x in db.scalars(q.limit(5000)).all()]


@router.get("/complaints/{complaint_id}")
def complaint(complaint_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    x = owned(db, Complaint, complaint_id, user)
    return complaint_out(db, x) | {"notes": [row(n) for n in x.notes]}


@router.post("/complaints")
def create_complaint(data: schemas.ComplaintIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    customer = owned(db, Customer, data.customer_id, user)
    if data.contract_id and owned(db, Contract, data.contract_id, user).customer_id != customer.id:
        raise HTTPException(400, "That contract belongs to another customer.")
    check_assignee(db, data.assigned_to, user, customer.branch_id)
    created = now()
    x = Complaint(tenant_id=user.tenant_id, branch_id=customer.branch_id, created_at=created,
                  due_at=created + timedelta(days=SLA_DAYS[data.priority]), **data.model_dump())
    db.add(x)
    db.flush()
    x.number = f"{customer.branch.code}-C{x.id:05d}"
    x.notes.append(ComplaintNote(user_name=user.name, note="Complaint registered"))
    audit(db, user, "complaint.create", f"{x.number} {data.subject}")
    db.commit()
    return complaint_out(db, x)


@router.put("/complaints/{complaint_id}")
def update_complaint(complaint_id: int, data: schemas.ComplaintUpdate, user: User = Depends(tenant_user),
                     db: Session = Depends(get_db)):
    x = owned(db, Complaint, complaint_id, user)
    check_assignee(db, data.assigned_to, user, x.branch_id)
    done = data.status in ("resolved", "closed")
    if done and x.status not in ("resolved", "closed"):
        if not data.note:
            raise HTTPException(400, "Write the resolution in the note before closing.")
        x.resolved_at = now()
    elif not done:
        x.resolved_at = None
    changes = f"Status: {data.status.replace('_', ' ')}" if data.status != x.status else ""
    x.status, x.assigned_to = data.status, data.assigned_to
    if x.priority != data.priority:
        x.priority, x.due_at = data.priority, x.created_at + timedelta(days=SLA_DAYS[data.priority])
    text = " — ".join(t for t in (changes, data.note) if t)
    if text:
        x.notes.append(ComplaintNote(user_name=user.name, note=text[:500]))
    audit(db, user, "complaint.update", f"{x.number} {data.status}")
    db.commit()
    db.refresh(x)
    return complaint_out(db, x) | {"notes": [row(n) for n in x.notes]}
