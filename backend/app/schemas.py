from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


def _email(v: str) -> str:
    v = v.lower()
    if "@" not in v or "." not in v.split("@")[-1]:
        raise ValueError("Enter a valid email address")
    return v


class Login(In):
    email: str
    password: str


class PasswordChange(BaseModel):
    current: str
    new: str = Field(min_length=8)


class PlanIn(In):
    name: str = Field(min_length=2)
    price: int = Field(ge=0)
    max_branches: int = Field(ge=1)
    max_users: int = Field(ge=1)
    max_customers: int = Field(ge=1)
    active: bool = True


class TenantIn(In):
    name: str = Field(min_length=2)
    phone: str = ""
    address: str = ""
    plan_id: int
    months: int = Field(1, ge=1, le=36)
    admin_name: str = Field(min_length=2)
    admin_email: str
    admin_password: str = Field(min_length=8)
    _e = field_validator("admin_email")(_email)


class TenantUpdate(In):
    name: str = Field(min_length=2)
    phone: str = ""
    address: str = ""
    plan_id: int
    status: Literal["active", "suspended"]


class Renew(In):
    months: int = Field(ge=1, le=36)
    amount: int = Field(ge=0)
    note: str = ""


class BranchIn(In):
    name: str = Field(min_length=2)
    code: str = Field(min_length=1, max_length=12)
    city: str = ""
    phone: str = ""
    active: bool = True


class UserIn(In):
    name: str = Field(min_length=2)
    email: str
    role: Literal["admin", "accountant", "recovery"]
    branch_id: Optional[int] = None
    password: str = ""
    active: bool = True
    _e = field_validator("email")(_email)


class CustomerIn(In):
    branch_id: int
    name: str = Field(min_length=2)
    father_name: str = ""
    cnic: str = Field(min_length=5)
    phone: str = Field(min_length=7)
    address: str = ""
    guarantor_name: str = ""
    guarantor_cnic: str = ""
    guarantor_phone: str = ""
    guarantor_address: str = ""


class Terms(In):
    cash_price: int = Field(gt=0, le=1_000_000_000)
    markup_percent: float = Field(0, ge=0, le=300)
    down_payment: int = Field(0, ge=0)
    count: int = Field(ge=1, le=120)
    frequency: Literal["weekly", "fortnightly", "monthly"] = "monthly"
    first_due: date


class PlanOptionsIn(In):
    cash_price: int = Field(gt=0, le=1_000_000_000)
    down_payment: int = Field(0, ge=0)
    frequency: Literal["weekly", "fortnightly", "monthly"] = "monthly"


class ContractIn(Terms):
    customer_id: int
    product_id: Optional[int] = None
    item: str = ""
    serial_no: str = ""
    unit_id: Optional[int] = None


class PaymentIn(In):
    amount: int = Field(gt=0)
    method: Literal["cash", "bank", "easypaisa", "jazzcash", "card", "cheque"] = "cash"
    note: str = ""


class Reason(In):
    reason: str = Field(min_length=3)


class Reschedule(In):
    count: int = Field(ge=1, le=120)
    frequency: Literal["weekly", "fortnightly", "monthly"] = "monthly"
    first_due: date


class ExpenseIn(In):
    branch_id: int
    category: str = Field(min_length=2)
    amount: int = Field(gt=0)
    spent_on: date
    note: str = ""


class SettingsIn(In):
    name: str = Field(min_length=2)
    phone: str = ""
    address: str = ""
    remind_before_days: int = Field(ge=0, le=30)
    overdue_repeat_days: int = Field(ge=1, le=60)
    reminder_channel: Literal["whatsapp", "sms"]
    auto_reminders: bool
    tpl_upcoming: str = Field(min_length=10)
    tpl_due: str = Field(min_length=10)
    tpl_overdue: str = Field(min_length=10)


class ProductIn(In):
    name: str = Field(min_length=2)
    sku: str = Field(min_length=1, max_length=40)
    category: str = ""
    brand: str = ""
    cost_price: int = Field(0, ge=0)
    sale_price: int = Field(gt=0)
    warranty_months: int = Field(0, ge=0, le=120)
    min_stock: int = Field(0, ge=0)
    active: bool = True


class StockIn(In):
    product_id: int
    branch_id: int
    qty: int = Field(gt=0, le=100000)
    unit_cost: int = Field(ge=0)
    supplier_id: Optional[int] = None
    party: str = ""
    note: str = ""
    serials: str = Field("", max_length=20000)


