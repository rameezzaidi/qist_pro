"""Demo products, stock, complaints and a return for the demo company. Keeps existing data."""
from datetime import timedelta

from sqlalchemy import select

from app.config import now, today
from app.database import Base, SessionLocal, engine
from app.models import (Branch, Complaint, ComplaintNote, Contract, Product, SaleReturn, StockMovement, User)

PRODUCTS = [  # sku, name, category, brand, cost, sale, warranty months, min stock, opening qty per branch
    ("AC15", "Haier 1.5 Ton Inverter AC", "Appliances", "Haier", 138000, 165000, 12, 3, 6),
    ("GALA", "Samsung Galaxy A-series", "Mobiles", "Samsung", 78000, 92000, 12, 5, 12),
    ("CD70", "Honda CD 70", "Bikes", "Honda", 146000, 160000, 6, 2, 4),
    ("REF1", "Dawlance Refrigerator", "Appliances", "Dawlance", 99000, 118000, 12, 3, 2),
    ("TV55", "LED TV 55 inch", "Electronics", "TCL", 86000, 105000, 12, 2, 5),
    ("WM01", "Washing Machine", "Appliances", "Super Asia", 39000, 48000, 6, 3, 0),
]


def seed():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@alnoor.pk"))
        if not admin:
            raise SystemExit("Demo company not found. Run seed_demo.py first.")
        tid = admin.tenant_id
        if db.scalar(select(Product.id).where(Product.tenant_id == tid).limit(1)):
            raise SystemExit("Products already exist; nothing changed.")
        branches = db.scalars(select(Branch).where(Branch.tenant_id == tid).order_by(Branch.id)).all()
        for sku, name, cat, brand, cost, price, warranty, minimum, qty in PRODUCTS:
            p = Product(tenant_id=tid, sku=sku, name=name, category=cat, brand=brand, cost_price=cost,
                        sale_price=price, warranty_months=warranty, min_stock=minimum)
            db.add(p)
            db.flush()
            for b in branches:
                sold = db.scalars(select(Contract).where(Contract.tenant_id == tid, Contract.branch_id == b.id,
                                                         Contract.item == name, Contract.status != "cancelled")).all()
                common = dict(tenant_id=tid, branch_id=b.id, product_id=p.id, unit_cost=cost, user_name=admin.name)
                if qty + len(sold):
                    db.add(StockMovement(qty=qty + len(sold), kind="purchase", party="Opening stock", **common))
                for c in sold:  # link existing demo contracts to their product
                    db.add(StockMovement(qty=-1, kind="sale", contract_id=c.id, note=c.number, **common))
        contracts = db.scalars(select(Contract).where(Contract.tenant_id == tid, Contract.status == "active")
                               .order_by(Contract.id).limit(4)).all()
        samples = [("warranty", "high", "Cooling issue in AC", "open"),
                   ("product", "medium", "Mobile battery drains fast", "in_progress"),
                   ("payment", "low", "Receipt not received on WhatsApp", "open")]
        for c, (cat, priority, subject, status) in zip(contracts, samples):
            created = now() - timedelta(days=2)
            x = Complaint(tenant_id=tid, branch_id=c.branch_id, customer_id=c.customer_id, contract_id=c.id,
                          category=cat, priority=priority, subject=subject, status=status, assigned_to=admin.id,
                          created_at=created, due_at=created + timedelta(days={"high": 1, "medium": 3, "low": 7}[priority]))
            x.notes.append(ComplaintNote(user_name=admin.name, note="Complaint registered", at=created))
            db.add(x)
            db.flush()
            x.number = f"{c.branch.code}-C{x.id:05d}"
        if len(contracts) == 4:
            c = contracts[3]
            r = SaleReturn(tenant_id=tid, branch_id=c.branch_id, contract_id=c.id, condition="resellable",
                           reason="Customer wants to return the item", refund_amount=0,
                           requested_by="Sana Accountant", requested_on=today())
            db.add(r)
            db.flush()
            r.number = f"{c.branch.code}-RT{r.id:05d}"
        db.commit()
        print("Products, stock, complaints and return demo data ready.")


if __name__ == "__main__":
    seed()
