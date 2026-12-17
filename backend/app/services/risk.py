"""Warns about, or blocks, risky buyers and guarantors (within one company)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import today
from ..models import Contract, Customer, CustomerProfile


def overdue_amount(db: Session, customer_id: int) -> int:
    contracts = db.scalars(select(Contract).where(Contract.customer_id == customer_id, Contract.status == "active"))
    return sum(i.balance for c in contracts for i in c.installments if i.due_date < today())


def check(db: Session, customer: Customer) -> dict:
    tid, warnings, blocked = customer.tenant_id, [], ""
    bad = db.execute(select(Customer, CustomerProfile).join(CustomerProfile, CustomerProfile.customer_id == Customer.id)
                     .where(Customer.tenant_id == tid, CustomerProfile.blacklisted.is_(True))).all()
    for person, info in bad:
        if person.id == customer.id:
            blocked = f"Customer is blacklisted: {info.blacklist_reason or 'no reason recorded'}"
        elif customer.guarantor_cnic and person.cnic == customer.guarantor_cnic:
            blocked = f"Guarantor {person.name} is a blacklisted customer."
    own = overdue_amount(db, customer.id)
    if own:
        warnings.append(f"Customer already has Rs {own:,} overdue.")
    others = db.scalars(select(Customer).where(Customer.tenant_id == tid, Customer.id != customer.id)).all()
    for other in others:
        same_guarantor = customer.guarantor_cnic and other.guarantor_cnic == customer.guarantor_cnic
        stood_for = other.guarantor_cnic and other.guarantor_cnic == customer.cnic
        if same_guarantor or stood_for:
            amount = overdue_amount(db, other.id)
            if amount:
                who = "Customer is guarantor of" if stood_for else "Same guarantor also stands for"
                warnings.append(f"{who} {other.name}, who has Rs {amount:,} overdue.")
    return {"blocked": blocked, "warnings": warnings}
