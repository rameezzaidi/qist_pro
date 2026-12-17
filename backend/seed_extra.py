"""Demo recovery officer, suppliers, follow-ups and a portal login. Safe to run once on demo data."""
from sqlalchemy import select

from app.config import today
from app.database import Base, SessionLocal, engine
from app.models import (Branch, CompanyOption, Customer, CustomerProfile, Supplier, SupplierEntry, User, Visit)
from app.security import hash_password
from app.services import risk


def seed():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@alnoor.pk"))
        if not admin:
            raise SystemExit("Demo company not found. Run seed_demo.py first.")
        tid = admin.tenant_id
        if db.scalar(select(User.id).where(User.email == "officer@alnoor.pk")):
            raise SystemExit("Extra demo data already exists.")
        branch = db.scalar(select(Branch).where(Branch.tenant_id == tid).order_by(Branch.id))
        officer = User(tenant_id=tid, branch_id=branch.id, name="Asad Recovery", email="officer@alnoor.pk",
                       role="recovery", password_hash=hash_password("Officer@123"))
        db.add(officer)
        db.flush()
        people = db.scalars(select(Customer).where(Customer.tenant_id == tid, Customer.branch_id == branch.id)
                            .order_by(Customer.id)).all()
        late = [c for c in people if risk.overdue_amount(db, c.id)]
        targets = late or people[:3]
        for c in targets:
            db.merge(CustomerProfile(customer_id=c.id, tenant_id=tid, officer_id=officer.id))
        if targets:
            db.add(Visit(tenant_id=tid, customer_id=targets[0].id, user_id=officer.id, kind="call",
                         outcome="promised", note="Will pay after salary", promise_date=today(), promise_amount=10000))
            db.flush()
            info = db.get(CustomerProfile, targets[0].id)
            info.pin_hash = hash_password("123456")
            print(f"Portal demo login: CNIC {targets[0].cnic}  PIN 123456")
        if not db.get(CompanyOption, tid):
            db.add(CompanyOption(tenant_id=tid, approval_limit=150000, settle_discount=50,
                                 pay_instructions="Easypaisa / JazzCash: 0300-0000000 (Al-Noor Electronics)\n"
                                                  "After paying, submit your transaction ID here."))
        for name, bought, paid in [("Haier Distributor", 690000, 500000), ("Samsung Dealer", 390000, 390000)]:
            if db.scalar(select(Supplier.id).where(Supplier.tenant_id == tid, Supplier.name == name)):
                continue
            s = Supplier(tenant_id=tid, name=name, phone="021-30000000")
            db.add(s)
            db.flush()
            for kind, amount, method in [("purchase", bought, ""), ("payment", paid, "bank")]:
                db.add(SupplierEntry(tenant_id=tid, supplier_id=s.id, branch_id=branch.id, day=today(), kind=kind,
                                     amount=amount, method=method, user_name=admin.name))
        db.commit()
        print("Recovery officer, suppliers and portal demo data ready.")


if __name__ == "__main__":
    seed()
