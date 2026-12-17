"""Large demo data (1000+ records in every module) for the demo company (admin@alnoor.pk).

    python seed_bulk.py

It only adds records, makes a backup first and saves everything in one step (all or nothing).
Every name, CNIC, phone number and IMEI is made up.
"""
import base64
import random
import struct
import zlib
from collections import defaultdict
from datetime import datetime, time, timedelta

from sqlalchemy import select

from app.config import today
from app.database import Base, SessionLocal, engine
from app.models import (Allocation, Attachment, AuditLog, Branch, CashClosing, Complaint, ComplaintNote, Contract,
                        Customer, CustomerProfile, Expense, Installment, Payment, PaymentClaim, Plan, Product,
                        ProductUnit, Reminder, SaleReturn, Settlement, StockMovement, Supplier, SupplierEntry, Tenant,
                        User, Visit)
from app.security import hash_password
from app.services import backup, english, jobs, notify, schedule

N = 1000
MARKER = "BLK-0001"  # first bulk product

FIRST_M = ["Ahmed", "Ali", "Bilal", "Faisal", "Hamza", "Imran", "Junaid", "Kamran", "Nadeem", "Owais", "Rashid",
           "Saad", "Salman", "Tariq", "Usman", "Waqas", "Zeeshan", "Adnan", "Asif", "Danish", "Farhan", "Noman",
           "Shahid", "Yasir", "Arslan"]
FIRST_F = ["Ayesha", "Hina", "Sadia", "Nadia", "Rabia", "Zainab", "Mariam", "Shazia", "Farah", "Kiran",
           "Mehwish", "Sana", "Amna", "Bushra", "Uzma"]
LAST = ["Khan", "Ahmed", "Sheikh", "Qureshi", "Siddiqui", "Raza", "Iqbal", "Mahmood", "Butt", "Malik", "Ansari",
        "Hussain", "Shah", "Farooqui", "Memon", "Baloch", "Abbasi", "Mirza", "Javed", "Akhtar"]
AREAS = ["Saddar", "Gulshan-e-Iqbal", "Nazimabad", "Korangi", "Malir", "North Karachi", "Orangi", "Liaquatabad",
         "Gulistan-e-Jauhar", "Landhi", "FB Area", "Surjani Town"]
BRANCHES = [("Saddar Branch", "SDR"), ("Gulshan Branch", "GUL"), ("Nazimabad Branch", "NZB"),
            ("Korangi Branch", "KRG"), ("Malir Branch", "MLR")]
# category, brands, item, lowest cost, highest cost, has serial
CATALOG = [
    ("Mobiles", ["Samsung", "Vivo", "Oppo", "Infinix", "Tecno", "Xiaomi"], "Smartphone", 18000, 110000, True),
    ("Bikes", ["Honda", "Yamaha", "Suzuki", "United", "Road Prince"], "Motorcycle", 90000, 230000, True),
    ("Appliances", ["Haier", "Dawlance", "Gree", "PEL", "Orient"], "Inverter AC", 85000, 170000, True),
    ("Appliances", ["Haier", "Dawlance", "PEL", "Orient", "Waves"], "Refrigerator", 55000, 135000, True),
    ("Appliances", ["Super Asia", "Haier", "Dawlance", "Boss"], "Washing Machine", 22000, 65000, False),
    ("Electronics", ["TCL", "Haier", "Samsung", "EcoStar", "Changhong"], "LED TV", 30000, 140000, True),
    ("Computers", ["Dell", "HP", "Lenovo", "Acer"], "Laptop", 45000, 180000, True),
    ("Furniture", ["Interwood", "Habitt", "Local"], "Furniture Set", 25000, 120000, False),
    ("Kitchen", ["Philips", "Anex", "Westpoint", "Dawlance"], "Kitchen Appliance", 6000, 35000, False),
]


