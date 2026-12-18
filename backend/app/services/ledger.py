"""Double-entry books built from the business records.

For every source record (sale, receipt, stock movement, expense ...) we work out what the books
should say about it, compare that with what has already been posted, and post only the difference.
So a void, return or price change shows up as a new correcting entry, old entries never change,
and data that existed before this feature is picked up automatically.
"""
import threading
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import today
from ..models import (Allocation, CashClosing, Contract, Expense, JournalEntry, JournalLine, Payment, SaleReturn,
                      Settlement, StockMovement, SupplierEntry, Tenant)

CASH, BANK, RECEIVABLE, STOCK, CLEARING, BRANCH_STOCK = "1000", "1010", "1100", "1200", "1210", "1220"
PAYABLE, HELD = "2000", "2200"
EQUITY, HANDED = "3000", "3100"
SALES, LATE_FEES, KEPT = "4000", "4100", "4200"
COGS, DISCOUNT, EXPENSES, STOCK_LOSS, CASH_DIFF = "5000", "5100", "5200", "5300", "5400"

ACCOUNTS = {
    CASH: ("Cash in hand", "Asset"), BANK: ("Bank and mobile wallets", "Asset"),
    RECEIVABLE: ("Installments receivable", "Asset"), STOCK: ("Stock (inventory)", "Asset"),
    CLEARING: ("Stock added without supplier bill", "Equity"), BRANCH_STOCK: ("Stock moved between branches", "Asset"),
    PAYABLE: ("Supplier payables", "Liability"), HELD: ("Money held for cancelled sales", "Liability"),
    EQUITY: ("Opening balances", "Equity"), HANDED: ("Cash handed over to owner", "Equity"),
    SALES: ("Installment sales", "Income"), LATE_FEES: ("Late fee income", "Income"),
    KEPT: ("Kept from returned sales", "Income"),
    COGS: ("Cost of goods sold", "Expense"), DISCOUNT: ("Early settlement discounts", "Expense"),
    EXPENSES: ("Shop expenses", "Expense"), STOCK_LOSS: ("Stock damage / shortage", "Expense"),
    CASH_DIFF: ("Cash short / over", "Expense"),
}

_one_at_a_time = threading.Lock()


def money_account(method: str) -> str:
    return CASH if method in ("cash", "") else BANK


