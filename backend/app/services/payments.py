from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import today
from ..models import Allocation, Contract, Installment, Payment, Reminder, Settlement, User
from .cash import ensure_open


CLOSED = ("cancelled", "returned", "pending", "rejected")


def outstanding(contract: Contract) -> int:
    return sum(i.balance for i in contract.installments)


def refresh_status(contract: Contract):
    if contract.status not in CLOSED:
        contract.status = "completed" if outstanding(contract) == 0 else "active"


def _receipt(db: Session, payment: Payment, contract: Contract):
    db.add(payment)
    db.flush()
    payment.receipt_no = f"{contract.branch.code}-R{payment.id:06d}"


def record_down_payment(db, contract: Contract, user: User):
    ensure_open(db, contract.branch_id, today())
    payment = Payment(tenant_id=contract.tenant_id, branch_id=contract.branch_id, contract_id=contract.id,
                      amount=contract.down_payment, kind="down_payment", method="cash",
                      paid_on=contract.sale_date, received_by=user.id)
    _receipt(db, payment, contract)


def lock(db: Session, contract: Contract):
    """Row lock (PostgreSQL), then read the balances again so nobody else's payment is overwritten."""
    if db.get_bind().dialect.name == "sqlite":
        return  # handled by the single-writer rule in main.py
    db.execute(select(Contract.id).where(Contract.id == contract.id).with_for_update())
    for inst in contract.installments:
        db.refresh(inst)


def allocate(contract: Contract, amount: int) -> list[tuple[Installment, int, int]]:
    """Which installments a payment clears: oldest first, late fee before principal."""
    left, out = amount, []
    for inst in contract.installments:
        if left <= 0:
            break
        fee = min(left, inst.late_fee - inst.late_fee_paid)
        left -= fee
        principal = min(left, inst.amount - inst.paid)
        left -= principal
        if fee or principal:
            out.append((inst, fee, principal))
    return out


def part(inst: Installment, on) -> str:
    return "overdue" if inst.due_date < on else "due today" if inst.due_date == on else "advance"


def receive(db: Session, contract: Contract, amount: int, method: str, note: str, user: User) -> Payment:
    """Allocate oldest installment first; its late fee is cleared before its principal."""
    lock(db, contract)
    if contract.status in CLOSED:
        raise HTTPException(400, f"This contract is {contract.status}.")
    due = outstanding(contract)
    if amount > due:
        raise HTTPException(400, f"Amount is more than the outstanding balance (Rs {due:,}).")
    if method == "cash":
        ensure_open(db, contract.branch_id, today())
    payment = Payment(tenant_id=contract.tenant_id, branch_id=contract.branch_id, contract_id=contract.id,
                      amount=amount, method=method, note=note, paid_on=today(), received_by=user.id)
    _receipt(db, payment, contract)
    for inst, fee, principal in allocate(contract, amount):
        inst.late_fee_paid += fee
        inst.paid += principal
        payment.allocations.append(Allocation(installment_id=inst.id, principal=principal, late_fee=fee))
        if inst.balance == 0:
            db.query(Reminder).filter(Reminder.installment_id == inst.id, Reminder.status == "pending") \
                .update({"status": "skipped"})
    refresh_status(contract)
    return payment


def void(db: Session, payment: Payment, reason: str):
    lock(db, payment.contract)
    db.refresh(payment)
    if payment.voided:
        raise HTTPException(400, "Receipt is already voided.")
    if payment.kind == "down_payment":
        raise HTTPException(400, "A down payment cannot be voided. Cancel the contract instead.")
    if payment.contract.status in CLOSED:
        raise HTTPException(400, f"Receipts of a {payment.contract.status} contract cannot be voided.")
    if payment.kind == "opening":
        raise HTTPException(400, "An imported opening balance cannot be voided.")
    if db.scalar(select(Settlement.id).where(Settlement.payment_id == payment.id)):
        raise HTTPException(400, "An early settlement receipt cannot be voided.")
    if payment.method == "cash":
        ensure_open(db, payment.branch_id, payment.paid_on)
    for a in payment.allocations:
        inst = db.get(Installment, a.installment_id)
        inst.paid -= a.principal
        inst.late_fee_paid -= a.late_fee
    payment.voided, payment.void_reason = True, reason
    refresh_status(payment.contract)