def png(color) -> bytes:
    w, h = 240, 150
    raw = b"".join(b"\x00" + bytes(color) * w for _ in range(h))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def at(day, hour=None):
    """A time on that day, never in the future."""
    moment = datetime.combine(day, time(hour or random.randint(10, 19), random.randint(0, 59)))
    return min(moment, datetime.combine(today(), time(0, 1))) if day >= today() else moment


def person():
    return f"{random.choice(FIRST_M + FIRST_F)} {random.choice(LAST)}"


def main():
    random.seed(11)
    Base.metadata.create_all(engine)
    if notify.configured("whatsapp") or notify.configured("sms"):
        raise SystemExit("A WhatsApp/SMS gateway is configured. Demo phone numbers must not receive messages; "
                         "remove the gateway settings and run again.")
    now_day = today()
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@alnoor.pk"))
        if not admin:
            raise SystemExit("Demo company not found. Run seed_demo.py first.")
        tid = admin.tenant_id
        if db.scalar(select(Product.id).where(Product.tenant_id == tid, Product.sku == MARKER)):
            raise SystemExit("The 1000-record demo data already exists; nothing changed.")
    if backup.available():
        print("Creating a backup first:", backup.create())
    print("Adding demo data, this can take a few minutes...")

    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@alnoor.pk"))
        tenant = db.get(Tenant, tid)

        def save(items):
            db.add_all(items)
            db.flush()
            return items

        # a plan without limits, so new records can still be added from the screen
        plan = db.scalar(select(Plan).where(Plan.name == "Demo Unlimited"))
        if not plan:
            plan = save([Plan(name="Demo Unlimited", price=0, max_branches=100, max_users=1000,
                              max_customers=100000, active=False)])[0]
        tenant.plan_id = plan.id
        tenant.expires_at = max(tenant.expires_at, schedule.add_months(now_day, 12))

        # ---------- branches and staff ----------
        branches = list(db.scalars(select(Branch).where(Branch.tenant_id == tid, Branch.active.is_(True))
                                   .order_by(Branch.id)))
        codes = set(db.scalars(select(Branch.code).where(Branch.tenant_id == tid)))
        for name, code in BRANCHES:
            if len(branches) < 5 and code not in codes:
                branches += save([Branch(tenant_id=tid, name=name, code=code, city="Karachi")])
        accountants, officers = {}, {}
        for branch in branches:
            for role, store, prefix, password, title in [
                    ("accountant", accountants, "accounts", "Account@123", "Accountant"),
                    ("recovery", officers, "officer", "Officer@123", "Recovery Officer")]:
                user = db.scalar(select(User).where(User.tenant_id == tid, User.role == role,
                                                    User.branch_id == branch.id, User.active.is_(True)))
                if not user:
                    email = f"{prefix}.{branch.code.lower()}@alnoor.pk"
                    user = db.scalar(select(User).where(User.email == email)) or save([User(
                        tenant_id=tid, branch_id=branch.id, name=f"{title} {branch.name}", email=email,
                        role=role, password_hash=hash_password(password))])[0]
                store[branch.id] = user

        # ---------- suppliers ----------
        words = ["Karachi", "Indus", "Pak", "Crescent", "Sindh", "Metro", "Royal", "City", "National", "Star"]
        kinds = ["Electronics", "Traders", "Distributors", "Motors", "Enterprises"]
        suppliers = save([Supplier(tenant_id=tid, name=f"{random.choice(words)} {random.choice(kinds)} {i:04d}",
                                   phone=f"021-{3000000 + i}", address=f"{random.choice(AREAS)}, Karachi")
                          for i in range(1, N + 1)])
        entries = []
        for i, s in enumerate(suppliers):
            branch = random.choice(branches)
            day = now_day - timedelta(days=random.randint(5, 300))
            amount = random.randrange(50000, 900000, 500)
            entries.append(SupplierEntry(tenant_id=tid, supplier_id=s.id, branch_id=branch.id, day=day,
                                         kind="purchase", amount=amount, note=f"Invoice {2000 + i}",
                                         user_name=admin.name))
            if i % 3:
                entries.append(SupplierEntry(
                    tenant_id=tid, supplier_id=s.id, branch_id=branch.id,
                    day=min(day + timedelta(days=random.randint(1, 30)), now_day - timedelta(days=1)),
                    kind="payment", amount=amount * random.choice([50, 75, 100]) // 100,
                    method=random.choice(["bank", "cheque"]), note="Payment", user_name=admin.name))
        save(entries)

        # ---------- products ----------
        products, serialised = [], set()
        for i in range(1, N + 1):
            category, brands, item, low, high, serial = CATALOG[i % len(CATALOG)]
            brand = brands[(i // len(CATALOG)) % len(brands)]
            cost = random.randrange(low, high, 500)
            p = Product(tenant_id=tid, name=f"{brand} {item} {brand[:2].upper()}-{100 + i}", sku=f"BLK-{i:04d}",
                        category=category, brand=brand, cost_price=cost,
                        sale_price=int(cost * random.uniform(1.12, 1.25)) // 500 * 500,
                        warranty_months=random.choice([0, 6, 12, 24]), min_stock=random.choice([1, 2, 3, 5]))
            products.append(p)
            if serial:
                serialised.add(p.sku)
        save(products)

        # ---------- customers and profiles ----------
        pin = hash_password("123456")
        used = set(db.scalars(select(Customer.cnic).where(Customer.tenant_id == tid)))
        customers = []
        for i in range(1, N + 1):
            cnic = f"42101-{7000000 + i}-{i % 9 + 1}"
            if cnic in used:
                raise SystemExit(f"CNIC {cnic} already exists; nothing changed.")
            name = person()
            branch = branches[i % len(branches)]
            customers.append(Customer(
                tenant_id=tid, branch_id=branch.id, name=name,
                father_name=f"{random.choice([x for x in FIRST_M if x != name.split()[0]])} {name.split()[-1]}", cnic=cnic, phone=f"0300-{7000000 + i}",
                address=f"House {random.randint(1, 400)}, Street {random.randint(1, 30)}, "
                        f"{random.choice(AREAS)}, Karachi",
                guarantor_name=person(), guarantor_cnic=f"42101-{8000000 + i}-{i % 7 + 1}",
                guarantor_phone=f"0321-{7000000 + i}", guarantor_address=f"{random.choice(AREAS)}, Karachi",
                created_at=at(now_day - timedelta(days=random.randint(360, 420)))))
        save(customers)
        save([CustomerProfile(
            customer_id=c.id, tenant_id=tid, officer_id=officers[c.branch_id].id if i % 4 else None,
            blacklisted=i % 67 == 0, blacklist_reason="Repeated non-payment (demo)" if i % 67 == 0 else "",
            pin_hash=pin, pin_version=1) for i, c in enumerate(customers, 1)])
        colors = [png(c) for c in [(99, 102, 241), (16, 185, 129), (245, 158, 11), (14, 165, 233)]]
        kinds = ["photo", "cnic_front", "cnic_back", "guarantor_cnic"]
        save([Attachment(tenant_id=tid, customer_id=c.id, kind=kinds[i % 4], filename=f"{kinds[i % 4]}-{c.id}.png",
                         mime="image/png", data=colors[i % 4], uploaded_by=admin.name)
              for i, c in enumerate(customers)])

        # ---------- contracts ----------
        # 1000 waiting for approval, 2000 real sales (some returned or settled below)
        contracts, chosen = [], []
        for i in range(3 * N):
            customer = customers[i % N]
            product = products[i % N] if i < N else random.choice(products)
            pending = i >= 2 * N
            sale_date = now_day - timedelta(days=random.randint(0, 6) if pending else random.randint(0, 360))
            down = int(product.sale_price * random.choice([0.15, 0.2, 0.25, 0.3])) // 500 * 500
            markup = random.choice([15, 20, 25, 30])
            count = random.choice([6, 8, 10, 12])
            first = schedule.add_months(sale_date, 1)
            total = schedule.total_with_markup(product.sale_price, markup, down)
            contracts.append(Contract(
                tenant_id=tid, branch_id=customer.branch_id, customer_id=customer.id, item=product.name,
                cash_price=product.sale_price, markup_percent=markup, total_price=total, down_payment=down,
                count=count, sale_date=sale_date, first_due=first, status="pending" if pending else "active",
                created_by=accountants[customer.branch_id].id))
            chosen.append(product)
        save(contracts)
        by_branch = {b.id: b for b in branches}
        for c in contracts:
            c.number = f"{by_branch[c.branch_id].code}-{c.id:05d}"
        schedules = []
        for c in contracts:
            rows = [Installment(tenant_id=tid, contract_id=c.id, seq=seq, due_date=due, amount=amount,
                                paid=0, late_fee=0, late_fee_paid=0, late_fee_done=False)
                    for seq, due, amount in schedule.build(c.total_price - c.down_payment, c.count,
                                                           c.first_due, "monthly")]
            schedules.append(rows)
        save([row for rows in schedules for row in rows])

        # ---------- payments ----------
        methods = ["cash"] * 6 + ["easypaisa", "jazzcash", "bank", "card"]
        receipts = []  # (payment, installment, principal)
        collected = defaultdict(int)  # cash per (branch, day)

        def receipt(c, amount, day, method, kind="installment", inst=None, note=""):
            p = Payment(tenant_id=tid, branch_id=c.branch_id, contract_id=c.id, amount=amount, kind=kind,
                        method=method, note=note, paid_on=day, received_by=accountants[c.branch_id].id)
            receipts.append((p, inst, amount))
            if method == "cash":
                collected[c.branch_id, day] += amount
            return p

        for i, (c, rows) in enumerate(zip(contracts, schedules)):
            if c.status == "pending":
                continue
            receipt(c, c.down_payment, c.sale_date, "cash", "down_payment")
            due = [x for x in rows if x.due_date <= now_day]
            behaviour = random.random()
            paid = len(due) if behaviour < 0.65 else max(0, len(due) - random.randint(1, 4))
            for x in due[:paid]:
                day = min(now_day, max(c.sale_date, x.due_date - timedelta(days=random.randint(-2, 4))))
                receipt(c, x.amount, day, random.choice(methods), inst=x)
                x.paid = x.amount

        # ---------- early settlements ----------
        settled = []
        for c, rows in list(zip(contracts, schedules))[N:2 * N]:
            if len(settled) >= 150 or c.status != "active":
                continue
            left = [x for x in rows if x.paid < x.amount]
            if not left or any(x.due_date <= now_day for x in left):
                continue
            markup_share = (c.total_price - c.cash_price) / (c.total_price - c.down_payment)
            cuts = [int(x.amount * markup_share * 0.5) for x in left]
            total = sum(x.amount for x in left) - sum(cuts)
            p = receipt(c, total, now_day - timedelta(days=random.randint(0, 3)), "bank", note="Early settlement")
            receipts.pop()
            for x, cut in zip(left, cuts):
                x.amount -= cut
                x.paid = x.amount
            c.total_price -= sum(cuts)
            c.status = "completed"
            settled.append((c, p, left, sum(cuts)))

        for c, rows in zip(contracts, schedules):
            if c.status == "active" and all(x.paid >= x.amount for x in rows):
                c.status = "completed"

        save([p for p, _, _ in receipts] + [p for _, p, _, _ in settled])
        for p in [p for p, _, _ in receipts] + [p for _, p, _, _ in settled]:
            p.receipt_no = f"{by_branch[p.branch_id].code}-R{p.id:06d}"
        allocations = [Allocation(payment_id=p.id, installment_id=x.id, principal=amount, late_fee=0)
                       for p, x, amount in receipts if x is not None]
        allocations += [Allocation(payment_id=p.id, installment_id=x.id, principal=x.amount, late_fee=0)
                        for _, p, left, _ in settled for x in left]
        save(allocations)
        save([Settlement(tenant_id=tid, contract_id=c.id, payment_id=p.id, discount=d) for c, p, _, d in settled])

        # ---------- returns: 250 approved, 150 pending, 600 rejected ----------
        paid_by = defaultdict(int)
        for p, _, amount in receipts:
            paid_by[p.contract_id] += amount
        reasons = ["Customer cannot continue the plan", "Product fault", "Wrong model delivered",
                   "Customer is moving to another city", "Not satisfied with the product"]
        candidates = [i for i in range(2 * N) if contracts[i].status in ("active", "completed")]
        returns, returned = [], {}
        for n, i in enumerate(random.sample(candidates, N)):
            c, rows = contracts[i], schedules[i]
            status = "approved" if n < 250 else "pending" if n < 400 else "rejected"
            requested = max(c.sale_date, now_day - timedelta(days=random.randint(1, 45)))
            condition = "damaged" if n % 5 == 0 else "resellable"
            r = SaleReturn(tenant_id=tid, branch_id=c.branch_id, contract_id=c.id, reason=random.choice(reasons),
                           condition=condition, refund_amount=0, written_off=0, status=status,
                           requested_by=accountants[c.branch_id].name, requested_on=requested,
                           decided_by=admin.name if status != "pending" else "",
                           decided_on=requested if status != "pending" else None)
            if status == "approved":
                r.written_off = sum(x.amount - x.paid for x in rows)
                r.refund_amount = paid_by[c.id] // 5 // 500 * 500
                c.status = "returned"
                returned[i] = condition
            returns.append(r)
        save(returns)
        for r in returns:
            r.number = f"{by_branch[r.branch_id].code}-RT{r.id:05d}"

        # ---------- stock and IMEI / serials ----------
        sold = defaultdict(list)
        for i, c in enumerate(contracts):
            sold[chosen[i].sku, c.branch_id].append(i)
        movements, units, serial_no = [], [], 0

        def serial(product):
            nonlocal serial_no
            serial_no += 1
            prefix = "IMEI" if product.category == "Mobiles" else "CHASSIS" if product.category == "Bikes" else "SN"
            return f"BULK-{prefix}-{serial_no:07d}"

        keys = set(sold) | {(p.sku, random.choice(branches).id) for p in products}
        by_sku = {p.sku: p for p in products}
        for sku, branch_id in sorted(keys):
            p, sales = by_sku[sku], sold.get((sku, branch_id), [])
            spare = random.choice([0, 1, 2, 4, 6, 8, 12])
            first_day = min([contracts[i].sale_date for i in sales] + [now_day]) - timedelta(days=3)
            common = dict(tenant_id=tid, branch_id=branch_id, product_id=p.id, unit_cost=p.cost_price,
                          user_name=admin.name)
            if len(sales) + spare:
                movements.append(StockMovement(qty=len(sales) + spare, kind="purchase", at=at(first_day, 10),
                                               party=random.choice(suppliers).name, note="Stock received", **common))
            for i in sales:
                c = contracts[i]
                movements.append(StockMovement(qty=-1, kind="sale", contract_id=c.id, note=c.number,
                                               at=at(c.sale_date), **common))
                if i in returned and returned[i] == "resellable":
                    movements.append(StockMovement(qty=1, kind="return", contract_id=c.id, note=c.number, **common))
                if sku in serialised:
                    number = serial(p)
                    c.serial_no = number
                    status = "sold"
                    if i in returned:
                        status = "in_stock" if returned[i] == "resellable" else "damaged"
                    units.append(ProductUnit(tenant_id=tid, branch_id=branch_id, product_id=p.id, serial=number,
                                             contract_id=None if status == "in_stock" else c.id, status=status,
                                             added_on=first_day))
            if sku in serialised:
                units += [ProductUnit(tenant_id=tid, branch_id=branch_id, product_id=p.id, serial=serial(p),
                                      status="in_stock", added_on=first_day) for _ in range(spare)]
        save(movements)
        save(units)

        # ---------- complaints ----------
        subjects = {"product": "Product is not working properly", "warranty": "Warranty claim",
                    "service": "Late delivery of the item", "payment": "Receipt not received",
                    "staff": "Feedback about staff behaviour", "other": "General query"}
        real = contracts[:2 * N]
        complaints = []
        for c in random.sample(real, N):
            category = random.choice(list(subjects))
            priority = random.choice(["high", "medium", "low"])
            status = random.choice(["open", "in_progress", "resolved", "closed", "closed"])
            created = at(max(c.sale_date, now_day - timedelta(days=random.randint(0, 90))))
            complaints.append(Complaint(
                tenant_id=tid, branch_id=c.branch_id, customer_id=c.customer_id, contract_id=c.id,
                category=category, priority=priority, subject=subjects[category],
                description=f"{subjects[category]} - {c.item}", status=status,
                assigned_to=accountants[c.branch_id].id, created_at=created,
                due_at=created + timedelta(days={"high": 1, "medium": 3, "low": 7}[priority]),
                resolved_at=created + timedelta(hours=20) if status in ("resolved", "closed") else None))
        save(complaints)
        for x in complaints:
            x.number = f"{by_branch[x.branch_id].code}-C{x.id:05d}"
        save([ComplaintNote(complaint_id=x.id, user_name=admin.name, note="Complaint registered", at=x.created_at)
              for x in complaints])

        # ---------- follow-ups, online claims ----------
        outcomes = ["promised", "not_available", "refused", "other", "paid"]
        notes = {"promised": "Will pay soon", "not_available": "Nobody at home", "refused": "Refused to pay",
                 "other": "Spoke to guarantor", "paid": "Paid at the door"}
        visits = []
        for i in range(2 * N):
            c = customers[i % N]
            outcome = random.choice(outcomes)
            day = now_day - timedelta(days=random.randint(0, 60))
            visits.append(Visit(tenant_id=tid, customer_id=c.id, user_id=officers[c.branch_id].id,
                                kind=random.choice(["call", "visit", "message"]), outcome=outcome,
                                note=notes[outcome], at=at(day),
                                promise_date=day + timedelta(days=random.randint(1, 15)) if outcome == "promised" else None,
                                promise_amount=random.randrange(2000, 15000, 500) if outcome == "promised" else 0))
        visits.sort(key=lambda v: v.at)  # the newest visit gets the highest id
        save(visits)
        open_contracts = [(c, rows) for c, rows in zip(contracts, schedules) if c.status == "active"]
        claims = []
        for i in range(N):
            c, rows = open_contracts[i % len(open_contracts)]
            status = "pending" if i % 3 == 0 else "rejected"
            claims.append(PaymentClaim(
                tenant_id=tid, branch_id=c.branch_id, contract_id=c.id,
                amount=next(x.amount - x.paid for x in rows if x.paid < x.amount),
                method=random.choice(["bank", "easypaisa", "jazzcash"]), reference=f"DEMO{900000 + i}",
                status=status, decided_by=admin.name if status == "rejected" else "",
                note="Transaction not found" if status == "rejected" else "",
                at=at(now_day - timedelta(days=random.randint(0, 20)))))
        save(claims)

        # ---------- expenses ----------
        categories = [("Staff tea", 300, 2500), ("Fuel", 1000, 6000), ("Electricity", 3000, 15000),
                      ("Stationery", 200, 3000), ("Repairs", 500, 8000), ("Rent", 8000, 20000)]
        expenses = []
        for i in range(N):
            category, low, high = random.choice(categories)
            branch = branches[i % len(branches)]
            expenses.append(Expense(tenant_id=tid, branch_id=branch.id, category=category,
                                    amount=random.randrange(low, high, 100), note=f"Voucher {5000 + i}",
                                    spent_on=now_day - timedelta(days=random.randint(0, 200)),
                                    created_by=accountants[branch.id].id))
        save(expenses)

        # ---------- cash closings: 200 past days for every branch ----------
        spent = defaultdict(int)
        for e in expenses:
            spent[e.branch_id, e.spent_on] += e.amount
        for r in returns:
            if r.status == "approved":
                spent[r.branch_id, r.decided_on] += r.refund_amount
        taken = {(x.branch_id, x.day) for x in db.scalars(select(CashClosing).where(CashClosing.tenant_id == tid))}
        closings = []
        for branch in branches[:5]:
            carry = 50000
            for back in range(200, 0, -1):
                day = now_day - timedelta(days=back)
                if (branch.id, day) in taken:
                    continue
                cash_in, cash_out = collected[branch.id, day], spent[branch.id, day]
                expected = carry + cash_in - cash_out
                counted = max(0, expected + random.choice([0] * 18 + [-100, 50]))
                handed = max(0, counted - 50000)
                closings.append(CashClosing(
                    tenant_id=tid, branch_id=branch.id, day=day, opening=carry, cash_in=cash_in, cash_out=cash_out,
                    counted=counted, handed_over=handed, difference=counted - expected,
                    closed_by=accountants[branch.id].name,
                    note="" if counted == expected else "Small cash difference"))
                carry = counted - handed
        save(closings)

        # ---------- reminder history ----------
        history, owner = [], {c.id: c for c in customers}
        for c, rows in zip(contracts, schedules):
            if len(history) >= N:
                break
            x = next((x for x in rows if x.due_date < now_day and x.paid >= x.amount), None)
            if x is None:
                continue
            customer = owner[c.customer_id]
            history.append(Reminder(
                tenant_id=tid, branch_id=c.branch_id, installment_id=x.id, kind="due", for_date=x.due_date,
                channel="whatsapp", phone=customer.phone, status="sent", sent_at=at(x.due_date, 9), error="",
                message=f"Dear {customer.name}, your installment of Rs {x.amount:,} ({c.item}) is due today. "
                        f"Please pay it. - {tenant.name}"))
        save(history)

        actions = ["customer.save", "contract.create", "payment.receive", "expense.add", "stock.in",
                   "followup.add", "product.save"]
        save([AuditLog(tenant_id=tid, user_name=random.choice([admin] + list(accountants.values())).name,
                       action=random.choice(actions), detail=f"Demo activity {i + 1}",
                       at=at(now_day - timedelta(days=random.randint(1, 90)))) for i in range(N)])
        db.commit()

    english.apply()
    print("Calculating late fees and today's reminders...")
    with SessionLocal() as db:
        jobs.run_for_tenant(db, db.get(Tenant, tid))

    from sqlalchemy import func
    with SessionLocal() as db:
        print("\nRecords now in the demo company:")
        for label, model in [("Customers", Customer), ("Products", Product), ("Suppliers", Supplier),
                             ("Sales / contracts", Contract), ("Installments", Installment), ("Payments", Payment),
                             ("Stock movements", StockMovement), ("IMEI / serials", ProductUnit),
                             ("Returns", SaleReturn), ("Complaints", Complaint), ("Follow-ups", Visit),
                             ("Documents", Attachment), ("Online payment claims", PaymentClaim),
                             ("Expenses", Expense), ("Cash closings", CashClosing), ("Reminders", Reminder),
                             ("Supplier entries", SupplierEntry), ("Audit log", AuditLog)]:
            print(f"  {label:<22} {db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tid)):>7,}")
    print("\nDone. Sign in with admin@alnoor.pk / Admin@123")


if __name__ == "__main__":
    main()