def wanted(db: Session, tenant_id: int) -> dict:
    """source -> (branch_id, day, memo, {account: amount}); debit is positive, credit negative."""
    out = {}

    def put(source, branch_id, day, memo, lines):
        lines = {a: v for a, v in lines.items() if v}
        if lines:
            assert sum(lines.values()) == 0, f"unbalanced {source} {lines}"
            out[source] = (branch_id, day, memo[:200], lines)

    def rows(model):
        return db.scalars(select(model).where(model.tenant_id == tenant_id)).all()

    payments = rows(Payment)
    fees = dict(db.execute(select(Allocation.payment_id, func.sum(Allocation.late_fee))
                           .join(Payment, Payment.id == Allocation.payment_id)
                           .where(Payment.tenant_id == tenant_id).group_by(Allocation.payment_id)).all())
    principal_paid, opening_paid = defaultdict(int), defaultdict(int)
    for p in payments:
        if p.voided:
            continue
        fee = fees.get(p.id, 0) or 0
        principal = p.amount - fee
        principal_paid[p.contract_id] += principal
        if p.kind == "opening":
            opening_paid[p.contract_id] += principal
            put(f"pay:{p.id}", p.branch_id, p.paid_on, f"Paid before import {p.receipt_no}",
                {EQUITY: p.amount, RECEIVABLE: -p.amount})
        else:
            put(f"pay:{p.id}", p.branch_id, p.paid_on, f"Receipt {p.receipt_no}",
                {money_account(p.method): p.amount, RECEIVABLE: -principal, LATE_FEES: -fee})

    imported = {p.contract_id for p in payments if p.kind == "opening"}
    discounts = dict(db.execute(select(Settlement.contract_id, func.sum(Settlement.discount))
                                .where(Settlement.tenant_id == tenant_id).group_by(Settlement.contract_id)).all())
    contracts = {c.id: c for c in rows(Contract)}
    returns = {r.contract_id: r for r in rows(SaleReturn) if r.status == "approved"}
    for c in contracts.values():
        if c.status in ("pending", "rejected"):
            continue
        total, discount = c.total_price, discounts.get(c.id, 0)
        if c.id in imported:
            sale = {RECEIVABLE: total, EQUITY: -total}
        else:
            sale = {RECEIVABLE: total, SALES: -(total + discount), DISCOUNT: discount}
        put(f"sale:{c.id}", c.branch_id, c.sale_date, f"Sale {c.number}", sale)
        if c.status not in ("cancelled", "returned"):
            continue
        # what should remain once the sale is undone: the money received, and where it went
        paid, before = principal_paid[c.id], opening_paid[c.id]
        keep = defaultdict(int, {RECEIVABLE: paid, EQUITY: -before})
        r = returns.get(c.id)
        if c.status == "returned" and r:
            keep[CASH] -= r.refund_amount
            keep[KEPT] -= paid - before - r.refund_amount
            day, memo = r.decided_on, f"Return {r.number} of {c.number}"
        else:
            keep[HELD] -= paid - before
            day, memo = c.sale_date, f"Cancelled sale {c.number}"
        undo = {a: keep[a] - sale.get(a, 0) for a in set(keep) | set(sale)}
        put(f"undo:{c.id}", c.branch_id, day, memo, undo)

    for m in rows(StockMovement):
        value = m.qty * m.unit_cost
        contract = contracts.get(m.contract_id)
        if contract and contract.status in ("pending", "rejected"):
            continue
        other = {"sale": COGS, "return": COGS, "cancel": COGS, "purchase": CLEARING, "adjust": STOCK_LOSS,
                 "transfer": BRANCH_STOCK}[m.kind]
        put(f"stock:{m.id}", m.branch_id, m.at.date(), f"Stock {m.kind} {m.qty:+d}. {m.note}".strip(),
            {STOCK: value, other: -value})

    for e in rows(SupplierEntry):
        lines = {CLEARING: e.amount, PAYABLE: -e.amount} if e.kind == "purchase" else \
            {PAYABLE: e.amount, money_account(e.method): -e.amount}
        put(f"sup:{e.id}", e.branch_id, e.day, f"Supplier {e.kind}. {e.note}".strip(), lines)
    for e in rows(Expense):
        put(f"exp:{e.id}", e.branch_id, e.spent_on, f"Expense: {e.category}", {EXPENSES: e.amount, CASH: -e.amount})
    for c in rows(CashClosing):
        put(f"close:{c.id}", c.branch_id, c.day, "Cash closing",
            {CASH: c.difference - c.handed_over, CASH_DIFF: -c.difference, HANDED: c.handed_over})
    return out


def sync(db: Session, tenant_id: int) -> int:
    """Brings the books up to date and returns how many entries were posted."""
    with _one_at_a_time:
        db.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
        posted, last = defaultdict(lambda: defaultdict(int)), {}
        query = select(JournalEntry.source, JournalEntry.branch_id, JournalLine.account,
                       func.sum(JournalLine.debit - JournalLine.credit)) \
            .join(JournalLine, JournalLine.entry_id == JournalEntry.id) \
            .where(JournalEntry.tenant_id == tenant_id) \
            .group_by(JournalEntry.source, JournalEntry.branch_id, JournalLine.account)
        for source, branch_id, account, value in db.execute(query):
            posted[(source, branch_id)][account] += value
            last[source] = branch_id
        target = wanted(db, tenant_id)
        keys = {(source, v[0]) for source, v in target.items()} | set(posted)
        count = 0
        for source, branch_id in sorted(keys):
            new = target.get(source)
            goal = new[3] if new and new[0] == branch_id else {}
            have = posted.get((source, branch_id), {})
            diff = {a: goal.get(a, 0) - have.get(a, 0) for a in set(goal) | set(have)}
            diff = {a: v for a, v in diff.items() if v}
            if not diff:
                continue
            seen = source in last
            # a cancellation has no date of its own: if the sale was already in the books, date it today
            late = source.startswith("undo:") and new and new[2].startswith("Cancelled") \
                and "sale:" + source.split(":")[1] in last
            day = today() if seen or late else new[1]
            memo = (f"Correction: {new[2]}" if new else f"Reversal of {source}") if seen else new[2]
            db.add(JournalEntry(tenant_id=tenant_id, branch_id=branch_id, day=day, source=source, memo=memo[:200],
                                lines=[JournalLine(account=a, debit=max(v, 0), credit=max(-v, 0))
                                       for a, v in sorted(diff.items(), key=lambda x: -x[1])]))
            count += 1
        db.commit()
        return count
