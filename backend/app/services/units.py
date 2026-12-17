"""IMEI / serial tracking. Quantity stays in stock movements; units say which piece is where.

Rule: a branch can never list more serials in stock than the quantity it holds.
"""
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import today
from ..models import Product, ProductUnit
from .stock import on_hand


def parse(text: str) -> list[str]:
    serials = [s.strip().upper() for s in (text or "").replace(",", "\n").splitlines() if s.strip()]
    if len(set(serials)) != len(serials):
        raise HTTPException(400, "The same IMEI / serial is written twice.")
    if any(len(s) < 4 or len(s) > 80 for s in serials):
        raise HTTPException(400, "Each IMEI / serial must be 4 to 80 characters.")
    return serials


def count(db: Session, product_id: int, branch_id: int) -> int:
    return db.scalar(select(func.count(ProductUnit.id)).where(
        ProductUnit.product_id == product_id, ProductUnit.branch_id == branch_id, ProductUnit.status == "in_stock"))


def check(db: Session, product: Product, branch_id: int):
    db.flush()
    if count(db, product.id, branch_id) > on_hand(db, product.id, branch_id):
        raise HTTPException(400, f"Select the IMEI / serial number of {product.name}.")


def add(db: Session, product: Product, branch_id: int, serials: list[str]):
    for serial in serials:
        unit = db.scalar(select(ProductUnit).where(ProductUnit.tenant_id == product.tenant_id,
                                                   ProductUnit.serial == serial))
        if unit and (unit.status != "removed" or unit.product_id != product.id):
            raise HTTPException(400, f"IMEI / serial {serial} is already registered.")
        if unit:
            unit.status, unit.branch_id = "in_stock", branch_id
        else:
            db.add(ProductUnit(tenant_id=product.tenant_id, branch_id=branch_id, product_id=product.id,
                               serial=serial, added_on=today()))
    db.flush()


def find(db: Session, product: Product, branch_id: int, serial: str) -> ProductUnit | None:
    return db.scalar(select(ProductUnit).where(
        ProductUnit.product_id == product.id, ProductUnit.branch_id == branch_id,
        ProductUnit.serial == serial, ProductUnit.status == "in_stock"))


def pick(db: Session, product: Product, branch_id: int, serials: list[str]) -> list[ProductUnit]:
    found = []
    for serial in serials:
        unit = find(db, product, branch_id, serial)
        if not unit:
            raise HTTPException(400, f"IMEI / serial {serial} is not in this branch's stock of {product.name}.")
        found.append(unit)
    return found


def release(db: Session, contract_id: int):
    """A cancelled, rejected or resellable returned item goes back on the shelf."""
    for unit in db.scalars(select(ProductUnit).where(ProductUnit.contract_id == contract_id,
                                                     ProductUnit.status == "sold")):
        unit.status, unit.contract_id = "in_stock", None


def damaged(db: Session, contract_id: int):
    for unit in db.scalars(select(ProductUnit).where(ProductUnit.contract_id == contract_id,
                                                     ProductUnit.status == "sold")):
        unit.status = "damaged"
