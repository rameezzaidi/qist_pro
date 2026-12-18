"""Customers, installment contracts, scheduler and payments."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, joinedload, noload

from .. import schemas
from ..config import today
from ..database import get_db
from ..models import (ProductUnit, Allocation, Contract, Customer, Installment, Payment, Reminder, SaleReturn, Settlement,
                      User)
from ..security import admin_user, audit, tenant_user
from ..serializers import contract_out, inst_out, payment_out, row
from ..services import payments as pay
from ..services import pricing, risk, schedule, stock, units
from .common import check_branch, options, owned, scope

router = APIRouter(prefix="/api", tags=["sales"])


# ---------- customers ----------
@router.get("/customers")
def customers(q: str = "", branch_id: int | None = None, user: User = Depends(tenant_user),
              db: Session = Depends(get_db)):
    query = scope(select(Customer), Customer, user, branch_id).order_by(Customer.id.desc())
    if q:
        like = f"%{q}%"
        query = query.where(or_(Customer.name.ilike(like), Customer.cnic.ilike(like), Customer.phone.ilike(like)))
    return [row(c, "tenant_id") | {"branch": c.branch.name} for c in db.scalars(query).all()]


def save_customer(db, user, customer: Customer, data: schemas.CustomerIn):
    check_branch(db, data.branch_id, user)
    if db.scalar(select(Customer.id).where(Customer.tenant_id == user.tenant_id, Customer.cnic == data.cnic,
                                           Customer.id != (customer.id or 0))):
        raise HTTPException(400, "A customer with this CNIC already exists in your company.")
    for k, v in data.model_dump().items():
        setattr(customer, k, v)
    db.add(customer)
    audit(db, user, "customer.save", f"{data.name} {data.cnic}")
    db.commit()
    return row(customer, "tenant_id")


@router.post("/customers")
def create_customer(data: schemas.CustomerIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    limit = user.tenant.plan.max_customers
    if db.scalar(select(func.count(Customer.id)).where(Customer.tenant_id == user.tenant_id)) >= limit:
        raise HTTPException(400, f"Your plan allows {limit} customers. Upgrade the plan to add more.")
    return save_customer(db, user, Customer(tenant_id=user.tenant_id), data)


@router.put("/customers/{customer_id}")
def update_customer(customer_id: int, data: schemas.CustomerIn, user: User = Depends(tenant_user),
                    db: Session = Depends(get_db)):
    return save_customer(db, user, owned(db, Customer, customer_id, user), data)


# ---------- contracts and scheduler ----------
def make_plan(data: schemas.Terms):
    if data.down_payment >= data.cash_price:
        raise HTTPException(400, "Down payment must be less than the price.")
    total = schedule.total_with_markup(data.cash_price, data.markup_percent, data.down_payment)
    try:
        rows = schedule.build(total - data.down_payment, data.count, data.first_due, data.frequency)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return total, rows


@router.post("/schedule/preview")
def preview(data: schemas.Terms, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    pricing.apply(db, data, user)
    total, rows = make_plan(data)
    return {"total": total, "financed": total - data.down_payment,
            "rows": [{"seq": s, "due_date": d, "amount": a} for s, d, a in rows]}


@router.post("/schedule/options")
def plan_options(data: schemas.PlanOptionsIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    """Every ready-made plan (number of installments with the company's markup) so the sale can be settled in one click."""
    if data.down_payment >= data.cash_price:
        raise HTTPException(400, "Down payment must be less than the price.")
    p = pricing.policy(db, user.tenant_id)
    first = pricing.first_due(p, data.frequency)
    limit = 120 if user.role == "admin" else p.max_count
    steps = {"monthly": (1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 18, 24, 30, 36),
             "fortnightly": (2, 4, 6, 8, 10, 12, 16, 20, 24, 26, 36, 52),
             "weekly": (4, 8, 12, 16, 20, 26, 39, 52)}[data.frequency]
    out = []
    for count in steps:
        if count > limit:
            continue
        markup = pricing.percent(p, count, data.frequency)
        total = schedule.total_with_markup(data.cash_price, markup, data.down_payment)
        financed = total - data.down_payment
        if financed < count:
            continue
        rows = schedule.build(financed, count, first, data.frequency)
        out.append({"count": count, "markup_percent": markup, "total": total, "financed": financed,
                    "installment": rows[0][2], "last": rows[-1][2], "last_due": rows[-1][1]})
    return {"first_due": first, "min_down": int(data.cash_price * p.min_down_percent / 100), "options": out}


@router.get("/contracts")
def contracts(branch_id: int | None = None, status: str = "", q: str = "", user: User = Depends(tenant_user),
              db: Session = Depends(get_db)):
    query = scope(select(Contract), Contract, user, branch_id).order_by(Contract.id.desc())
    if status:
        query = query.where(Contract.status == status)
    if q:
        like = f"%{q}%"
        query = query.join(Customer).where(or_(Customer.name.ilike(like), Customer.cnic.ilike(like),
                                               Contract.number.ilike(like), Contract.item.ilike(like)))
    contracts = db.scalars(query.options(noload(Contract.installments), noload(Contract.payments))).all()
    ids = [c.id for c in contracts]
    # totals come from SQL: loading every installment and payment of every contract is what made this slow
    owing, overdue, nxt, paid = {}, {}, {}, {}
    day = today()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for cid, due, late, over, first in db.execute(
                select(Installment.contract_id, func.sum(Installment.amount - Installment.paid),
                       func.sum(Installment.late_fee - Installment.late_fee_paid),
                       func.sum(case((Installment.due_date < day, Installment.amount - Installment.paid
                                      + Installment.late_fee - Installment.late_fee_paid), else_=0)),
                       func.min(case(((Installment.amount - Installment.paid + Installment.late_fee
                                       - Installment.late_fee_paid) > 0, Installment.due_date))))
                .where(Installment.contract_id.in_(part)).group_by(Installment.contract_id)):
            owing[cid], overdue[cid], nxt[cid] = (due or 0) + (late or 0), over or 0, first
        paid.update(db.execute(select(Payment.contract_id, func.sum(Payment.amount))
                               .where(Payment.contract_id.in_(part), Payment.voided.is_(False))
                               .group_by(Payment.contract_id)).all())
    out = []
    for c in contracts:
        active = c.status == "active"
        out.append(row(c, "tenant_id") | {
            "customer": c.customer.name, "phone": c.customer.phone, "branch": c.branch.name,
            "outstanding": owing.get(c.id, 0) if c.status not in pay.CLOSED else 0,
            "overdue": overdue.get(c.id, 0) if active else 0, "next_due": nxt.get(c.id) if active else None,
            "paid_total": paid.get(c.id, 0)})
    return out


def add_installments(contract: Contract, rows, offset=0):
    for seq, due, amount in rows:
        contract.installments.append(Installment(tenant_id=contract.tenant_id, seq=offset + seq,
                                                 due_date=due, amount=amount))


@router.post("/contracts")
def create_contract(data: schemas.ContractIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    customer = owned(db, Customer, data.customer_id, user)
    blocked = risk.check(db, customer)["blocked"]
    if blocked:
        raise HTTPException(400, blocked)
    branch = check_branch(db, customer.branch_id, user)
    pricing.apply(db, data, user)
    if data.first_due < today():
        raise HTTPException(400, "First due date cannot be in the past.")
    total, rows = make_plan(data)
    product = None
    if data.product_id:
        product = stock.lock_product(db, data.product_id, user)
        if not product.active:
            raise HTTPException(400, "This product is inactive.")
        data.item = data.item or product.name
    if len(data.item) < 2:
        raise HTTPException(400, "Choose a product or type the item name.")
    limit = options(db, user.tenant_id).approval_limit
    needs_approval = user.role != "admin" and limit and total - data.down_payment > limit
    contract = Contract(status="pending" if needs_approval else "active", tenant_id=user.tenant_id, branch_id=branch.id, customer_id=customer.id,
                        total_price=total, sale_date=today(), created_by=user.id,
                        **data.model_dump(exclude={"customer_id", "product_id", "unit_id"}))
    add_installments(contract, rows)
    db.add(contract)
    db.flush()
    contract.number = f"{branch.code}-{contract.id:05d}"
    if product:
        unit = None
        if data.unit_id:
            unit = db.get(ProductUnit, data.unit_id)
            if not unit or unit.product_id != product.id or unit.branch_id != branch.id or unit.status != "in_stock":
                raise HTTPException(400, "This IMEI / serial is not available in the customer's branch.")
        elif contract.serial_no:
            unit = units.find(db, product, branch.id, contract.serial_no.strip().upper())
        if unit:
            unit.status, unit.contract_id, contract.serial_no = "sold", contract.id, unit.serial
        stock.move(db, user, product, branch.id, -1, "sale", contract_id=contract.id, note=contract.number)
        units.check(db, product, branch.id)
    if contract.down_payment and not needs_approval:  # collected on approval
        pay.record_down_payment(db, contract, user)
    audit(db, user, "contract.create", f"{contract.number} {customer.name} Rs {total:,}")
    db.commit()
    db.refresh(contract)
    return contract_out(contract)


@router.post("/contracts/{contract_id}/decide")
def decide(contract_id: int, data: schemas.Decision, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    db.execute(select(Contract.id).where(Contract.id == contract_id).with_for_update())
    c = owned(db, Contract, contract_id, user)
    if c.status != "pending":
        raise HTTPException(400, "This sale is not waiting for approval.")
    if data.approve:
        blocked = risk.check(db, c.customer)["blocked"]
        if blocked:
            raise HTTPException(400, blocked)
        c.status, c.sale_date = "active", today()
        if c.first_due < today():  # approved late: move the whole schedule forward
            c.first_due = today()
            for inst in c.installments:
                inst.due_date = schedule.due_date(c.first_due, inst.seq - 1, c.frequency)
        if c.down_payment:
            pay.record_down_payment(db, c, user)
    else:
        c.status = "rejected"
        stock.restock(db, user, c, "cancel", f"Rejected {c.number}")
    audit(db, user, "sale." + ("approve" if data.approve else "reject"), f"{c.number} {data.note}")
    db.commit()
    db.refresh(c)
    return detail(c)


def settlement_quote(db, c: Contract):
    """Discount = a share of the markup inside installments that are not yet due."""
    percent = options(db, c.tenant_id).settle_discount
    financed = c.total_price - c.down_payment
    markup_share = (c.total_price - c.cash_price) / financed if financed > 0 else 0
    cuts = [(i, min(int(i.amount * markup_share * percent / 100), i.amount - i.paid))
            for i in c.installments if i.due_date > today()]
    discount = sum(x for _, x in cuts if x > 0)
    return {"outstanding": pay.outstanding(c), "discount": discount,
            "payable": pay.outstanding(c) - discount, "percent": percent}, cuts


@router.get("/contracts/{contract_id}/settlement")
def settlement(contract_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    return settlement_quote(db, owned(db, Contract, contract_id, user))[0]


@router.post("/contracts/{contract_id}/settlement")
def settle(contract_id: int, data: schemas.PaymentIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    db.execute(select(Contract.id).where(Contract.id == contract_id).with_for_update())
    c = owned(db, Contract, contract_id, user)
    if c.status != "active":
        raise HTTPException(400, "Only an active contract can be settled.")
    quote, cuts = settlement_quote(db, c)
    if data.amount != quote["payable"]:
        raise HTTPException(400, f"Settlement amount is Rs {quote['payable']:,}.")
    for inst, cut in cuts:
        if cut > 0:
            inst.amount -= cut
    c.total_price -= quote["discount"]
    payment = pay.receive(db, c, data.amount, data.method, data.note or "Early settlement", user)
    db.add(Settlement(tenant_id=user.tenant_id, contract_id=c.id, payment_id=payment.id, discount=quote["discount"]))
    audit(db, user, "contract.settle", f"{c.number} paid Rs {data.amount:,}, discount Rs {quote['discount']:,}")
    db.commit()
    db.refresh(payment)
    return payment_out(payment)


def detail(c: Contract):
    return contract_out(c) | {
        "customer_info": row(c.customer, "tenant_id"),
        "installments": [inst_out(i) for i in c.installments],
        "payments": [payment_out(p) for p in c.payments]}


@router.get("/contracts/{contract_id}")
def contract(contract_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    return detail(owned(db, Contract, contract_id, user))


@router.post("/contracts/{contract_id}/reschedule")
def reschedule(contract_id: int, data: schemas.Reschedule, user: User = Depends(admin_user),
               db: Session = Depends(get_db)):
    """Spread the unpaid principal over a new plan. Paid history and charged late fees are kept."""
    c = owned(db, Contract, contract_id, user)
    if c.status != "active":
        raise HTTPException(400, "Only an active contract can be rescheduled.")
    if data.first_due < today():
        raise HTTPException(400, "First due date cannot be in the past.")
    remaining = sum(i.amount - i.paid for i in c.installments)
    fees = sum(i.late_fee - i.late_fee_paid for i in c.installments)
    if remaining <= 0:
        raise HTTPException(400, "No principal is left to reschedule.")
    try:
        rows = schedule.build(remaining, data.count, data.first_due, data.frequency)
    except ValueError as e:
        raise HTTPException(400, str(e))
    for inst in list(c.installments):
        db.query(Reminder).filter(Reminder.installment_id == inst.id).delete()
        if inst.paid or inst.late_fee_paid:
            inst.amount, inst.late_fee, inst.late_fee_done = inst.paid, inst.late_fee_paid, True
        else:
            # only voided receipts can still point at a fully unpaid installment
            db.query(Allocation).filter(Allocation.installment_id == inst.id).delete()
            c.installments.remove(inst)
    db.flush()
    offset = 0
    for n, inst in enumerate(sorted(c.installments, key=lambda i: i.seq), 1):
        inst.seq, offset = n, n
    add_installments(c, rows, offset)
    if fees:  # unpaid late fees move to the first new installment
        first = next(i for i in c.installments if i.seq == offset + 1)
        first.late_fee, first.late_fee_done = fees, True
    c.count, c.frequency = len(c.installments), data.frequency
    audit(db, user, "contract.reschedule", f"{c.number}: Rs {remaining:,} over {data.count}")
    db.commit()
    db.refresh(c)
    return detail(c)


@router.post("/contracts/{contract_id}/charges")
def change_charges(contract_id: int, data: schemas.ChargeChange, user: User = Depends(admin_user),
                   db: Session = Depends(get_db)):
    """New markup / interest: only the unpaid part of the schedule changes."""
    db.execute(select(Contract.id).where(Contract.id == contract_id).with_for_update())
    c = owned(db, Contract, contract_id, user)
    if c.status not in ("active", "pending"):
        raise HTTPException(400, "Charges can be changed only on an active or waiting contract.")
    total = schedule.total_with_markup(c.cash_price, data.markup_percent, c.down_payment)
    open_ = [i for i in c.installments if i.amount > i.paid]
    remaining = sum(i.amount - i.paid for i in open_) + total - c.total_price
    if not open_:
        raise HTTPException(400, "No unpaid installment is left.")
    if remaining < 0:
        raise HTTPException(400, "The customer has already paid more than the new total.")
    share = remaining // len(open_)
    for n, inst in enumerate(open_, 1):
        inst.amount = inst.paid + (share if n < len(open_) else remaining - share * (len(open_) - 1))
        db.query(Reminder).filter(Reminder.installment_id == inst.id, Reminder.status == "pending").delete()
    audit(db, user, "contract.charges",
          f"{c.number}: {c.markup_percent:g}% > {data.markup_percent:g}%, total Rs {total:,}. {data.reason}")
    c.markup_percent, c.total_price = data.markup_percent, total
    if c.status == "active":
        pay.refresh_status(c)
    db.commit()
    db.refresh(c)
    return detail(c)


@router.post("/contracts/{contract_id}/due-dates")
def change_due_dates(contract_id: int, data: schemas.DueChange, user: User = Depends(admin_user),
                     db: Session = Depends(get_db)):
    """Moves one unpaid installment, or that one and every unpaid one after it."""
    c = owned(db, Contract, contract_id, user)
    if c.status != "active":
        raise HTTPException(400, "Due dates can be changed only on an active contract.")
    rows = sorted(c.installments, key=lambda i: i.seq)
    inst = next((i for i in rows if i.id == data.installment_id), None)
    if not inst or inst.balance <= 0:
        raise HTTPException(400, "Choose an unpaid installment.")
    if data.due_date < today():
        raise HTTPException(400, "The new due date cannot be in the past.")
    before = [i for i in rows if i.seq < inst.seq]
    after = [i for i in rows if i.seq > inst.seq]
    if before and data.due_date <= before[-1].due_date:
        raise HTTPException(400, f"Date must be after installment #{before[-1].seq}.")
    if not data.following and after and data.due_date >= after[0].due_date:
        raise HTTPException(400, f"Date must be before installment #{after[0].seq}, or move the following ones too.")
    moves = [(inst, data.due_date)]
    if data.following:
        moves += [(i, schedule.due_date(data.due_date, n, c.frequency)) for n, i in enumerate(after, 1) if i.balance > 0]
    old = inst.due_date
    for item, day in moves:
        item.due_date = day
        db.query(Reminder).filter(Reminder.installment_id == item.id, Reminder.status == "pending").delete()
        if data.remove_late_fee and item.late_fee > item.late_fee_paid:
            item.late_fee = item.late_fee_paid
        if item.late_fee == 0:
            item.late_fee_done = False  # may be charged again if the new date is missed
    audit(db, user, "contract.due_dates",
          f"{c.number} #{inst.seq}: {old} > {data.due_date}{' and following' if data.following else ''}. {data.reason}")
    db.commit()
    db.refresh(c)
    return detail(c)


@router.post("/contracts/{contract_id}/cancel")
def cancel(contract_id: int, data: schemas.Reason, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    c = owned(db, Contract, contract_id, user)
    if c.status != "active":
        raise HTTPException(400, "Only an active contract can be cancelled.")
    c.status = "cancelled"
    stock.restock(db, user, c, "cancel", c.number)
    db.query(SaleReturn).filter(SaleReturn.contract_id == c.id, SaleReturn.status == "pending") \
        .update({"status": "rejected", "decision_note": "Contract cancelled"})
    for inst in c.installments:
        db.query(Reminder).filter(Reminder.installment_id == inst.id, Reminder.status == "pending") \
            .update({"status": "skipped"})
    audit(db, user, "contract.cancel", f"{c.number}: {data.reason}")
    db.commit()
    return detail(c)


@router.post("/installments/{installment_id}/waive")
def waive(installment_id: int, data: schemas.Reason, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    inst = db.get(Installment, installment_id)
    if not inst or inst.tenant_id != user.tenant_id:
        raise HTTPException(404, "Record not found.")
    waived = inst.late_fee - inst.late_fee_paid
    if waived <= 0:
        raise HTTPException(400, "There is no unpaid late fee to waive.")
    inst.late_fee, inst.late_fee_done = inst.late_fee_paid, True
    pay.refresh_status(inst.contract)
    audit(db, user, "latefee.waive", f"{inst.contract.number} #{inst.seq} Rs {waived}: {data.reason}")
    db.commit()
    return detail(inst.contract)


@router.get("/installments")
def installments(start: date | None = None, end: date | None = None, view: str = "all",
                 branch_id: int | None = None, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = scope(select(Installment).join(Contract), Contract, user, branch_id) \
        .where(Contract.status.not_in(pay.CLOSED)).order_by(Installment.due_date, Installment.id)
    unpaid = or_(Installment.paid < Installment.amount, Installment.late_fee_paid < Installment.late_fee)
    if view == "overdue":
        q = q.where(Installment.due_date < today(), unpaid)
    else:
        if start:
            q = q.where(Installment.due_date >= start)
        if end:
            q = q.where(Installment.due_date <= end)
        if view == "unpaid":
            q = q.where(unpaid)
    return [inst_out(i) for i in db.scalars(q.limit(20000)).all()]


# ---------- payments ----------
def allocation_out(rows) -> dict:
    lines = [{"seq": i.seq, "due_date": i.due_date, "part": kind, "late_fee": fee, "principal": principal}
             for i, fee, principal, kind in rows]
    totals = {k: sum(x["principal"] for x in lines if x["part"] == k) for k in ("overdue", "due today", "advance")}
    return {"lines": lines, "late_fee": sum(x["late_fee"] for x in lines), **totals}


@router.post("/contracts/{contract_id}/payments/preview")
def preview_payment(contract_id: int, data: schemas.PaymentIn, user: User = Depends(tenant_user),
                    db: Session = Depends(get_db)):
    c = owned(db, Contract, contract_id, user)
    if c.status != "active":
        raise HTTPException(400, f"This contract is {c.status}.")
    if data.amount > pay.outstanding(c):
        raise HTTPException(400, f"Amount is more than the outstanding balance (Rs {pay.outstanding(c):,}).")
    result = allocation_out([(i, f, p, pay.part(i, today())) for i, f, p in pay.allocate(c, data.amount)])
    return result | {"balance_after": pay.outstanding(c) - data.amount}


@router.get("/payments/{payment_id}/allocation")
def payment_allocation(payment_id: int, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    p = owned(db, Payment, payment_id, user)
    installments = {i.id: i for i in p.contract.installments}
    rows = [(i, a.late_fee, a.principal, pay.part(i, p.paid_on)) for a in p.allocations
            if (i := installments.get(a.installment_id))]
    return allocation_out(rows) | {"voided": p.voided, "void_reason": p.void_reason, "kind": p.kind}


@router.post("/contracts/{contract_id}/payments")
def receive(contract_id: int, data: schemas.PaymentIn, user: User = Depends(tenant_user),
            db: Session = Depends(get_db)):
    # row lock (PostgreSQL) stops two counters collecting the same balance at once
    db.execute(select(Contract.id).where(Contract.id == contract_id).with_for_update())
    c = owned(db, Contract, contract_id, user)
    payment = pay.receive(db, c, data.amount, data.method, data.note, user)
    audit(db, user, "payment.receive", f"{payment.receipt_no} Rs {data.amount:,} ({c.number})")
    db.commit()
    db.refresh(payment)
    return payment_out(payment)


@router.get("/payments")
def payments(start: date | None = None, end: date | None = None, branch_id: int | None = None,
             user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = scope(select(Payment), Payment, user, branch_id).order_by(Payment.id.desc()) \
        .options(joinedload(Payment.contract).joinedload(Contract.customer), joinedload(Payment.contract).joinedload(Contract.branch),
                 joinedload(Payment.receiver), noload(Payment.allocations), noload(Payment.contract, Contract.installments), noload(Payment.contract, Contract.payments))
    if start:
        q = q.where(Payment.paid_on >= start)
    if end:
        q = q.where(Payment.paid_on <= end)
    return [payment_out(p) for p in db.scalars(q.limit(20000)).all()]


@router.post("/payments/{payment_id}/void")
def void(payment_id: int, data: schemas.Reason, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    p = owned(db, Payment, payment_id, user)
    pay.void(db, p, data.reason)
    audit(db, user, "payment.void", f"{p.receipt_no}: {data.reason}")
    db.commit()
    return payment_out(p)
