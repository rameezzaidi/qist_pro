"""Markup / interest and due-date rules chosen by the company admin."""
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import today
from ..models import PricingPolicy, User
from . import schedule


def policy(db: Session, tenant_id: int) -> PricingPolicy:
    """Saved rules, or the defaults (not stored until the admin saves)."""
    return db.get(PricingPolicy, tenant_id) or PricingPolicy(
        tenant_id=tenant_id, charge_type="flat", rate=20, plan_rates="", min_down_percent=0, max_count=120,
        due_day=0, staff_change_rate=True, staff_change_due=True)


def parse_plan_rates(text: str) -> dict[int, float]:
    rates = {}
    for line in text.replace(",", "\n").splitlines():
        if not line.strip():
            continue
        try:
            count, rate = line.split("=")
            count, rate = int(count), float(rate)
        except ValueError:
            raise HTTPException(400, f"Write plan rates like 6=15 (installments=rate). Problem: {line.strip()}")
        if not 1 <= count <= 120 or not 0 <= rate <= 300:
            raise HTTPException(400, f"Plan rate is out of range: {line.strip()}")
        rates[count] = rate
    return rates


def months(count: int, frequency: str) -> float:
    return count * {"monthly": 1, "fortnightly": 0.5, "weekly": 12 / 52}[frequency]


def percent(p: PricingPolicy, count: int, frequency: str) -> float:
    """Total charge on the financed amount for a sale with this many installments."""
    rate = parse_plan_rates(p.plan_rates).get(count, p.rate)
    if p.charge_type == "monthly":
        rate = rate * months(count, frequency)
    return min(round(rate, 2), 300)


def first_due(p: PricingPolicy, frequency: str) -> date:
    day = today()
    if frequency != "monthly":
        return day + timedelta(days=7 if frequency == "weekly" else 14)
    due = schedule.add_months(day, 1)
    return due.replace(day=p.due_day) if p.due_day else due


def apply(db: Session, data, user: User):
    """Enforces the rules on a new sale; locked values are replaced for staff."""
    p = policy(db, user.tenant_id)
    if user.role == "admin":
        return
    if not p.staff_change_rate:
        data.markup_percent = percent(p, data.count, data.frequency)
    if not p.staff_change_due:
        data.first_due = first_due(p, data.frequency)
    if data.count > p.max_count:
        raise HTTPException(400, f"Only the admin can give more than {p.max_count} installments.")
    if data.down_payment < int(data.cash_price * p.min_down_percent / 100):
        raise HTTPException(400, f"Down payment must be at least {p.min_down_percent:g}% of the price.")
