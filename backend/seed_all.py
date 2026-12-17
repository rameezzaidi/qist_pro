"""Demo data for every module. Adds to the demo company (admin@alnoor.pk) only and deletes nothing.

    python seed_all.py
"""
import base64
import random
import struct
import warnings
import zlib
from datetime import timedelta

warnings.filterwarnings("ignore")

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import BASE_DIR, today
from app.database import SessionLocal
from app.main import app
from app.models import (Branch, CashClosing, Contract, Customer, CustomerProfile, Expense, Payment, PaymentClaim,
                        Product, Supplier, Tenant, User)
from app.security import create_token, hash_password
from app.services import backup, importer, schedule
import seed_products

MARKER = "42101-5000001-1"
NAMES = ["Muhammad Bilal", "Ayesha Siddiqui", "Imran Qureshi", "Sadia Noor", "Faisal Mahmood", "Hina Aslam",
         "Rashid Khan", "Nida Farooq", "Junaid Ahmed", "Farah Naz", "Salman Sheikh", "Rabia Iqbal",
         "Adnan Siddiqui", "Mehwish Ali", "Waseem Akram", "Kiran Shah"]
AREAS = ["Saddar", "Gulshan-e-Iqbal", "Nazimabad", "Korangi", "Malir", "North Karachi"]
client = TestClient(app)


def header(user):
    return {"Authorization": "Bearer " + create_token(user)}


def call(method, path, who, body=None):
    response = client.request(method, "/api" + path, headers=who, json=body)
    if response.status_code != 200:
        raise SystemExit(f"Stopped: {path} -> {response.status_code} {response.text[:300]}")
    return response.json()


def png(color) -> str:
    """A plain coloured rectangle used as a placeholder document."""
    w, h = 480, 300
    raw = b"".join(b"\x00" + bytes(color) * w for _ in range(h))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")).decode()


def months_ago(n):
    return schedule.due_date(today(), -n, "monthly")


