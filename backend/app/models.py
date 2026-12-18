"""All money is stored as whole rupees (integers) to avoid rounding errors."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import now
from .database import Base
from .services.crypto import EncryptedBytes

DEFAULT_TEMPLATES = {
    "upcoming": "Dear {name}, your installment of Rs {amount} ({item}) is due on {due_date}. - {company}",
    "due": "Dear {name}, your installment of Rs {amount} ({item}) is due today. Please pay it. - {company}",
    "overdue": "Dear {name}, your installment of Rs {amount} ({item}) has been overdue since {due_date}. Please pay it soon. - {company}",
}


class Plan(Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    price: Mapped[int] = mapped_column(default=0)
    max_branches: Mapped[int] = mapped_column(default=1)
    max_users: Mapped[int] = mapped_column(default=3)
    max_customers: Mapped[int] = mapped_column(default=200)
    active: Mapped[bool] = mapped_column(default=True)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(30), default="")
    address: Mapped[str] = mapped_column(String(250), default="")
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / suspended
    expires_at: Mapped[date]
    late_fee_type: Mapped[str] = mapped_column(String(10), default="fixed")  # none / fixed / percent
    late_fee_value: Mapped[int] = mapped_column(default=200)
    grace_days: Mapped[int] = mapped_column(default=5)
    remind_before_days: Mapped[int] = mapped_column(default=3)
    overdue_repeat_days: Mapped[int] = mapped_column(default=7)
    reminder_channel: Mapped[str] = mapped_column(String(12), default="whatsapp")  # whatsapp / sms
    auto_reminders: Mapped[bool] = mapped_column(default=True)
    tpl_upcoming: Mapped[str] = mapped_column(Text, default=DEFAULT_TEMPLATES["upcoming"])
    tpl_due: Mapped[str] = mapped_column(Text, default=DEFAULT_TEMPLATES["due"])
    tpl_overdue: Mapped[str] = mapped_column(Text, default=DEFAULT_TEMPLATES["overdue"])
    created_at: Mapped[datetime] = mapped_column(default=now)
    plan: Mapped[Plan] = relationship()


class SubscriptionPayment(Base):
    __tablename__ = "subscription_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    amount: Mapped[int]
    months: Mapped[int]
    note: Mapped[str] = mapped_column(String(200), default="")
    paid_on: Mapped[date]
    tenant: Mapped[Tenant] = relationship()


class Branch(Base):
    __tablename__ = "branches"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str] = mapped_column(String(12))
    city: Mapped[str] = mapped_column(String(60), default="")
    phone: Mapped[str] = mapped_column(String(30), default="")
    active: Mapped[bool] = mapped_column(default=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("branches.id"))
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(120), unique=True)
    password_hash: Mapped[str] = mapped_column(String(250))
    role: Mapped[str] = mapped_column(String(20))  # super_admin / admin / accountant
    active: Mapped[bool] = mapped_column(default=True)
    token_version: Mapped[int] = mapped_column(default=0)
    tenant: Mapped[Optional[Tenant]] = relationship()
    branch: Mapped[Optional[Branch]] = relationship()


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "cnic"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    father_name: Mapped[str] = mapped_column(String(100), default="")
    cnic: Mapped[str] = mapped_column(String(20))
    phone: Mapped[str] = mapped_column(String(30))
    address: Mapped[str] = mapped_column(String(250), default="")
    guarantor_name: Mapped[str] = mapped_column(String(100), default="")
    guarantor_cnic: Mapped[str] = mapped_column(String(20), default="")
    guarantor_phone: Mapped[str] = mapped_column(String(30), default="")
    guarantor_address: Mapped[str] = mapped_column(String(250), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)
    branch: Mapped[Branch] = relationship()


class Contract(Base):
    __tablename__ = "contracts"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    number: Mapped[str] = mapped_column(String(40), default="")
    item: Mapped[str] = mapped_column(String(150))
    serial_no: Mapped[str] = mapped_column(String(80), default="")  # IMEI / chassis / serial
    cash_price: Mapped[int]
    markup_percent: Mapped[float] = mapped_column(default=0)
    total_price: Mapped[int]
    down_payment: Mapped[int] = mapped_column(default=0)
    count: Mapped[int]
    frequency: Mapped[str] = mapped_column(String(10), default="monthly")
    sale_date: Mapped[date]
    first_due: Mapped[date]
    status: Mapped[str] = mapped_column(String(12), default="active")  # active / completed / cancelled / returned
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    customer: Mapped[Customer] = relationship()
    branch: Mapped[Branch] = relationship()
    installments: Mapped[list["Installment"]] = relationship(
        back_populates="contract", order_by="Installment.seq", cascade="all, delete-orphan")
    payments: Mapped[list["Payment"]] = relationship(back_populates="contract", order_by="Payment.id")


class Installment(Base):
    __tablename__ = "installments"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"), index=True)
    seq: Mapped[int]
    due_date: Mapped[date] = mapped_column(index=True)
    amount: Mapped[int]
    paid: Mapped[int] = mapped_column(default=0)
    late_fee: Mapped[int] = mapped_column(default=0)
    late_fee_paid: Mapped[int] = mapped_column(default=0)
    late_fee_done: Mapped[bool] = mapped_column(default=False)  # fee applied or waived once
    contract: Mapped[Contract] = relationship(back_populates="installments")

    @property
    def balance(self) -> int:
        return self.amount - self.paid + self.late_fee - self.late_fee_paid


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"), index=True)
    receipt_no: Mapped[str] = mapped_column(String(40), default="")
    amount: Mapped[int]
    kind: Mapped[str] = mapped_column(String(12), default="installment")  # installment / down_payment
    method: Mapped[str] = mapped_column(String(20), default="cash")
    paid_on: Mapped[date] = mapped_column(index=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    received_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    voided: Mapped[bool] = mapped_column(default=False)
    void_reason: Mapped[str] = mapped_column(String(200), default="")
    contract: Mapped[Contract] = relationship(back_populates="payments")
    receiver: Mapped[User] = relationship()
    allocations: Mapped[list["Allocation"]] = relationship(cascade="all, delete-orphan")


class Allocation(Base):
    __tablename__ = "allocations"
    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True)
    installment_id: Mapped[int] = mapped_column(ForeignKey("installments.id"), index=True)
    principal: Mapped[int] = mapped_column(default=0)
    late_fee: Mapped[int] = mapped_column(default=0)


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (UniqueConstraint("installment_id", "kind", "for_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    installment_id: Mapped[int] = mapped_column(ForeignKey("installments.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # upcoming / due / overdue
    for_date: Mapped[date]
    channel: Mapped[str] = mapped_column(String(12))
    phone: Mapped[str] = mapped_column(String(30))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending / sent / failed / skipped
    error: Mapped[str] = mapped_column(String(250), default="")
    sent_at: Mapped[Optional[datetime]]
    installment: Mapped[Installment] = relationship()


class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    category: Mapped[str] = mapped_column(String(60))
    amount: Mapped[int]
    spent_on: Mapped[date]
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    branch: Mapped[Branch] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[Optional[int]] = mapped_column(index=True)
    user_name: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(String(300), default="")
    at: Mapped[datetime] = mapped_column(default=now)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("tenant_id", "sku"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(150))
    sku: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(60), default="")
    brand: Mapped[str] = mapped_column(String(60), default="")
    cost_price: Mapped[int] = mapped_column(default=0)
    sale_price: Mapped[int] = mapped_column(default=0)
    warranty_months: Mapped[int] = mapped_column(default=0)
    min_stock: Mapped[int] = mapped_column(default=0)
    active: Mapped[bool] = mapped_column(default=True)


class StockMovement(Base):
    """Stock on hand is always the sum of movements, so there is a full history."""
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    qty: Mapped[int]  # positive = in, negative = out
    kind: Mapped[str] = mapped_column(String(14))  # purchase / sale / return / cancel / adjust / transfer
    unit_cost: Mapped[int] = mapped_column(default=0)
    contract_id: Mapped[Optional[int]] = mapped_column(ForeignKey("contracts.id"), index=True)
    party: Mapped[str] = mapped_column(String(100), default="")  # supplier
    note: Mapped[str] = mapped_column(String(200), default="")
    user_name: Mapped[str] = mapped_column(String(100))
    at: Mapped[datetime] = mapped_column(default=now)
    product: Mapped[Product] = relationship()
    branch: Mapped[Branch] = relationship()


class SaleReturn(Base):
    __tablename__ = "sale_returns"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"), index=True)
    number: Mapped[str] = mapped_column(String(40), default="")
    reason: Mapped[str] = mapped_column(String(300))
    condition: Mapped[str] = mapped_column(String(12))  # resellable / damaged
    refund_amount: Mapped[int] = mapped_column(default=0)
    written_off: Mapped[int] = mapped_column(default=0)  # balance closed without collection
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending / approved / rejected
    requested_by: Mapped[str] = mapped_column(String(100))
    decided_by: Mapped[str] = mapped_column(String(100), default="")
    decision_note: Mapped[str] = mapped_column(String(200), default="")
    requested_on: Mapped[date]
    decided_on: Mapped[Optional[date]]
    contract: Mapped[Contract] = relationship()


class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    contract_id: Mapped[Optional[int]] = mapped_column(ForeignKey("contracts.id"))
    number: Mapped[str] = mapped_column(String(40), default="")
    category: Mapped[str] = mapped_column(String(20))
    priority: Mapped[str] = mapped_column(String(8))
    subject: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="open")  # open / in_progress / resolved / closed
    assigned_to: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=now)
    due_at: Mapped[datetime]
    resolved_at: Mapped[Optional[datetime]]
    customer: Mapped[Customer] = relationship()
    contract: Mapped[Optional[Contract]] = relationship()
    branch: Mapped[Branch] = relationship()
    assignee: Mapped[Optional[User]] = relationship()
    notes: Mapped[list["ComplaintNote"]] = relationship(order_by="ComplaintNote.id", cascade="all, delete-orphan")


class ComplaintNote(Base):
    __tablename__ = "complaint_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    user_name: Mapped[str] = mapped_column(String(100))
    note: Mapped[str] = mapped_column(String(500))
    at: Mapped[datetime] = mapped_column(default=now)


class CompanyOption(Base):
    __tablename__ = "company_options"
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    approval_limit: Mapped[int] = mapped_column(default=0)  # 0 = no approval needed
    settle_discount: Mapped[int] = mapped_column(default=50)  # % of unearned markup
    pay_instructions: Mapped[str] = mapped_column(Text, default="")


class PricingPolicy(Base):
    """The company's own selling rules, controlled by its admin."""
    __tablename__ = "pricing_policies"
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    charge_type: Mapped[str] = mapped_column(String(8), default="flat")  # flat / monthly
    rate: Mapped[float] = mapped_column(default=20)
    plan_rates: Mapped[str] = mapped_column(Text, default="")  # "installments=rate" per line
    min_down_percent: Mapped[float] = mapped_column(default=0)
    max_count: Mapped[int] = mapped_column(default=120)
    due_day: Mapped[int] = mapped_column(default=0)  # 0 = same day as the sale
    staff_change_rate: Mapped[bool] = mapped_column(default=True)
    staff_change_due: Mapped[bool] = mapped_column(default=True)


