"""Demo data for trying the system. Never run this on a live database."""
import random
from datetime import timedelta

from sqlalchemy import select

from app.config import today
from app.database import Base, SessionLocal, engine
from app.models import (Branch, Contract, Customer, Expense, Installment, Payment, SubscriptionPayment, Tenant,
                        User, Plan)
from app.security import hash_password
from app.services import jobs, payments, schedule
import seed_extra
import seed_modules
from create_admin import ensure_plans

random.seed(7)
Base.metadata.create_all(engine)

with SessionLocal() as db:
    if db.scalar(select(User.id).limit(1)):
        raise SystemExit("Database is not empty; demo seed skipped.")
    ensure_plans(db)
    db.add(User(name="Platform Owner", email="super@qistpro.pk", role="super_admin",
                password_hash=hash_password("Super@123")))
    plan = db.scalar(select(Plan).where(Plan.name == "Business"))
    tenant = Tenant(name="Al-Noor Electronics", phone="021-34567890", address="Saddar, Karachi",
                    plan_id=plan.id, expires_at=schedule.add_months(today(), 6))
    db.add(tenant)
    db.flush()
    db.add(SubscriptionPayment(tenant_id=tenant.id, amount=36000, months=6, note="Demo", paid_on=today()))
    branches = [Branch(tenant_id=tenant.id, name="Saddar Branch", code="SDR", city="Karachi"),
                Branch(tenant_id=tenant.id, name="Gulshan Branch", code="GUL", city="Karachi")]
    db.add_all(branches)
    db.flush()
    admin = User(tenant_id=tenant.id, name="Imran Admin", email="admin@alnoor.pk", role="admin",
                 password_hash=hash_password("Admin@123"))
    acct = User(tenant_id=tenant.id, name="Sana Accountant", email="accounts@alnoor.pk", role="accountant",
                branch_id=branches[0].id, password_hash=hash_password("Account@123"))
    db.add_all([admin, acct])
    db.flush()
    names = ["Ahmed Raza", "Bilal Khan", "Faisal Iqbal", "Hina Sheikh", "Kamran Ali", "Nadia Hussain",
             "Owais Siddiqui", "Rabia Aslam", "Saad Mehmood", "Tariq Jameel", "Usman Ghani", "Zainab Fatima",
             "Danish Akhtar", "Mariam Yousaf", "Waqas Ahmed", "Shazia Parveen"]
    items = [("Haier 1.5 Ton Inverter AC", 165000), ("Samsung Galaxy A-series", 92000),
             ("Honda CD 70", 160000), ("Dawlance Refrigerator", 118000), ("LED TV 55 inch", 105000),
             ("Washing Machine", 48000)]
    for n, name in enumerate(names):
        branch = branches[n % 2]
        customer = Customer(tenant_id=tenant.id, branch_id=branch.id, name=name, father_name="Muhammad Aslam",
                            cnic=f"42101-{1000000 + n * 7919}-{n % 9 + 1}", phone=f"0300-00000{n:02d}",
                            address="Karachi", guarantor_name=names[(n + 5) % len(names)],
                            guarantor_phone=f"0301-00000{n:02d}")
        db.add(customer)
        db.flush()
        item, price = items[n % len(items)]
        down, count = price // 5, random.choice([6, 10, 12])
        start = today() - timedelta(days=random.randint(20, 170))
        first = schedule.add_months(start, 1)
        total = schedule.total_with_markup(price, 25, down)
        c = Contract(tenant_id=tenant.id, branch_id=branch.id, customer_id=customer.id, item=item,
                     cash_price=price, markup_percent=25, total_price=total, down_payment=down, count=count,
                     sale_date=start, first_due=first, created_by=admin.id)
        for seq, due, amount in schedule.build(total - down, count, first, "monthly"):
            c.installments.append(Installment(tenant_id=tenant.id, seq=seq, due_date=due, amount=amount))
        db.add(c)
        db.flush()
        c.number = f"{branch.code}-{c.id:05d}"
        payments.record_down_payment(db, c, admin)
        behind = n % 4 == 0  # every 4th customer is a defaulter
        past = [i for i in c.installments if i.due_date <= today()]
        for inst in past[:-2] if behind else past:
            p = payments.receive(db, c, inst.balance, random.choice(["cash", "cash", "easypaisa", "bank"]), "", admin)
            p.paid_on = inst.due_date
    for i, (cat, amt) in enumerate([("Rent", 45000), ("Electricity", 18500), ("Staff tea", 3200), ("Fuel", 7600)]):
        db.add(Expense(tenant_id=tenant.id, branch_id=branches[i % 2].id, category=cat, amount=amt,
                       spent_on=today() - timedelta(days=i * 3), created_by=admin.id))
    db.commit()
    jobs.run_for_tenant(db, tenant)
    seed_modules.seed()
    seed_extra.seed()
    print("Demo data ready.")
