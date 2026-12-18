"""Customer self-service portal. Its tokens use a different key, so they never work on staff endpoints."""
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas, security
from ..config import SECRET_KEY, now, today
from ..database import get_db
from ..models import (Complaint, ComplaintNote, Contract, Customer, CustomerProfile, PaymentClaim, Tenant, User)
from ..serializers import row
from ..services import guard, notify
from ..services import payments as pay
from .common import options, owned, profile

router = APIRouter(prefix="/api", tags=["customer portal"])
KEY = SECRET_KEY + ":portal"


@router.post("/customers/{customer_id}/portal-pin")
def issue_pin(customer_id: int, request: Request, user: User = Depends(security.tenant_user),
              db: Session = Depends(get_db)):
    """Creates a new PIN. It is shown once and only its hash is stored."""
    c = owned(db, Customer, customer_id, user)
    pin = f"{secrets.randbelow(1_000_000):06d}"
    info = profile(db, c)
    info.pin_hash, info.pin_version = security.hash_password(pin), info.pin_version + 1
    guard.require_change(db, f"portal:{c.cnic}", True)  # the customer replaces the PIN staff have seen
    security.audit(db, user, "portal.pin", c.name)
    db.commit()
    link = str(request.base_url).rstrip("/") + "/portal"
    message = f"{user.tenant.name}: view your installments at {link}  CNIC: {c.cnic}  PIN: {pin}"
    return {"pin": pin, "link": link, "wa_link": notify.wa_link(c.phone, message)}


def usable(db, customer: Customer) -> bool:
    t = db.get(Tenant, customer.tenant_id)
    return t.status == "active" and t.expires_at >= today()


@router.post("/portal/login")
def login(data: schemas.PortalLogin, request: Request, db: Session = Depends(get_db)):
    keys = (f"portal:{data.cnic}", f"portal-ip:{request.client.host}")
    for key in keys:
        security.check_rate(key)
    guard.check(db, keys[0])
    rows = db.execute(select(Customer, CustomerProfile).join(CustomerProfile, CustomerProfile.customer_id == Customer.id)
                      .where(Customer.cnic == data.cnic, CustomerProfile.pin_hash != "")).all()
    for customer, info in rows:
        if security.verify_password(data.pin, info.pin_hash) and usable(db, customer):
            token = token_for(customer.id, info.pin_version)
            guard.clear(db, keys[0])
            db.commit()
            return {"token": token, "must_change_pin": guard.must_change(db, keys[0])}
    for key in keys:
        security.record_failure(key)
    if rows:  # only real accounts are stored, so guessing random CNICs cannot fill the database
        guard.failed(db, keys[0])
        db.commit()
    raise HTTPException(400, "CNIC or PIN is incorrect.")


def portal_customer(request: Request, db: Session = Depends(get_db)) -> Customer:
    try:
        data = jwt.decode(request.headers.get("authorization", "").removeprefix("Bearer "), KEY, algorithms=["HS256"])
        customer = db.get(Customer, int(data["sub"]))
        info = db.get(CustomerProfile, customer.id)
        if info.pin_version != data["v"] or not usable(db, customer):
            raise ValueError
    except (jwt.PyJWTError, KeyError, ValueError, AttributeError):
        raise HTTPException(401, "Please sign in again.")
    return customer


def token_for(customer_id: int, version: int) -> str:
    return jwt.encode({"sub": str(customer_id), "v": version,
                       "exp": datetime.now(timezone.utc) + timedelta(hours=2)}, KEY, algorithm="HS256")


def secured_customer(customer: Customer = Depends(portal_customer), db: Session = Depends(get_db)) -> Customer:
    if guard.must_change(db, f"portal:{customer.cnic}"):
        raise HTTPException(403, "Please set your own PIN first.")
    return customer


