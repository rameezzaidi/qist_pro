"""Demo inventory: products, opening stock in every branch and suppliers.

Adds new products only; no existing data is deleted or changed.
    python seed_products.py                      (demo company: admin@alnoor.pk)
    python seed_products.py your@admin.email    (admin email of another company)
"""
import sys

from sqlalchemy import or_, select

from app.database import Base, SessionLocal, engine
from app.models import Branch, Product, StockMovement, Supplier, User

# category, brand, supplier
GROUPS = {
    "Mobiles": "Mobile Traders", "Appliances": "Appliance Distributors", "Electronics": "Electro Wholesale",
    "Bikes": "Bike Dealers Point", "Furniture": "City Furniture House",
}

# sku, name, category, brand, cost, sale price, warranty months, min stock, qty per branch
PRODUCTS = [
    ("MOB-101", "Samsung Galaxy A16", "Mobiles", "Samsung", 46000, 54000, 12, 4, 10),
    ("MOB-102", "Infinix Hot 50", "Mobiles", "Infinix", 31000, 37000, 12, 4, 12),
    ("MOB-103", "Tecno Spark 30", "Mobiles", "Tecno", 29000, 35000, 12, 4, 8),
    ("MOB-104", "Vivo Y28", "Mobiles", "Vivo", 43000, 50000, 12, 3, 3),
    ("MOB-105", "Redmi Note 14", "Mobiles", "Xiaomi", 52000, 61000, 12, 3, 6),
    ("APP-201", "Gree 1 Ton Inverter AC", "Appliances", "Gree", 112000, 134000, 12, 2, 4),
    ("APP-202", "PEL Refrigerator Medium", "Appliances", "PEL", 82000, 97000, 12, 2, 5),
    ("APP-203", "Haier Deep Freezer", "Appliances", "Haier", 68000, 82000, 12, 2, 3),
    ("APP-204", "Dawlance Microwave Oven", "Appliances", "Dawlance", 24000, 30000, 12, 3, 7),
    ("APP-205", "Twin Tub Washing Machine", "Appliances", "Dawlance", 36000, 44000, 12, 3, 2),
    ("APP-206", "Room Air Cooler", "Appliances", "Super Asia", 26000, 33000, 6, 3, 0),
    ("APP-207", "Electric Water Geyser", "Appliances", "Canon", 28000, 35000, 12, 2, 4),
    ("ELE-301", "Smart LED TV 32 inch", "Electronics", "TCL", 34000, 43000, 12, 3, 8),
    ("ELE-302", "Smart LED TV 43 inch", "Electronics", "Haier", 58000, 71000, 12, 3, 5),
    ("ELE-303", "Laptop Core i5 (Used)", "Electronics", "Dell", 55000, 68000, 3, 2, 3),
    ("ELE-304", "Solar Inverter 3 kW", "Electronics", "Inverex", 118000, 142000, 24, 2, 2),
    ("ELE-305", "Tubular Battery 200Ah", "Electronics", "Osaka", 52000, 62000, 12, 4, 9),
    ("ELE-306", "UPS 1000W", "Electronics", "Homage", 27000, 34000, 12, 3, 1),
    ("BIK-401", "Honda CG 125", "Bikes", "Honda", 228000, 255000, 6, 2, 3),
    ("BIK-402", "United 70cc", "Bikes", "United", 96000, 115000, 6, 2, 4),
    ("BIK-403", "Electric Scooter", "Bikes", "Evee", 165000, 195000, 12, 1, 2),
    ("FUR-501", "Double Bed Set", "Furniture", "Local", 65000, 85000, 0, 1, 2),
    ("FUR-502", "Sofa Set 5 Seater", "Furniture", "Local", 58000, 76000, 0, 1, 2),
    ("FUR-503", "Dining Table 6 Chairs", "Furniture", "Local", 48000, 63000, 0, 1, 0),
]


def seed(email: str = "admin@alnoor.pk"):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == email, User.role == "admin"))
        if not admin:
            raise SystemExit(f"Admin '{email}' not found. Give your admin email: python seed_products.py email")
        tid = admin.tenant_id
        branches = db.scalars(select(Branch).where(Branch.tenant_id == tid, Branch.active.is_(True))).all()
        for name in GROUPS.values():
            if not db.scalar(select(Supplier.id).where(Supplier.tenant_id == tid, Supplier.name == name)):
                db.add(Supplier(tenant_id=tid, name=name, phone="021-30000000", address="Karachi"))
        added = skipped = 0
        for sku, name, category, brand, cost, price, warranty, minimum, qty in PRODUCTS:
            if db.scalar(select(Product.id).where(Product.tenant_id == tid, or_(Product.sku == sku, Product.name == name))):
                skipped += 1
                continue
            product = Product(tenant_id=tid, sku=sku, name=name, category=category, brand=brand, cost_price=cost,
                              sale_price=price, warranty_months=warranty, min_stock=minimum)
            db.add(product)
            db.flush()
            added += 1
            for branch in branches:
                if qty:
                    db.add(StockMovement(tenant_id=tid, branch_id=branch.id, product_id=product.id, qty=qty,
                                         kind="purchase", unit_cost=cost, party=GROUPS[category],
                                         note="Opening stock (demo)", user_name=admin.name))
        db.commit()
        print(f"{added} products added, {skipped} already existed. Branches: {len(branches)}")


if __name__ == "__main__":
    seed(*sys.argv[1:2])
