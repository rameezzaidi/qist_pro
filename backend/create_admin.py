"""Live use: creates plans and your super admin (no demo data)."""
import getpass

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import Plan, User
from app.security import hash_password

PLANS = [("Starter", 2500, 1, 3, 200), ("Business", 6000, 5, 15, 2000), ("Enterprise", 15000, 50, 200, 100000)]


def ensure_plans(db):
    for name, price, branches, users, customers in PLANS:
        if not db.scalar(select(Plan.id).where(Plan.name == name)):
            db.add(Plan(name=name, price=price, max_branches=branches, max_users=users, max_customers=customers))
    db.commit()


if __name__ == "__main__":
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        ensure_plans(db)
        email = input("Super admin email: ").strip().lower()
        password = getpass.getpass("Password (min 8 chars): ")
        if "@" not in email or len(password) < 8:
            raise SystemExit("A valid email and a password of at least 8 characters are required.")
        if db.scalar(select(User.id).where(User.email == email)):
            raise SystemExit("This email already exists.")
        db.add(User(name="Super Admin", email=email, role="super_admin", password_hash=hash_password(password)))
        db.commit()
        print("Super admin created.")