def main():
    random.seed(7)
    with SessionLocal() as db:
        admin_user = db.scalar(select(User).where(User.email == "admin@alnoor.pk"))
        if not admin_user:
            raise SystemExit("Demo company not found. Run seed_demo.py first.")
        tid = admin_user.tenant_id
        if db.scalar(select(Customer.id).where(Customer.tenant_id == tid, Customer.cnic == MARKER)):
            raise SystemExit("Demo data for every module already exists; nothing changed.")
        if db.scalar(select(CashClosing.id).where(CashClosing.tenant_id == tid, CashClosing.day == today())):
            raise SystemExit("Today's cash is already closed. Press 'Reopen' in Cash Closing, then run again.")
    if backup.available():
        print("Creating a backup first:", backup.create())
    seed_products.seed()

    with SessionLocal() as db:
        admin_user = db.scalar(select(User).where(User.email == "admin@alnoor.pk"))
        admin = header(admin_user)
        branches = db.scalars(select(Branch).where(Branch.tenant_id == tid, Branch.active.is_(True))
                              .order_by(Branch.id)).all()
        # staff: one accountant and one recovery officer per branch where missing
        staff = {}
        for n, branch in enumerate(branches[:2]):
            for role, email, password, name in [
                    ("accountant", "accounts@alnoor.pk" if n == 0 else f"accounts{n + 1}@alnoor.pk", "Account@123", "Accountant"),
                    ("recovery", "officer@alnoor.pk" if n == 0 else f"officer{n + 1}@alnoor.pk", "Officer@123", "Recovery Officer")]:
                user = db.scalar(select(User).where(User.tenant_id == tid, User.role == role, User.branch_id == branch.id,
                                                    User.active.is_(True)))
                if not user and not db.scalar(select(User.id).where(User.email == email)):
                    user = User(tenant_id=tid, branch_id=branch.id, name=f"{name} {branch.name}", email=email,
                                role=role, password_hash=hash_password(password))
                    db.add(user)
                    db.commit()
                if user:
                    staff[role, branch.id] = user
        branch_ids = [b.id for b in branches[:2]]

    # settings
    call("PUT", "/options", admin, {"approval_limit": 150000, "settle_discount": 50,
                                    "pay_instructions": "Easypaisa / JazzCash: 0300-0000000 (demo number)\n"
                                                        "After paying, submit your transaction ID here."})

    customers = []
    for i, name in enumerate(NAMES):
        branch = branch_ids[i % len(branch_ids)]
        customers.append(call("POST", "/customers", admin, {
            "branch_id": branch, "name": name, "father_name": "Abdul " + name.split()[-1],
            "cnic": f"42101-50000{i + 1:02d}-{(i % 9) + 1}", "phone": f"0300-55500{i + 1:02d}",
            "address": f"House {10 + i}, {AREAS[i % len(AREAS)]}, Karachi",
            "guarantor_name": NAMES[(i + 5) % len(NAMES)], "guarantor_cnic": f"42101-60000{i + 1:02d}-1",
            "guarantor_phone": f"0321-55500{i + 1:02d}"}) | {"branch_id": branch})

    def product_for(branch, maximum=130000, skip=("MOB-101", "MOB-102")):
        items = call("GET", f"/products?branch_id={branch}", admin)
        choices = [p for p in items if p["active"] and p["stock"] > 1 and p["sale_price"] <= maximum and p["sku"] not in skip]
        return random.choice(choices or [p for p in items if p["stock"] > 0])

    def sell(customer, who=None, product=None, **extra):
        product = product or product_for(customer["branch_id"])
        price = product["sale_price"]
        body = {"customer_id": customer["id"], "product_id": product["id"], "cash_price": price, "markup_percent": 20,
                "down_payment": round(price * 0.2, -2), "count": 10, "first_due": str(schedule.due_date(today(), 1, "monthly"))}
        return call("POST", "/contracts", who or admin, body | extra)

    def pay(contract_id, amount, method="cash", on=None):
        receipt = call("POST", f"/contracts/{contract_id}/payments", admin, {"amount": int(amount), "method": method})
        if on:
            with SessionLocal() as db:
                db.get(Payment, receipt["id"]).paid_on = on
                db.commit()

    # history: (months ago, installments already paid). Paid < due months = defaulter.
    history = [(5, 5), (4, 1), (4, 4), (3, 0), (3, 3), (2, 2), (2, 0), (1, 1), (1, 0), (0, 0)]
    old = []
    for customer, (age, paid) in zip(customers, history):
        c = sell(customer, down_payment=0)
        sold_on = months_ago(age)
        with SessionLocal() as db:
            row = db.get(Contract, c["id"])
            row.sale_date, row.first_due = sold_on, schedule.due_date(sold_on, 1, row.frequency)
            for inst in row.installments:
                inst.due_date = schedule.due_date(row.first_due, inst.seq - 1, row.frequency)
            db.commit()
            rows = [(i.amount, i.due_date) for i in row.installments]
        for amount, due in rows[:paid]:
            pay(c["id"], amount, random.choice(["bank", "easypaisa", "jazzcash"]), on=min(due, today()))
        old.append(c)

    # today's collections
    for c in (old[0], old[2], old[4]):
        detail = call("GET", f"/contracts/{c['id']}", admin)
        nxt = next(i for i in detail["installments"] if i["balance"] > 0)
        pay(c["id"], nxt["balance"])

    # IMEI stock through supplier, then one sale with IMEI
    with SessionLocal() as db:
        supplier = db.scalar(select(Supplier.id).where(Supplier.tenant_id == tid, Supplier.name == "Mobile Traders"))
        phone = db.scalar(select(Product).where(Product.tenant_id == tid, Product.sku == "MOB-101"))
        phone_id, phone_cost = phone.id, phone.cost_price
    for n, branch in enumerate(branch_ids):
        serials = "\n".join(f"DEMO-IMEI-{n + 1}{k:02d}" for k in range(1, 6))
        call("POST", "/stock/in", admin, {"product_id": phone_id, "branch_id": branch, "qty": 5, "unit_cost": phone_cost,
                                          "supplier_id": supplier, "serials": serials, "note": "Invoice INV-" + str(101 + n)})
    call("POST", f"/suppliers/{supplier}/entries", admin, {"branch_id": branch_ids[0], "kind": "payment",
                                                          "amount": phone_cost * 6, "method": "bank", "note": "Part payment"})
    units = call("GET", f"/units?status=in_stock&branch_id={customers[10]['branch_id']}&product_id={phone_id}", admin)
    phones = call("GET", f"/products?branch_id={customers[10]['branch_id']}", admin)
    sell(customers[10], product=next(p for p in phones if p["id"] == phone_id), unit_id=next(u["id"] for u in units if u["serial"].endswith("01")))
    if len(branch_ids) > 1:
        call("POST", "/stock/transfer", admin, {"product_id": phone_id, "from_branch": branch_ids[0],
                                                "to_branch": branch_ids[1], "qty": 1, "serials": "DEMO-IMEI-102"})
    call("POST", "/stock/adjust", admin, {"product_id": phone_id, "branch_id": branch_ids[0], "qty": -1,
                                          "note": "Display damaged", "serials": "DEMO-IMEI-103"})

    # this month's new sales
    for customer in customers[:6]:
        sell(customer)

    # approval, cancel, returns, early settlement
    accountant = staff.get(("accountant", customers[12]["branch_id"]))
    if accountant:
        items = call("GET", f"/products?branch_id={customers[12]['branch_id']}", admin)
        big = next((p for p in items if p["sale_price"] > 200000 and p["stock"] > 0), None)
        if big:
            sell(customers[12], who=header(accountant), product=big)  # stays in Sale Approvals
    cancelled = sell(customers[13])
    call("POST", f"/contracts/{cancelled['id']}/cancel", admin, {"reason": "Customer changed mind"})
    for customer, approve in ((customers[14], True), (customers[15], False)):
        c = sell(customer)
        r = call("POST", "/returns", admin, {"contract_id": c["id"], "reason": "Item not required / colour issue",
                                            "condition": "resellable", "refund_amount": 0})
        if approve:
            call("POST", f"/returns/{r['id']}/decide", admin, {"approve": True, "note": "Item checked"})
    settled = sell(customers[11])
    quote = call("GET", f"/contracts/{settled['id']}/settlement", admin)
    call("POST", f"/contracts/{settled['id']}/settlement", admin, {"amount": quote["payable"], "method": "bank"})

    # complaints
    for n, (category, priority, subject, status) in enumerate([
            ("warranty", "high", "AC is not cooling", "open"), ("product", "medium", "Mobile battery drains quickly", "in_progress"),
            ("service", "low", "Delivery was late", "resolved"), ("payment", "medium", "Receipt not received on WhatsApp", "open")]):
        x = call("POST", "/complaints", admin, {"customer_id": old[n]["customer_id"], "contract_id": old[n]["id"],
                                                "category": category, "priority": priority, "subject": subject})
        if status != "open":
            call("PUT", f"/complaints/{x['id']}", admin, {"status": status, "priority": priority, "note": "Spoke with the customer"})

    # recovery: officers, follow-ups, blacklist
    late = call("GET", "/defaulters", admin)
    for n, person in enumerate(late):
        officer = staff.get(("recovery", person["branch_id"]))
        if officer:
            call("PUT", f"/customers/{person['id']}/officer", admin, {"officer_id": officer.id})
        outcome = ["promised", "not_available", "refused", "promised"][n % 4]
        visit = {"kind": "call" if n % 2 else "visit", "outcome": outcome, "note": "Demo follow-up"}
        if outcome == "promised":
            visit |= {"promise_date": str(today() + timedelta(days=3)), "promise_amount": 10000}
        call("POST", f"/customers/{person['id']}/visits", admin, visit)
    mine = [x for x in late if x["id"] in {c["id"] for c in customers}]
    if mine:
        call("PUT", f"/customers/{mine[-1]['id']}/blacklist", admin, {"blacklisted": True, "reason": "Demo: repeated default"})

    # documents and portal login
    for kind, color in (("photo", (200, 210, 255)), ("cnic_front", (200, 240, 220)), ("cnic_back", (250, 230, 200))):
        call("POST", f"/customers/{customers[0]['id']}/files", admin, {"kind": kind, "filename": f"demo-{kind}.png", "data": png(color)})
    with SessionLocal() as db:
        profile = db.get(CustomerProfile, customers[0]["id"]) or CustomerProfile(customer_id=customers[0]["id"], tenant_id=tid)
        profile.pin_hash, profile.pin_version = hash_password("123456"), (profile.pin_version or 0) + 1
        db.merge(profile)
        # online payments waiting for verification
        for n, c in enumerate((old[1], old[3], old[6])):
            row = db.get(Contract, c["id"])
            db.add(PaymentClaim(tenant_id=tid, branch_id=row.branch_id, contract_id=row.id, amount=5000 + n * 1000,
                                method=["easypaisa", "jazzcash", "bank"][n], reference=f"DEMO-TXN-{1001 + n}"))
        # expenses for the last three months
        for age in range(1, 3):
            for branch in branch_ids:
                for category, amount in (("Rent", 35000), ("Electricity", 9500), ("Salaries", 30000), ("Fuel", 4200)):
                    db.add(Expense(tenant_id=tid, branch_id=branch, category=category, amount=amount,
                                   spent_on=months_ago(age) - timedelta(days=2), note="Demo", created_by=admin_user.id))
        # closings for the two previous days (today stays open so that cash can still be received)
        for branch in branch_ids:
            if db.scalar(select(CashClosing.id).where(CashClosing.branch_id == branch)):
                continue
            opening = 10000
            for back in (2, 1):
                day = today() - timedelta(days=back)
                received = sum(p.amount for p in db.scalars(select(Payment).where(
                    Payment.branch_id == branch, Payment.paid_on == day, Payment.method == "cash", Payment.voided.is_(False))))
                cash_in = received or 18000
                counted = opening + cash_in - 1500 - (200 if back == 2 else 0)
                db.add(CashClosing(tenant_id=tid, branch_id=branch, day=day, opening=opening, cash_in=cash_in, cash_out=1500,
                                   counted=counted, handed_over=counted - 5000, difference=-200 if back == 2 else 0,
                                   note="Demo: change short" if back == 2 else "", closed_by="Demo"))
                opening = 5000
        db.commit()
    call("POST", "/reminders/run", admin)

    # platform owner: a second company with a renewal
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.role == "super_admin", User.active.is_(True)))
        exists = db.scalar(select(Tenant.id).where(Tenant.name == "Bismillah Traders (Demo)"))
    if owner and not exists and not exists_email("admin@bismillah.pk"):
        boss = header(owner)
        plans = call("GET", "/platform/plans", boss)
        company = call("POST", "/platform/tenants", boss, {"name": "Bismillah Traders (Demo)", "plan_id": plans[0]["id"], "months": 1,
                                                  "admin_name": "Demo Owner", "admin_email": "admin@bismillah.pk",
                                                  "admin_password": "Admin@123"})
        call("POST", f"/platform/tenants/{company['id']}/renew", boss, {"months": 3, "amount": plans[0]["price"] * 3, "note": "Demo renewal"})

    # sample file for the Excel Import screen
    with SessionLocal() as db:
        code = db.get(Branch, branch_ids[0]).code
    (BASE_DIR.parent / "import-sample.xlsx").write_bytes(importer.template(code))
    print("\nDemo data for every module is ready.")
    print(f"Portal: CNIC {MARKER}  PIN 123456")
    print("Sample file for Excel Import: import-sample.xlsx (in the project folder)")


def exists_email(email):
    with SessionLocal() as db:
        return bool(db.scalar(select(User.id).where(User.email == email)))


if __name__ == "__main__":
    main()
