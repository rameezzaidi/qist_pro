from .config import today
from .models import Contract, Installment, Payment, User
from .services.payments import CLOSED, outstanding


def row(obj, *exclude) -> dict:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in exclude}


def user_out(u: User) -> dict:
    return row(u, "password_hash", "token_version") | {"branch_name": u.branch.name if u.branch else None}


def inst_status(i: Installment) -> str:
    if i.balance == 0:
        return "paid"
    if i.contract.status in CLOSED:
        return i.contract.status
    if i.due_date < today():
        return "overdue"
    if i.due_date == today():
        return "due"
    return "partial" if i.paid else "upcoming"


def inst_out(i: Installment) -> dict:
    c = i.contract
    return row(i, "late_fee_done", "tenant_id") | {
        "balance": i.balance, "status": inst_status(i), "contract_number": c.number, "item": c.item,
        "customer": c.customer.name, "phone": c.customer.phone, "branch": c.branch.name}


def contract_out(c: Contract) -> dict:
    overdue = sum(i.balance for i in c.installments if i.due_date < today()) if c.status == "active" else 0
    nxt = next((i for i in c.installments if i.balance > 0), None) if c.status == "active" else None
    return row(c, "tenant_id") | {
        "customer": c.customer.name, "phone": c.customer.phone, "branch": c.branch.name,
        "outstanding": outstanding(c) if c.status not in CLOSED else 0, "overdue": overdue,
        "next_due": nxt.due_date if nxt else None,
        "paid_total": sum(p.amount for p in c.payments if not p.voided)}


def payment_out(p: Payment) -> dict:
    c = p.contract
    return row(p, "tenant_id") | {
        "customer": c.customer.name, "cnic": c.customer.cnic, "contract_number": c.number, "item": c.item,
        "branch": c.branch.name, "received_by_name": p.receiver.name}
