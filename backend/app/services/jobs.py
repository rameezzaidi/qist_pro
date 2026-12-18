"""Automatic daily work: late fees, reminder queue and delivery."""
import logging
import threading
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import JOB_INTERVAL_MINUTES, now, today
from ..database import SessionLocal
from ..models import Contract, Installment, Reminder, Tenant
from . import backup, ledger, notify

log = logging.getLogger("qistpro.jobs")
_lock = threading.Lock()


def open_installments(db: Session, tenant_id: int):
    return db.scalars(
        select(Installment).join(Contract)
        .where(Installment.tenant_id == tenant_id, Contract.status == "active",
               Installment.paid < Installment.amount)).all()


def apply_late_fees(db: Session, tenant: Tenant) -> int:
    if tenant.late_fee_type == "none" or tenant.late_fee_value <= 0:
        return 0
    cutoff, applied = today() - timedelta(days=tenant.grace_days), 0
    for inst in open_installments(db, tenant.id):
        if not inst.late_fee_done and inst.due_date < cutoff:
            if tenant.late_fee_type == "fixed":
                inst.late_fee = tenant.late_fee_value
            else:
                inst.late_fee = int((inst.amount - inst.paid) * tenant.late_fee_value / 100 + 0.5)
            inst.late_fee_done = True
            applied += 1
    db.commit()
    return applied


def queue_reminders(db: Session, tenant: Tenant) -> int:
    day, made = today(), 0
    for inst in open_installments(db, tenant.id):
        gap = (inst.due_date - day).days
        if 0 < gap <= tenant.remind_before_days:
            kind, for_date = "upcoming", inst.due_date
        elif gap == 0:
            kind, for_date = "due", inst.due_date
        elif gap < 0:
            # one reminder per repeat window, so a missed run is caught up without spamming
            step = max(tenant.overdue_repeat_days, 1)
            kind = "overdue"
            for_date = inst.due_date + timedelta(days=1 + ((-gap - 1) // step) * step)
        else:
            continue
        exists = db.scalar(select(Reminder.id).where(
            Reminder.installment_id == inst.id, Reminder.kind == kind, Reminder.for_date == for_date))
        if exists:
            continue
        contract = inst.contract
        template = {"upcoming": tenant.tpl_upcoming, "due": tenant.tpl_due, "overdue": tenant.tpl_overdue}[kind]
        values = {"name": contract.customer.name, "amount": f"{inst.balance:,}", "item": contract.item,
                  "due_date": f"{inst.due_date:%d-%b-%Y}", "company": tenant.name}
        for key, value in values.items():
            template = template.replace("{" + key + "}", value)
        db.add(Reminder(tenant_id=tenant.id, branch_id=contract.branch_id, installment_id=inst.id,
                        kind=kind, for_date=for_date, channel=tenant.reminder_channel,
                        phone=contract.customer.phone, message=template))
        try:
            db.commit()
            made += 1
        except IntegrityError:
            db.rollback()
    return made


def deliver(db: Session, reminder: Reminder) -> bool:
    inst = reminder.installment
    if inst.balance <= 0 or inst.contract.status != "active":
        reminder.status = "skipped"
    else:
        try:
            notify.send(reminder.channel, reminder.phone, reminder.message)
            reminder.status, reminder.sent_at, reminder.error = "sent", now(), ""
        except Exception as exc:  # network / provider errors are recorded, never crash the job
            reminder.status, reminder.error = "failed", str(exc)[:250]
    db.commit()
    return reminder.status == "sent"


def run_for_tenant(db: Session, tenant: Tenant) -> dict:
    with _lock:
        result = {"late_fees": apply_late_fees(db, tenant), "queued": 0, "sent": 0}
        if tenant.auto_reminders:
            result["queued"] = queue_reminders(db, tenant)
            if notify.configured(tenant.reminder_channel):
                pending = db.scalars(select(Reminder).where(
                    Reminder.tenant_id == tenant.id, Reminder.status == "pending")).all()
                result["sent"] = sum(deliver(db, r) for r in pending)
        return result


def run_all(with_backup: bool = True):
    try:
        if with_backup:
            backup.daily()
    except Exception:
        log.exception("Automatic backup failed")
    with SessionLocal() as db:
        for tenant in db.scalars(select(Tenant).where(Tenant.status == "active", Tenant.expires_at >= today())).all():
            try:
                run_for_tenant(db, tenant)
                ledger.sync(db, tenant.id)  # corrections are dated close to when they happened
            except Exception:
                db.rollback()
                log.exception("Scheduled job failed for tenant %s", tenant.id)


def start_scheduler() -> threading.Event:
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                run_all()
            except Exception:
                log.exception("Scheduler error")
            stop.wait(max(JOB_INTERVAL_MINUTES, 1) * 60)

    threading.Thread(target=loop, daemon=True, name="qist-scheduler").start()
    return stop
