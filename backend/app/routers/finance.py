"""Daily cash closing, supplier ledger and online-payment verification."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import schemas
from ..config import today
from ..database import get_db
from ..models import CashClosing, Contract, Expense, Payment, PaymentClaim, SaleReturn, Supplier, SupplierEntry, User
from ..security import admin_user, audit, tenant_user
from ..serializers import row
from ..services import payments as pay
from ..services.cash import ensure_open
from .common import check_branch, options, owned, scope

router = APIRouter(prefix="/api", tags=["finance"])


def total(db, column, *where) -> int:
    return db.scalar(select(func.coalesce(func.sum(column), 0)).where(*where))


def day_cash(db, branch_id: int):
    day = today()
    previous = db.scalar(select(CashClosing).where(CashClosing.branch_id == branch_id, CashClosing.day < day)
                         .order_by(CashClosing.day.desc()).limit(1))
    opening = previous.counted - previous.handed_over if previous else 0
    # the first closing starts from today; earlier history was never in this drawer count
    since = previous.day if previous else day - timedelta(days=1)

    def period(column):
        # days that were never closed are carried into today's closing
        return [column <= day, column > since]

    cash_in = total(db, Payment.amount, Payment.branch_id == branch_id, Payment.method == "cash",
                    Payment.voided.is_(False), Payment.kind != "opening", *period(Payment.paid_on))
    cash_out = (total(db, Expense.amount, Expense.branch_id == branch_id, *period(Expense.spent_on))
                + total(db, SaleReturn.refund_amount, SaleReturn.branch_id == branch_id,
                        SaleReturn.status == "approved", *period(SaleReturn.decided_on))
                + total(db, SupplierEntry.amount, SupplierEntry.branch_id == branch_id, SupplierEntry.kind == "payment",
                        SupplierEntry.method == "cash", *period(SupplierEntry.day)))
    return {"first": previous is None, "opening": opening, "cash_in": cash_in, "cash_out": cash_out,
            "expected": opening + cash_in - cash_out}


@router.get("/closing/preview")
def preview(branch_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    check_branch(db, branch_id, user)
    done = db.scalar(select(CashClosing.id).where(CashClosing.branch_id == branch_id, CashClosing.day == today()))
    return day_cash(db, branch_id) | {"closed": bool(done)}


@router.get("/closings")
def closings(branch_id: int | None = None, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = scope(select(CashClosing), CashClosing, user, branch_id).order_by(CashClosing.day.desc(), CashClosing.id.desc())
    return [row(c, "tenant_id") | {"branch": c.branch.name} for c in db.scalars(q.limit(5000)).all()]


@router.post("/closings")
def close_day(data: schemas.ClosingIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    check_branch(db, data.branch_id, user)
    ensure_open(db, data.branch_id, today())
    figures = day_cash(db, data.branch_id)
    if figures.pop("first"):
        figures["opening"] = data.opening
        figures["expected"] += data.opening
    difference = data.counted - figures.pop("expected")
    if difference and not data.note:
        raise HTTPException(400, "Cash does not match. Write the reason in the note.")
    if data.handed_over > data.counted:
        raise HTTPException(400, "Handed over amount is more than the counted cash.")
    closing = CashClosing(tenant_id=user.tenant_id, day=today(), difference=difference, closed_by=user.name,
                          **figures, **data.model_dump(exclude={"opening"}))
    db.add(closing)
    audit(db, user, "cash.close", f"counted Rs {data.counted:,}, difference Rs {difference:,}")
    db.commit()
    return row(closing, "tenant_id")


@router.delete("/closings/{closing_id}")
def reopen(closing_id: int, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    closing = owned(db, CashClosing, closing_id, user)
    latest = db.scalar(select(func.max(CashClosing.day)).where(CashClosing.branch_id == closing.branch_id))
    if closing.day != latest:
        raise HTTPException(400, "Only the latest closing can be reopened.")
    audit(db, user, "cash.reopen", f"{closing.day}")
    db.delete(closing)
    db.commit()
    return {"ok": True}


# ---------- suppliers ----------
def own_supplier(db, supplier_id: int, user: User) -> Supplier:
    s = db.get(Supplier, supplier_id)
    if not s or s.tenant_id != user.tenant_id:
        raise HTTPException(404, "Supplier not found.")
    return s


@router.get("/suppliers")
def suppliers(user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    entries = db.scalars(scope(select(SupplierEntry), SupplierEntry, user)).all()
    out = []
    for s in db.scalars(select(Supplier).where(Supplier.tenant_id == user.tenant_id).order_by(Supplier.name)):
        bought = sum(e.amount for e in entries if e.supplier_id == s.id and e.kind == "purchase")
        paid = sum(e.amount for e in entries if e.supplier_id == s.id and e.kind == "payment")
        out.append(row(s, "tenant_id") | {"purchased": bought, "paid": paid, "payable": bought - paid})
    return out


@router.post("/suppliers")
def add_supplier(data: schemas.SupplierIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    if db.scalar(select(Supplier.id).where(Supplier.tenant_id == user.tenant_id, Supplier.name == data.name)):
        raise HTTPException(400, "This supplier already exists.")
    s = Supplier(tenant_id=user.tenant_id, **data.model_dump())
    db.add(s)
    audit(db, user, "supplier.add", data.name)
    db.commit()
    return row(s, "tenant_id")


@router.get("/suppliers/{supplier_id}/ledger")
def ledger(supplier_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    own_supplier(db, supplier_id, user)
    q = scope(select(SupplierEntry), SupplierEntry, user).where(SupplierEntry.supplier_id == supplier_id) \
        .order_by(SupplierEntry.id)
    balance, out = 0, []
    for e in db.scalars(q):
        balance += e.amount if e.kind == "purchase" else -e.amount
        out.append(row(e, "tenant_id") | {"branch": e.branch.name, "balance": balance})
    return out[::-1]


@router.post("/suppliers/{supplier_id}/entries")
def add_entry(supplier_id: int, data: schemas.SupplierEntryIn, user: User = Depends(tenant_user),
              db: Session = Depends(get_db)):
    own_supplier(db, supplier_id, user)
    check_branch(db, data.branch_id, user)
    if data.kind == "payment" and data.method == "cash":
        ensure_open(db, data.branch_id, today())
    values = data.model_dump() | ({"method": ""} if data.kind == "purchase" else {})
    db.add(SupplierEntry(tenant_id=user.tenant_id, supplier_id=supplier_id, day=today(), user_name=user.name, **values))
    audit(db, user, "supplier." + data.kind, f"Rs {data.amount:,}")
    db.commit()
    return {"ok": True}


# ---------- online payment claims ----------
@router.get("/claims")
def claims(status: str = "pending", branch_id: int | None = None, user: User = Depends(tenant_user),
           db: Session = Depends(get_db)):
    q = scope(select(PaymentClaim), PaymentClaim, user, branch_id).order_by(PaymentClaim.id.desc())
    if status:
        q = q.where(PaymentClaim.status == status)
    return [row(x, "tenant_id") | {"customer": x.contract.customer.name, "contract_number": x.contract.number,
                                   "outstanding": pay.outstanding(x.contract)} for x in db.scalars(q.limit(5000))]


@router.post("/claims/{claim_id}/decide")
def decide(claim_id: int, data: schemas.Decision, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    db.execute(select(PaymentClaim.id).where(PaymentClaim.id == claim_id).with_for_update())
    x = owned(db, PaymentClaim, claim_id, user)
    if x.status != "pending":
        raise HTTPException(400, f"This payment is already {x.status}.")
    if data.approve:
        pay.receive(db, x.contract, x.amount, x.method, f"Online ref {x.reference}", user)
    x.status, x.decided_by, x.note = "verified" if data.approve else "rejected", user.name, data.note
    audit(db, user, "claim." + x.status, f"{x.contract.number} {x.reference} Rs {x.amount:,}")
    db.commit()
    return {"ok": True}
