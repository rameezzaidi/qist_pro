"""Contract by contract: principal, markup, what is still owed and how much profit has been earned.

Profit is "realised" in proportion to the money received (installment method): a contract with 40 %
of its price collected has earned 40 % of its profit.
"""
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Allocation, Contract, Payment, SaleReturn, Settlement, StockMovement
from ..routers.common import scope


def report(db: Session, user, branch_id=None) -> dict:
    def rows(model, *where):
        return db.scalars(scope(select(model), model, user, branch_id).where(*where)).all()

    contracts = rows(Contract, Contract.status.notin_(("pending", "rejected", "cancelled")))
    fees = dict(db.execute(select(Allocation.payment_id, func.sum(Allocation.late_fee))
                           .join(Payment, Payment.id == Allocation.payment_id)
                           .where(Payment.tenant_id == user.tenant_id).group_by(Allocation.payment_id)).all())
    paid, late, imported = defaultdict(int), defaultdict(int), set()
    for p in rows(Payment, Payment.voided.is_(False)):
        fee = fees.get(p.id, 0) or 0
        paid[p.contract_id] += p.amount - fee
        late[p.contract_id] += fee
        if p.kind == "opening":
            imported.add(p.contract_id)
    costs = {m.contract_id: m.unit_cost for m in rows(StockMovement, StockMovement.kind == "sale") if m.unit_cost}
    discounts = dict(db.execute(select(Settlement.contract_id, func.sum(Settlement.discount))
                                .where(Settlement.tenant_id == user.tenant_id).group_by(Settlement.contract_id)).all())
    refunds = {r.contract_id: r for r in rows(SaleReturn, SaleReturn.status == "approved")}

    out, total = [], defaultdict(int)
    for c in contracts:
        returned = c.status == "returned"
        cost = None if c.id in imported else costs.get(c.id)
        markup = c.total_price - c.cash_price
        collected = paid[c.id]
        outstanding = sum(i.amount - i.paid for i in c.installments) if c.status == "active" else 0
        line = {"id": c.id, "number": c.number, "customer": c.customer.name, "item": c.item, "status": c.status,
                "cash_price": c.cash_price, "cost": cost, "markup": markup, "total": c.total_price,
                "discount": discounts.get(c.id, 0), "collected": collected, "outstanding": outstanding,
                "late_fees": late[c.id], "profit": None, "realised": None, "unrealised": None,
                "realised_markup": 0}
        if returned:
            r = refunds.get(c.id)
            kept = collected - (r.refund_amount if r else 0)
            loss = cost or 0 if r and r.condition == "damaged" else 0
            line |= {"markup": 0, "profit": kept - loss, "realised": kept - loss, "unrealised": 0}
        else:
            share = min(collected / c.total_price, 1) if c.total_price else 0
            line["realised_markup"] = round(markup * share)
            if cost is not None:
                profit = c.total_price - cost
                line |= {"profit": profit, "realised": round(profit * share),
                         "unrealised": profit - round(profit * share)}
        out.append(line)
        if not returned:
            for k in ("cash_price", "markup", "total", "realised_markup"):
                total[k] += line[k]
        for k in ("collected", "outstanding", "late_fees", "discount"):
            total[k] += line[k]
        for k in ("profit", "realised", "unrealised"):
            total[k] += line[k] or 0
        total["unknown_cost"] += 1 if line["profit"] is None else 0
    total["contracts"] = len(out)
    out.sort(key=lambda x: -x["id"])
    return {"total": total, "rows": out}