class StockAdjust(In):
    product_id: int
    branch_id: int
    qty: int = Field(ge=-100000, le=100000)
    note: str = Field(min_length=3)
    serials: str = Field("", max_length=20000)


class StockTransfer(In):
    product_id: int
    from_branch: int
    to_branch: int
    qty: int = Field(gt=0, le=100000)
    note: str = ""
    serials: str = Field("", max_length=20000)


class ReturnIn(In):
    contract_id: int
    reason: str = Field(min_length=3, max_length=300)
    condition: Literal["resellable", "damaged"]
    refund_amount: int = Field(0, ge=0)


class Decision(In):
    approve: bool
    note: str = ""


class ComplaintIn(In):
    customer_id: int
    contract_id: Optional[int] = None
    category: Literal["product", "warranty", "service", "payment", "staff", "other"]
    priority: Literal["high", "medium", "low"] = "medium"
    subject: str = Field(min_length=3, max_length=150)
    description: str = ""
    assigned_to: Optional[int] = None


class ComplaintUpdate(In):
    status: Literal["open", "in_progress", "resolved", "closed"]
    priority: Literal["high", "medium", "low"]
    assigned_to: Optional[int] = None
    note: str = Field("", max_length=500)


class OptionsIn(In):
    approval_limit: Optional[int] = Field(None, ge=0)
    settle_discount: Optional[int] = Field(None, ge=0, le=100)
    pay_instructions: str = Field("", max_length=600)


class PricingIn(In):
    charge_type: Literal["flat", "monthly"]
    rate: float = Field(ge=0, le=300)
    plan_rates: str = Field("", max_length=500)
    min_down_percent: float = Field(ge=0, le=90)
    max_count: int = Field(ge=1, le=120)
    due_day: int = Field(ge=0, le=28)
    staff_change_rate: bool
    staff_change_due: bool
    late_fee_type: Literal["none", "fixed", "percent"]
    late_fee_value: int = Field(ge=0)
    grace_days: int = Field(ge=0, le=90)
    approval_limit: int = Field(ge=0)
    settle_discount: int = Field(ge=0, le=100)


class ChargeChange(In):
    markup_percent: float = Field(ge=0, le=300)
    reason: str = Field(min_length=3)


class DueChange(In):
    installment_id: int
    due_date: date
    following: bool = False
    remove_late_fee: bool = False
    reason: str = Field(min_length=3)


class Upload(BaseModel):
    filename: str = Field(max_length=150)
    data: str = Field(max_length=8_000_000)  # base64


class AttachmentIn(Upload):
    kind: Literal["photo", "cnic_front", "cnic_back", "guarantor_cnic", "agreement", "other"]


class ImportIn(Upload):
    commit: bool = False


class VisitIn(In):
    kind: Literal["call", "visit", "message"]
    outcome: Literal["promised", "paid", "not_available", "refused", "wrong_address", "other"]
    note: str = Field("", max_length=300)
    promise_date: Optional[date] = None
    promise_amount: int = Field(0, ge=0)
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lng: Optional[float] = Field(None, ge=-180, le=180)


class Assign(In):
    officer_id: Optional[int] = None


class Blacklist(In):
    blacklisted: bool
    reason: str = Field("", max_length=200)


class CollectIn(In):
    contract_id: int
    amount: int = Field(gt=0)
    note: str = Field("", max_length=200)
    lat: Optional[float] = None
    lng: Optional[float] = None


class ClosingIn(In):
    branch_id: int
    opening: int = Field(0, ge=0)  # used only for a branch's very first closing
    counted: int = Field(ge=0)
    handed_over: int = Field(0, ge=0)
    note: str = Field("", max_length=200)


class SupplierIn(In):
    name: str = Field(min_length=2)
    phone: str = ""
    address: str = ""


class SupplierEntryIn(In):
    branch_id: int
    kind: Literal["purchase", "payment"]
    amount: int = Field(gt=0)
    method: Literal["cash", "bank", "easypaisa", "jazzcash", "cheque"] = "cash"
    note: str = ""


class PortalLogin(In):
    cnic: str
    pin: str


class PinChange(In):
    current: str
    new: str = Field(pattern=r"^\d{6}$")


class ClaimIn(In):
    contract_id: int
    amount: int = Field(gt=0)
    method: Literal["bank", "easypaisa", "jazzcash"]
    reference: str = Field(min_length=4, max_length=60)


class PortalComplaint(In):
    contract_id: int
    subject: str = Field(min_length=3, max_length=150)
    description: str = Field("", max_length=1000)


class UnitsIn(In):
    product_id: int
    branch_id: int
    serials: str = Field(min_length=4, max_length=20000)
