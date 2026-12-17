from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CashClosing


def ensure_open(db: Session, branch_id: int, day: date):
    """Once a branch day is closed, no cash can be added to or removed from it."""
    if db.scalar(select(CashClosing.id).where(CashClosing.branch_id == branch_id, CashClosing.day == day)):
        raise HTTPException(400, f"Cash for {day:%d-%b-%Y} is already closed for this branch. Ask the admin to reopen it.")