@router.post("/portal/pin")
def change_pin(data: schemas.PinChange, customer: Customer = Depends(portal_customer), db: Session = Depends(get_db)):
    key = f"portal:{customer.cnic}"
    guard.check(db, key)
    info = db.get(CustomerProfile, customer.id)
    if not security.verify_password(data.current, info.pin_hash):
        guard.failed(db, key)
        db.commit()
        raise HTTPException(400, "Current PIN is incorrect.")
    new = data.new
    if new == data.current or len(set(new)) == 1 or new in "01234567890 9876543210":
        raise HTTPException(400, "Choose a PIN that is harder to guess and different from the old one.")
    info.pin_hash, info.pin_version = security.hash_password(new), info.pin_version + 1
    guard.require_change(db, key, False)
    guard.clear(db, key)
    db.commit()
    return {"token": token_for(customer.id, info.pin_version)}


@router.get("/portal/me")
def me(customer: Customer = Depends(secured_customer), db: Session = Depends(get_db)):
    company = db.get(Tenant, customer.tenant_id)
    contracts = db.scalars(select(Contract).where(Contract.customer_id == customer.id,
                                                  Contract.status.in_(("active", "completed")))).all()
    claims = db.scalars(select(PaymentClaim).join(Contract).where(Contract.customer_id == customer.id)
                        .order_by(PaymentClaim.id.desc()).limit(20)).all()
    complaints = db.scalars(select(Complaint).where(Complaint.customer_id == customer.id)
                            .order_by(Complaint.id.desc()).limit(20)).all()
    result = {
        "name": customer.name,
        "company": {"name": company.name, "phone": company.phone, "address": company.address},
        "pay_instructions": options(db, company.id).pay_instructions,
        "contracts": [{
            "id": c.id, "number": c.number, "item": c.item, "status": c.status, "total": c.total_price,
            "outstanding": pay.outstanding(c),
            "installments": [{"id": i.id, "seq": i.seq, "due_date": i.due_date, "amount": i.amount,
                              "late_fee": i.late_fee, "balance": i.balance} for i in c.installments],
            "receipts": [{"id": p.id, "receipt_no": p.receipt_no, "paid_on": p.paid_on, "amount": p.amount,
                          "method": p.method} for p in c.payments if not p.voided]} for c in contracts],
        "claims": [row(x, "tenant_id", "branch_id", "decided_by") | {"contract_number": x.contract.number}
                   for x in claims],
        "complaints": [{"id": x.id, "number": x.number, "subject": x.subject, "status": x.status,
                        "created_at": x.created_at} for x in complaints]}
    db.commit()
    return result


def mine(db, contract_id: int, customer: Customer) -> Contract:
    c = db.get(Contract, contract_id)
    if not c or c.customer_id != customer.id:
        raise HTTPException(404, "Contract not found.")
    return c


@router.post("/portal/claims")
def claim(data: schemas.ClaimIn, customer: Customer = Depends(secured_customer), db: Session = Depends(get_db)):
    c = mine(db, data.contract_id, customer)
    if c.status != "active" or data.amount > pay.outstanding(c):
        raise HTTPException(400, "Amount is more than your outstanding balance.")
    if db.scalar(select(PaymentClaim.id).where(PaymentClaim.tenant_id == c.tenant_id, PaymentClaim.status != "rejected",
                                               PaymentClaim.reference == data.reference)):
        raise HTTPException(400, "This transaction ID has already been submitted.")
    db.add(PaymentClaim(tenant_id=c.tenant_id, branch_id=c.branch_id, **data.model_dump()))
    db.commit()
    return {"ok": True}


@router.post("/portal/complaints")
def complain(data: schemas.PortalComplaint, customer: Customer = Depends(secured_customer),
             db: Session = Depends(get_db)):
    c = mine(db, data.contract_id, customer)
    waiting = db.scalars(select(Complaint.id).where(Complaint.customer_id == customer.id,
                                                    Complaint.status == "open")).all()
    if len(waiting) >= 5:
        raise HTTPException(400, "You already have several open complaints. Please call the shop.")
    created = now()
    x = Complaint(tenant_id=c.tenant_id, branch_id=c.branch_id, customer_id=customer.id, category="service",
                  priority="medium", created_at=created, due_at=created + timedelta(days=3), **data.model_dump())
    db.add(x)
    db.flush()
    x.number = f"{c.branch.code}-C{x.id:05d}"
    x.notes.append(ComplaintNote(user_name=customer.name, note="Submitted from the customer portal"))
    db.commit()
    return {"number": x.number}
