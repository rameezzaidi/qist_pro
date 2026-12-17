"""Turns the earlier Roman Urdu default messages already saved in a database into English.

Only exact old default or demo texts are changed; anything you wrote yourself stays as it is.
"""
import re

from sqlalchemy import select

from ..database import SessionLocal
from ..models import (DEFAULT_TEMPLATES, CompanyOption, Complaint, ComplaintNote, Reminder, Tenant, Visit)

OLD = {'upcoming': 'Assalam o Alaikum {name}, aap ki qist Rs {amount} ({item}) {due_date} ko due hai. - {company}', 'due': 'Assalam o Alaikum {name}, aap ki qist Rs {amount} ({item}) aaj due hai. Barah-e-karam ada karein. - {company}', 'overdue': 'Assalam o Alaikum {name}, aap ki qist Rs {amount} ({item}) {due_date} se baqaya hai. Jald ada karein. - {company}'}
TEXTS = {'Salary ke baad dega': 'Will pay after salary', 'AC cooling nahi kar raha': 'AC is not cooling', 'Mobile battery jaldi khatam': 'Mobile battery drains quickly', 'Delivery late hui': 'Delivery was late', 'Receipt WhatsApp par nahi mili': 'Receipt not received on WhatsApp', 'Customer se baat ho gayi': 'Spoke with the customer'}
PAY_OLD = 'Payment ke baad transaction ID yahan submit karein.'
PAY_NEW = 'After paying, submit your transaction ID here.'


def pattern(template: str) -> str:
    parts = re.split(r"\{(\w+)\}", template)
    return "".join(f"(?P<{p}>.*?)" if i % 2 else re.escape(p) for i, p in enumerate(parts))


def apply():
    with SessionLocal() as db:
        for tenant in db.scalars(select(Tenant)):
            for kind, old in OLD.items():
                if getattr(tenant, "tpl_" + kind) == old:
                    setattr(tenant, "tpl_" + kind, DEFAULT_TEMPLATES[kind])
        for reminder in db.scalars(select(Reminder).where(Reminder.status.in_(("pending", "failed")))):
            match = re.fullmatch(pattern(OLD[reminder.kind]), reminder.message)
            if match:
                reminder.message = DEFAULT_TEMPLATES[reminder.kind].format(**match.groupdict())
        for option in db.scalars(select(CompanyOption)):
            option.pay_instructions = option.pay_instructions.replace(PAY_OLD, PAY_NEW)
        for model, field in ((Visit, "note"), (Complaint, "subject"), (ComplaintNote, "note")):
            for item in db.scalars(select(model).where(getattr(model, field).in_(TEXTS))):
                setattr(item, field, TEXTS[getattr(item, field)])
        db.commit()
