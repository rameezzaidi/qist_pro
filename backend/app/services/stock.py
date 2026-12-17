from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Contract, Product, StockMovement, User


def on_hand(db: Session, product_id: int, branch_id: int) -> int:
    return db.scalar(select(func.coalesce(func.sum(StockMovement.qty), 0)).where(
        StockMovement.product_id == product_id, StockMovement.branch_id == branch_id))


def lock_product(db: Session, product_id: int, user: User) -> Product:
    """Row lock (PostgreSQL) so two counters cannot sell the same last unit."""
    product = db.scalar(select(Product).where(Product.id == product_id, Product.tenant_id == user.tenant_id)
                        .with_for_update())
    if not product:
        raise HTTPException(404, "Product not found.")
    return product


def move(db: Session, user: User, product: Product, branch_id: int, qty: int, kind: str, **extra):
    if qty < 0 and on_hand(db, product.id, branch_id) + qty < 0:
        raise HTTPException(400, f"Not enough stock of {product.name} in this branch.")
    extra.setdefault("unit_cost", product.cost_price)
    db.add(StockMovement(tenant_id=user.tenant_id, branch_id=branch_id, product_id=product.id,
                         qty=qty, kind=kind, user_name=user.name, **extra))
    db.flush()


def sold_movement(db: Session, contract: Contract) -> StockMovement | None:
    return db.scalar(select(StockMovement).where(StockMovement.contract_id == contract.id,
                                                 StockMovement.kind == "sale"))


def restock(db: Session, user: User, contract: Contract, kind: str, note: str):
    from . import units

    sale = sold_movement(db, contract)
    if sale:
        move(db, user, sale.product, contract.branch_id, 1, kind, contract_id=contract.id,
             unit_cost=sale.unit_cost, note=note)
        units.release(db, contract.id)
