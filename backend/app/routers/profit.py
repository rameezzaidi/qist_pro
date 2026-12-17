"""Profit and loss. Profit on a sale is counted on the sale date (price including markup minus cost)."""
from collections import defaultdict
from datetime import date, datetime, time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import today
from ..database import get_db
from ..models import Allocation, Branch, Contract, Expense, Payment, SaleReturn, StockMovement, User
from ..security import admin_user
from .common import scope

router = APIRouter(prefix="/api", tags=["profit"])
NOT_A_SALE = ("cancelled", "returned", "pending", "rejected")


@router.get("/profit")
def profit(date_from: date | None = None, date_to: date | None = None, branch_id: int | None = None,
           user: User = Depends(admin_user), db: Session = Depends(get_db)):
    end = date_to or today()
    start = date_from or end.replace(day=1)
    if start > end:
        raise HTTPException(400, "Start date is after end date.")

    def run(model, *where):
        return db.scalars(scope(select(model), model, user, branch_id).where(*where)).all()

    branches = {b.id: b.name for b in db.scalars(select(Branch).where(Branch.tenant_id == user.tenant_id))}
    imported = set(db.scalars(select(Payment.contract_id).where(Payment.tenant_id == user.tenant_id,
                                                                Payment.kind == "opening")))
    sale_costs = {m.contract_id: m for m in run(StockMovement, StockMovement.kind == "sale")}
    lines = defaultdict(lambda: {"units": 0, "sales": 0, "cost": 0, "profit": 0})
    by_month, by_branch, by_product = (lines.copy() for _ in range(3))
    total = {"units": 0, "sales": 0, "cost": 0, "profit": 0}
    unknown = {"count": 0, "sales": 0}
    for c in run(Contract, Contract.status.notin_(NOT_A_SALE), Contract.sale_date >= start, Contract.sale_date <= end):
        if c.id in imported:
            continue
        movement = sale_costs.get(c.id)
        if not movement or not movement.unit_cost:
            unknown["count"] += 1
            unknown["sales"] += c.total_price
            continue
        values = {"units": 1, "sales": c.total_price, "cost": movement.unit_cost,
                  "profit": c.total_price - movement.unit_cost}
        for line in (total, by_month[c.sale_date.strftime("%Y-%m")], by_branch[branches[c.branch_id]],
                     by_product[movement.product.name]):
            for key, value in values.items():
                line[key] += value

    late_q = select(func.coalesce(func.sum(Allocation.late_fee), 0)).join(Payment).join(
        Contract, Contract.id == Payment.contract_id).where(
        Payment.tenant_id == user.tenant_id, Payment.voided.is_(False), Payment.paid_on >= start,
        Payment.paid_on <= end, Contract.status.notin_(NOT_A_SALE))
    only = user.branch_id or branch_id
    if only:
        late_q = late_q.where(Payment.branch_id == only)
    late_fees = db.scalar(late_q)

    kept, damaged = 0, 0
    for r in run(SaleReturn, SaleReturn.status == "approved", SaleReturn.decided_on >= start,
                 SaleReturn.decided_on <= end):
        kept += sum(p.amount for p in r.contract.payments if not p.voided and p.kind != "opening") - r.refund_amount
        if r.condition == "damaged" and r.contract_id in sale_costs:
            damaged += sale_costs[r.contract_id].unit_cost

    adjustments = run(StockMovement, StockMovement.kind == "adjust",
                      StockMovement.at >= datetime.combine(start, time.min),
                      StockMovement.at <= datetime.combine(end, time.max))
    stock_loss = -sum(m.qty * m.unit_cost for m in adjustments)
    expenses = defaultdict(int)
    for e in run(Expense, Expense.spent_on >= start, Expense.spent_on <= end):
        expenses[e.category] += e.amount

    net = total["profit"] + late_fees + kept - damaged - stock_loss - sum(expenses.values())
    named = lambda data: [{"name": k} | v for k, v in data.items()]
    return {"date_from": start, "date_to": end, "sales": total, "late_fees": late_fees, "kept_from_returns": kept,
            "damaged_returns": damaged, "stock_loss": stock_loss, "expenses": sum(expenses.values()),
            "expense_lines": [{"name": k, "amount": v} for k, v in sorted(expenses.items(), key=lambda x: -x[1])],
            "net": net, "unknown_cost": unknown,
            "by_month": sorted(named(by_month), key=lambda x: x["name"]),
            "by_branch": sorted(named(by_branch), key=lambda x: -x["profit"]),
            "by_product": sorted(named(by_product), key=lambda x: -x["profit"])}
