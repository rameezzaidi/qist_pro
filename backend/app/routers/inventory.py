"""Products and branch-wise stock."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..config import today
from ..models import Product, ProductUnit, StockMovement, Supplier, SupplierEntry, User
from ..security import admin_user, audit, tenant_user
from ..serializers import row
from ..services import stock, units
from .common import check_branch, scope

router = APIRouter(prefix="/api", tags=["inventory"])


def stock_map(db, user, branch_id):
    q = scope(select(StockMovement.product_id, func.sum(StockMovement.qty)), StockMovement, user, branch_id)
    return dict(db.execute(q.group_by(StockMovement.product_id)).all())


def products_with_stock(db, user, branch_id):
    held = stock_map(db, user, branch_id)
    items = db.scalars(select(Product).where(Product.tenant_id == user.tenant_id).order_by(Product.name)).all()
    out = []
    for p in items:
        qty = int(held.get(p.id, 0))
        level = "out_of_stock" if qty <= 0 else "low_stock" if qty <= p.min_stock else "in_stock"
        out.append(row(p, "tenant_id") | {"stock": qty, "stock_value": qty * p.cost_price, "level": level})
    return out


@router.get("/products")
def products(branch_id: int | None = None, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    return products_with_stock(db, user, branch_id)


def save_product(db, user, product: Product, data: schemas.ProductIn):
    data.sku = data.sku.upper()
    if db.scalar(select(Product.id).where(Product.tenant_id == user.tenant_id, Product.sku == data.sku,
                                          Product.id != (product.id or 0))):
        raise HTTPException(400, "This SKU / code is already used.")
    for k, v in data.model_dump().items():
        setattr(product, k, v)
    db.add(product)
    audit(db, user, "product.save", f"{data.sku} {data.name}")
    db.commit()
    return row(product, "tenant_id")


@router.post("/products")
def create_product(data: schemas.ProductIn, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    return save_product(db, user, Product(tenant_id=user.tenant_id), data)


@router.put("/products/{product_id}")
def update_product(product_id: int, data: schemas.ProductIn, user: User = Depends(admin_user),
                   db: Session = Depends(get_db)):
    return save_product(db, user, stock.lock_product(db, product_id, user), data)


@router.get("/stock/movements")
def movements(branch_id: int | None = None, product_id: int | None = None, user: User = Depends(tenant_user),
              db: Session = Depends(get_db)):
    q = scope(select(StockMovement), StockMovement, user, branch_id).order_by(StockMovement.id.desc())
    if product_id:
        q = q.where(StockMovement.product_id == product_id)
    return [row(m, "tenant_id") | {"product": m.product.name, "branch": m.branch.name}
            for m in db.scalars(q.limit(20000)).all()]


@router.post("/stock/in")
def stock_in(data: schemas.StockIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    check_branch(db, data.branch_id, user)
    product = stock.lock_product(db, data.product_id, user)
    if data.supplier_id:
        supplier = db.get(Supplier, data.supplier_id)
        if not supplier or supplier.tenant_id != user.tenant_id:
            raise HTTPException(404, "Supplier not found.")
        data.party = supplier.name
        if data.unit_cost:
            db.add(SupplierEntry(tenant_id=user.tenant_id, supplier_id=supplier.id, branch_id=data.branch_id,
                                 day=today(), kind="purchase", amount=data.qty * data.unit_cost,
                                 note=f"{data.qty} x {product.name}. {data.note}".strip(), user_name=user.name))
    stock.move(db, user, product, data.branch_id, data.qty, "purchase",
               unit_cost=data.unit_cost, party=data.party, note=data.note)
    serials = units.parse(data.serials)
    if serials:
        if len(serials) != data.qty:
            raise HTTPException(400, f"Quantity is {data.qty} but {len(serials)} IMEI / serials are written.")
        units.add(db, product, data.branch_id, serials)
    product.cost_price = data.unit_cost  # latest purchase price
    audit(db, user, "stock.in", f"{product.sku} +{data.qty}")
    db.commit()
    return {"ok": True}


@router.post("/stock/adjust")
def adjust(data: schemas.StockAdjust, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    if data.qty == 0:
        raise HTTPException(400, "Quantity cannot be zero.")
    check_branch(db, data.branch_id, user)
    product = stock.lock_product(db, data.product_id, user)
    serials = units.parse(data.serials)
    if serials and len(serials) != abs(data.qty):
        raise HTTPException(400, f"Write exactly {abs(data.qty)} IMEI / serials.")
    removed = units.pick(db, product, data.branch_id, serials) if data.qty < 0 else []
    for unit in removed:
        unit.status = "removed"
    stock.move(db, user, product, data.branch_id, data.qty, "adjust", note=data.note)
    if data.qty > 0:
        units.add(db, product, data.branch_id, serials)
    else:
        units.check(db, product, data.branch_id)
    audit(db, user, "stock.adjust", f"{product.sku} {data.qty:+d}: {data.note}")
    db.commit()
    return {"ok": True}


@router.post("/stock/transfer")
def transfer(data: schemas.StockTransfer, user: User = Depends(admin_user), db: Session = Depends(get_db)):
    if data.from_branch == data.to_branch:
        raise HTTPException(400, "Choose two different branches.")
    source, target = check_branch(db, data.from_branch, user), check_branch(db, data.to_branch, user)
    product = stock.lock_product(db, data.product_id, user)
    serials = units.parse(data.serials)
    if serials and len(serials) != data.qty:
        raise HTTPException(400, f"Write exactly {data.qty} IMEI / serials.")
    for unit in units.pick(db, product, source.id, serials):
        unit.branch_id = target.id
    stock.move(db, user, product, source.id, -data.qty, "transfer", note=f"To {target.name}. {data.note}".strip())
    stock.move(db, user, product, target.id, data.qty, "transfer", note=f"From {source.name}. {data.note}".strip())
    units.check(db, product, source.id)
    audit(db, user, "stock.transfer", f"{product.sku} x{data.qty} {source.code}>{target.code}")
    db.commit()
    return {"ok": True}


@router.get("/units")
def list_units(status: str = "", product_id: int | None = None, branch_id: int | None = None,
               user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    q = scope(select(ProductUnit), ProductUnit, user, branch_id).order_by(ProductUnit.id.desc())
    if status:
        q = q.where(ProductUnit.status == status)
    if product_id:
        q = q.where(ProductUnit.product_id == product_id)
    return [{"id": u.id, "serial": u.serial, "status": u.status, "added_on": u.added_on, "product_id": u.product_id,
             "product": u.product.name, "branch_id": u.branch_id, "branch": u.branch.name,
             "contract_id": u.contract_id, "contract": u.contract.number if u.contract else "",
             "customer": u.contract.customer.name if u.contract else ""} for u in db.scalars(q).all()]


@router.post("/units")
def register_units(data: schemas.UnitsIn, user: User = Depends(tenant_user), db: Session = Depends(get_db)):
    """Writes down serials for pieces that are already counted in stock."""
    check_branch(db, data.branch_id, user)
    product = stock.lock_product(db, data.product_id, user)
    serials = units.parse(data.serials)
    free = stock.on_hand(db, product.id, data.branch_id) - units.count(db, product.id, data.branch_id)
    if len(serials) > free:
        raise HTTPException(400, f"Only {max(free, 0)} pieces in stock are without a serial. Use Stock In for new pieces.")
    units.add(db, product, data.branch_id, serials)
    audit(db, user, "units.add", f"{product.sku} {len(serials)} serials")
    db.commit()
    return {"added": len(serials)}
