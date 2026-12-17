"""Demo data for IMEI / Serial Tracking: numbers for pieces in stock and pieces already sold.

    python seed_imei.py
Demo company only (admin@alnoor.pk). Deletes nothing; safe to run again.
"""
from sqlalchemy import select

from app.config import today
from app.database import Base, SessionLocal, engine
from app.models import Branch, Contract, Product, ProductUnit, StockMovement, User
from app.services import stock, units

PREFIX = {"Mobiles": "DEMO-IMEI", "Bikes": "DEMO-CHASSIS", "Electronics": "DEMO-SN", "Appliances": "DEMO-SN"}
PER_BRANCH = 4  # in-stock pieces per product in each branch


def seed():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@alnoor.pk"))
        if not admin:
            raise SystemExit("Demo company not found. Run seed_demo.py first.")
        tid = admin.tenant_id
        products = db.scalars(select(Product).where(Product.tenant_id == tid, Product.category.in_(PREFIX))).all()
        if not products:
            raise SystemExit("No products. Run python seed_products.py first.")
        branches = db.scalars(select(Branch).where(Branch.tenant_id == tid, Branch.active.is_(True))).all()
        used = set(db.scalars(select(ProductUnit.serial).where(ProductUnit.tenant_id == tid)))
        number = 0

        def next_serial(product):
            nonlocal number
            while True:
                number += 1
                serial = f"{PREFIX[product.category]}-{100000 + number}"
                if serial not in used:
                    return serial

        sold = in_stock = 0
        for product in products:
            # sold pieces: active and completed sales that have no number yet
            sales = db.scalars(select(StockMovement).join(Contract, Contract.id == StockMovement.contract_id).where(
                StockMovement.product_id == product.id, StockMovement.kind == "sale",
                Contract.status.in_(("active", "completed")))).all()
            for sale in sales:
                if db.scalar(select(ProductUnit.id).where(ProductUnit.contract_id == sale.contract_id)):
                    continue
                contract = db.get(Contract, sale.contract_id)
                serial = next_serial(product)
                if contract.serial_no and contract.serial_no.upper() not in used:
                    serial = contract.serial_no.upper()
                contract.serial_no = serial
                used.add(serial)
                db.add(ProductUnit(tenant_id=tid, branch_id=contract.branch_id, product_id=product.id,
                                   contract_id=contract.id, serial=serial, status="sold", added_on=contract.sale_date))
                sold += 1
            for branch in branches:
                have = units.count(db, product.id, branch.id)
                add = min(PER_BRANCH - have, stock.on_hand(db, product.id, branch.id) - have)
                for _ in range(max(add, 0)):
                    db.add(ProductUnit(tenant_id=tid, branch_id=branch.id, product_id=product.id,
                                       serial=next_serial(product), added_on=today()))
                    in_stock += 1
                db.flush()
        db.commit()
        print(f"IMEI / serial data ready: {in_stock} in stock, {sold} sold.")


if __name__ == "__main__":
    seed()
