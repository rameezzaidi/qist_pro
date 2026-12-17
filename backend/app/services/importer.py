"""Excel import of existing customers and their running installments. All rows or nothing."""
import io
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import today
from ..models import Allocation, Branch, Contract, Customer, Installment, Payment, User
from . import payments, schedule

COLUMNS = ["branch_code", "name", "father_name", "cnic", "phone", "address", "guarantor_name", "guarantor_cnic",
           "guarantor_phone", "item", "total_price", "down_payment", "installments", "frequency", "first_due",
           "already_paid"]
MAX_ROWS = 2000


def template(branch_code: str) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Import"
    sheet.append(COLUMNS)
    sheet.append([branch_code, "Sample Name (delete this row)", "Father Name", "42101-1234567-1", "0300-1234567",
                  "Karachi", "Guarantor", "", "", "LED TV", 60000, 10000, 10, "monthly", date(2026, 6, 5), 25000])
    for n, name in enumerate(COLUMNS):
        sheet.column_dimensions[sheet.cell(1, n + 1).column_letter].width = max(len(name) + 4, 16)
    guide = book.create_sheet("Guide")
    for line in ["total_price: full price including markup, in whole rupees.",
                 "first_due: date of the very first installment (YYYY-MM-DD).",
                 "already_paid: installments paid so far, NOT counting the down payment.",
                 "frequency: monthly, fortnightly or weekly.",
                 "Leave item empty to import only the customer."]:
        guide.append([line])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else str(value).strip()


def whole(value, label) -> int:
    try:
        number = float(str(value or 0).replace(",", ""))
    except ValueError:
        raise ValueError(f"{label} must be a number")
    if number < 0 or number != int(number) or number > 1_000_000_000:
        raise ValueError(f"{label} must be a whole, positive amount")
    return int(number)


def as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(text(value))
    except ValueError:
        raise ValueError("first_due must be a date (YYYY-MM-DD)")


def read(raw: bytes) -> list[dict]:
    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    rows = book.worksheets[0].iter_rows(values_only=True)
    header = [text(h).lower() for h in next(rows, [])]
    missing = [c for c in ("branch_code", "name", "cnic", "phone") if c not in header]
    if missing:
        raise ValueError("Missing columns: " + ", ".join(missing))
    out = []
    for number, values in enumerate(rows, 2):
        if any(text(v) for v in values):
            out.append(dict(zip(header, values)) | {"_row": number})
        if len(out) > MAX_ROWS:
            raise ValueError(f"Import at most {MAX_ROWS} rows at a time.")
    return out


def run(db: Session, raw: bytes, user: User) -> dict:
    """Adds everything to the session. The caller commits only if there are no errors."""
    tid = user.tenant_id
    branches = {b.code: b for b in db.scalars(select(Branch).where(Branch.tenant_id == tid, Branch.active.is_(True)))}
    known = {c.cnic: c for c in db.scalars(select(Customer).where(Customer.tenant_id == tid))}
    room = user.tenant.plan.max_customers - db.scalar(select(func.count(Customer.id)).where(Customer.tenant_id == tid))
    errors, customers, contracts = [], 0, 0
    for data in read(raw):
        try:
            branch = branches.get(text(data.get("branch_code")).upper())
            if not branch:
                raise ValueError("unknown branch_code")
            name, cnic, phone = text(data.get("name")), text(data.get("cnic")), text(data.get("phone"))
            if len(name) < 2 or len(cnic) < 5 or len(phone) < 7:
                raise ValueError("name, cnic and phone are required")
            contract = None
            if text(data.get("item")):
                total, down = whole(data.get("total_price"), "total_price"), whole(data.get("down_payment"), "down_payment")
                count, paid = whole(data.get("installments"), "installments"), whole(data.get("already_paid"), "already_paid")
                frequency = text(data.get("frequency")).lower() or "monthly"
                if frequency not in schedule.FREQUENCIES:
                    raise ValueError("frequency must be monthly, fortnightly or weekly")
                if down >= total or not 1 <= count <= 120:
                    raise ValueError("check total_price, down_payment and installments")
                if paid > total - down:
                    raise ValueError("already_paid is more than the financed amount")
                first = as_date(data.get("first_due"))
                contract = (total, down, count, paid, frequency, first,
                            schedule.build(total - down, count, first, frequency))
            customer = known.get(cnic)
            if customer and customer.branch_id != branch.id:
                raise ValueError("this CNIC already belongs to another branch")
            if not customer:
                if room <= 0:
                    raise ValueError("plan customer limit reached")
                customer = Customer(tenant_id=tid, branch_id=branch.id, name=name, cnic=cnic, phone=phone,
                                    **{k: text(data.get(k)) for k in ("father_name", "address", "guarantor_name",
                                                                      "guarantor_cnic", "guarantor_phone")})
                db.add(customer)
                db.flush()
                known[cnic], room, customers = customer, room - 1, customers + 1
            if contract:
                add_contract(db, user, customer, branch, text(data.get("item")), *contract)
                contracts += 1
        except ValueError as e:
            errors.append(f"Row {data['_row']}: {e}")
    return {"customers": customers, "contracts": contracts, "errors": errors[:100]}


def add_contract(db, user, customer, branch, item, total, down, count, paid, frequency, first, rows):
    c = Contract(tenant_id=user.tenant_id, branch_id=branch.id, customer_id=customer.id, item=item[:150],
                 cash_price=total, total_price=total, down_payment=down, count=count, frequency=frequency,
                 sale_date=min(first, today()), first_due=first, created_by=user.id)
    for seq, due, amount in rows:
        # no retroactive late fee on history brought in from the old records
        c.installments.append(Installment(tenant_id=user.tenant_id, seq=seq, due_date=due, amount=amount,
                                          late_fee_done=due < today()))
    db.add(c)
    db.flush()
    c.number = f"{branch.code}-{c.id:05d}"

    def opening(amount, note):
        p = Payment(tenant_id=user.tenant_id, branch_id=branch.id, contract_id=c.id, amount=amount, kind="opening",
                    method="opening", note=note, paid_on=c.sale_date, received_by=user.id)
        payments._receipt(db, p, c)
        return p

    db.refresh(c, ["branch"])
    if down:
        opening(down, "Down payment before import")
    if paid:
        p, left = opening(paid, "Paid before import"), paid
        for inst in c.installments:
            part = min(left, inst.amount)
            if part:
                inst.paid, left = part, left - part
                p.allocations.append(Allocation(installment_id=inst.id, principal=part, late_fee=0))
    payments.refresh_status(c)
