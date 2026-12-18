"""Ledger, trial balance and contract profitability (admin only)."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import today
from ..database import get_db
from ..models import Branch, JournalEntry, JournalLine, User
from ..security import admin_user
from ..services import ledger, profitability

router = APIRouter(prefix="/api/accounting", tags=["accounting"])


def filtered(query, user: User, branch_id: int | None):
    query = query.where(JournalEntry.tenant_id == user.tenant_id)
    return query.where(JournalEntry.branch_id == branch_id) if branch_id else query


@router.get("/trial-balance")
def trial_balance(as_of: date | None = None, branch_id: int | None = None, user: User = Depends(admin_user),
                  db: Session = Depends(get_db)):
    ledger.sync(db, user.tenant_id)
    day = as_of or today()
    query = select(JournalLine.account, func.sum(JournalLine.debit - JournalLine.credit)) \
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id).where(JournalEntry.day <= day) \
        .group_by(JournalLine.account)
    balances = dict(db.execute(filtered(query, user, branch_id)).all())
    rows = [{"account": code, "name": name, "type": kind, "debit": max(balances.get(code, 0), 0),
             "credit": max(-balances.get(code, 0), 0)}
            for code, (name, kind) in ledger.ACCOUNTS.items() if balances.get(code)]
    debit, credit = sum(r["debit"] for r in rows), sum(r["credit"] for r in rows)
    return {"as_of": day, "rows": rows, "debit": debit, "credit": credit, "balanced": debit == credit,
            "accounts": [{"code": c, "name": n} for c, (n, _) in ledger.ACCOUNTS.items()]}


@router.get("/journal")
def journal(start: date | None = None, end: date | None = None, account: str = "", branch_id: int | None = None,
            user: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Without an account: the day book. With one: that account's ledger with a running balance."""
    ledger.sync(db, user.tenant_id)
    end = end or today()
    start = start or end.replace(day=1)
    if start > end:
        raise HTTPException(400, "Start date is after end date.")
    if account and account not in ledger.ACCOUNTS:
        raise HTTPException(404, "Account not found.")
    branches = dict(db.execute(select(Branch.id, Branch.name).where(Branch.tenant_id == user.tenant_id)).all())
    query = select(JournalEntry, JournalLine).join(JournalLine, JournalLine.entry_id == JournalEntry.id) \
        .where(JournalEntry.day >= start, JournalEntry.day <= end).order_by(JournalEntry.day, JournalEntry.id,
                                                                           JournalLine.id)
    opening = 0
    if account:
        query = query.where(JournalLine.account == account)
        before = select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)) \
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id) \
            .where(JournalLine.account == account, JournalEntry.day < start)
        opening = db.scalar(filtered(before, user, branch_id))
    balance, rows = opening, []
    for entry, line in db.execute(filtered(query, user, branch_id)):
        balance += line.debit - line.credit
        rows.append({"id": line.id, "entry": entry.id, "day": entry.day, "memo": entry.memo,
                     "branch": branches.get(entry.branch_id, ""), "account": line.account,
                     "name": ledger.ACCOUNTS[line.account][0], "debit": line.debit, "credit": line.credit,
                     "balance": balance if account else None})
    limit = 5000
    return {"start": start, "end": end, "opening": opening, "closing": balance, "rows": rows[-limit:],
            "truncated": len(rows) > limit, "debit": sum(r["debit"] for r in rows),
            "credit": sum(r["credit"] for r in rows)}


@router.get("/profitability")
def contract_profitability(branch_id: int | None = None, user: User = Depends(admin_user),
                           db: Session = Depends(get_db)):
    return profitability.report(db, user, branch_id)