class CustomerProfile(Base):
    __tablename__ = "customer_profiles"
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    officer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), index=True)
    blacklisted: Mapped[bool] = mapped_column(default=False)
    blacklist_reason: Mapped[str] = mapped_column(String(200), default="")
    pin_hash: Mapped[str] = mapped_column(String(250), default="")
    pin_version: Mapped[int] = mapped_column(default=0)


class Attachment(Base):
    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(150))
    mime: Mapped[str] = mapped_column(String(40))
    data: Mapped[bytes] = mapped_column(EncryptedBytes, deferred=True)
    uploaded_by: Mapped[str] = mapped_column(String(100))
    at: Mapped[datetime] = mapped_column(default=now)


class Visit(Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(10))  # call / visit / message
    outcome: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(300), default="")
    promise_date: Mapped[Optional[date]]
    promise_amount: Mapped[int] = mapped_column(default=0)
    lat: Mapped[Optional[float]]
    lng: Mapped[Optional[float]]
    at: Mapped[datetime] = mapped_column(default=now)
    user: Mapped[User] = relationship()


class CashClosing(Base):
    __tablename__ = "cash_closings"
    __table_args__ = (UniqueConstraint("branch_id", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    day: Mapped[date]
    opening: Mapped[int]
    cash_in: Mapped[int]
    cash_out: Mapped[int]
    counted: Mapped[int]
    handed_over: Mapped[int] = mapped_column(default=0)
    difference: Mapped[int]
    note: Mapped[str] = mapped_column(String(200), default="")
    closed_by: Mapped[str] = mapped_column(String(100))
    branch: Mapped[Branch] = relationship()


class Settlement(Base):
    __tablename__ = "settlements"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"), index=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True)
    discount: Mapped[int]


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(30), default="")
    address: Mapped[str] = mapped_column(String(200), default="")


class SupplierEntry(Base):
    __tablename__ = "supplier_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    day: Mapped[date]
    kind: Mapped[str] = mapped_column(String(10))  # purchase / payment
    amount: Mapped[int]
    method: Mapped[str] = mapped_column(String(20), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    user_name: Mapped[str] = mapped_column(String(100))
    branch: Mapped[Branch] = relationship()


class PaymentClaim(Base):
    """A customer says they paid online; staff verify it before a receipt is made."""
    __tablename__ = "payment_claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"), index=True)
    amount: Mapped[int]
    method: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending / verified / rejected
    decided_by: Mapped[str] = mapped_column(String(100), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    at: Mapped[datetime] = mapped_column(default=now)
    contract: Mapped[Contract] = relationship()


class ProductUnit(Base):
    """One physical piece identified by IMEI, chassis or serial number."""
    __tablename__ = "product_units"
    __table_args__ = (UniqueConstraint("tenant_id", "serial"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    contract_id: Mapped[Optional[int]] = mapped_column(ForeignKey("contracts.id"), index=True)
    serial: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(10), default="in_stock")  # in_stock / sold / damaged / removed
    added_on: Mapped[date]
    product: Mapped[Product] = relationship()
    branch: Mapped[Branch] = relationship()
    contract: Mapped[Optional[Contract]] = relationship()


class JournalEntry(Base):
    """One balanced double-entry voucher. Never edited or deleted: changes are posted as new entries."""
    __tablename__ = "journal_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"), index=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    day: Mapped[date] = mapped_column(index=True)
    source: Mapped[str] = mapped_column(String(30), index=True)  # e.g. "pay:12"
    memo: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)
    lines: Mapped[list["JournalLine"]] = relationship(cascade="all, delete-orphan")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    account: Mapped[str] = mapped_column(String(8), index=True)
    debit: Mapped[int] = mapped_column(default=0)
    credit: Mapped[int] = mapped_column(default=0)


class AuthGuard(Base):
    """Wrong-password counter that survives a restart, and the "change your PIN" flag."""
    __tablename__ = "auth_guards"
    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    failures: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[Optional[datetime]]
    must_change: Mapped[bool] = mapped_column(default=False)
