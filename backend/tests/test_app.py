import base64
import io
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.config import today
from app.database import SessionLocal
from app.main import app
from app.models import Installment, User
from app.security import hash_password
from app.services import schedule
from create_admin import ensure_plans


def test_schedule_month_end_and_rounding():
    rows = schedule.build(10000, 3, date(2027, 1, 31), "monthly")
    assert [r[1] for r in rows] == [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)]
    assert [r[2] for r in rows] == [3333, 3333, 3334]
    assert schedule.total_with_markup(100000, 20, 20000) == 116000


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as client:
        with SessionLocal() as db:
            ensure_plans(db)
            db.add(User(name="S", email="s@x.pk", role="super_admin", password_hash=hash_password("Password1")))
            db.commit()
        yield client


def login(api, email, password="Password1"):
    r = api.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def make_company(api, sup, name, email, plan="Starter"):
    plan_id = next(p["id"] for p in api.get("/api/platform/plans", headers=sup).json() if p["name"] == plan)
    r = api.post("/api/platform/tenants", headers=sup, json={
        "name": name, "plan_id": plan_id, "months": 1, "admin_name": "Admin", "admin_email": email,
        "admin_password": "Password1"})
    assert r.status_code == 200, r.text
    return r.json(), login(api, email)


def test_full_flow_and_isolation(api):
    sup = login(api, "s@x.pk")
    company, admin = make_company(api, sup, "One", "a@one.pk", "Business")
    _, other = make_company(api, sup, "Two", "a@two.pk")
    main = api.get("/api/branches", headers=admin).json()[0]["id"]
    second = api.post("/api/branches", headers=admin, json={"name": "Second", "code": "b2"}).json()["id"]
    # Starter plan = one branch only
    assert api.post("/api/branches", headers=other, json={"name": "X2", "code": "x2"}).status_code == 400

    cust = api.post("/api/customers", headers=admin, json={
        "branch_id": main, "name": "Ali", "cnic": "42101-1111111-1", "phone": "0300-1234567"}).json()
    contract = api.post("/api/contracts", headers=admin, json={
        "customer_id": cust["id"], "item": "Fridge", "cash_price": 62000, "down_payment": 2000,
        "count": 6, "first_due": str(today())}).json()
    cid = contract["id"]
    assert contract["outstanding"] == 60000

    # accountant of the second branch cannot see the main branch, and cannot use admin screens
    api.post("/api/users", headers=admin, json={"name": "Acc", "email": "acc@one.pk", "role": "accountant",
                                                "branch_id": second, "password": "Password1"})
    acc = login(api, "acc@one.pk")
    assert api.get("/api/contracts", headers=acc).json() == []
    assert api.get(f"/api/contracts/{cid}", headers=acc).status_code == 404
    assert api.get(f"/api/contracts?branch_id={main}", headers=acc).json() == []
    assert api.get("/api/users", headers=acc).status_code == 403
    # another company sees nothing
    assert api.get(f"/api/contracts/{cid}", headers=other).status_code == 404
    assert api.post(f"/api/contracts/{cid}/payments", headers=other, json={"amount": 10}).status_code == 404
    assert api.get("/api/platform/tenants", headers=admin).status_code == 403

    # payment, over-payment, void
    p = api.post(f"/api/contracts/{cid}/payments", headers=admin, json={"amount": 15000}).json()
    d = api.get(f"/api/contracts/{cid}", headers=admin).json()
    assert [i["paid"] for i in d["installments"][:3]] == [10000, 5000, 0]
    assert api.post(f"/api/contracts/{cid}/payments", headers=admin, json={"amount": 60000}).status_code == 400
    assert api.post(f"/api/payments/{p['id']}/void", headers=admin, json={"reason": "mistake"}).status_code == 200
    assert api.get(f"/api/contracts/{cid}", headers=admin).json()["outstanding"] == 60000

    # late fee is applied once, reminders are not duplicated
    with SessionLocal() as db:
        first = db.query(Installment).filter_by(contract_id=cid, seq=1).one()
        first.due_date = today() - timedelta(days=10)
        db.commit()
    r1 = api.post("/api/reminders/run", headers=admin).json()
    r2 = api.post("/api/reminders/run", headers=admin).json()
    assert (r1["late_fees"], r1["queued"], r2["late_fees"], r2["queued"]) == (1, 1, 0, 0)
    assert api.get(f"/api/contracts/{cid}", headers=admin).json()["outstanding"] == 60200
    assert "wa.me/923001234567" in api.get("/api/reminders", headers=admin).json()[0]["wa_link"]

    # reschedule keeps the money identical
    api.post(f"/api/contracts/{cid}/payments", headers=admin, json={"amount": 4200})
    d = api.post(f"/api/contracts/{cid}/reschedule", headers=admin,
                 json={"count": 12, "first_due": str(today() + timedelta(days=5))}).json()
    assert d["outstanding"] == 56000 and sum(i["amount"] for i in d["installments"]) == 60000

    # close the contract
    api.post(f"/api/contracts/{cid}/payments", headers=admin, json={"amount": 56000})
    assert api.get(f"/api/contracts/{cid}", headers=admin).json()["status"] == "completed"
    assert api.get("/api/dashboard", headers=admin).json()["outstanding"] == 0
    assert api.get(f"/api/reports?start={today()}&end={today()}", headers=admin).json()["collected"] == 62200  # includes the Rs 200 late fee

    # suspension blocks the company
    api.put(f"/api/platform/tenants/{company['id']}", headers=sup, json={
        "name": "One", "plan_id": company["plan_id"], "status": "suspended"})
    assert api.get("/api/dashboard", headers=admin).status_code == 402


def test_inventory_returns_and_complaints(api):
    sup = login(api, "s@x.pk")
    _, admin = make_company(api, sup, "Stock Co", "a@stock.pk", "Business")
    _, other = make_company(api, sup, "Other Co", "a@other.pk")
    main = api.get("/api/branches", headers=admin).json()[0]["id"]
    second = api.post("/api/branches", headers=admin, json={"name": "Second", "code": "s2"}).json()["id"]
    pid = api.post("/api/products", headers=admin, json={
        "name": "Phone", "sku": "ph1", "sale_price": 50000, "cost_price": 40000, "warranty_months": 12}).json()["id"]
    cust = api.post("/api/customers", headers=admin, json={
        "branch_id": main, "name": "Umar", "cnic": "42101-2222222-2", "phone": "0300-7654321"}).json()["id"]
    sale = {"customer_id": cust, "product_id": pid, "cash_price": 50000, "down_payment": 10000, "count": 4,
            "first_due": str(today())}
    stock = lambda branch: api.get(f"/api/products?branch_id={branch}", headers=admin).json()[0]["stock"]

    assert api.post("/api/contracts", headers=admin, json=sale).status_code == 400  # no stock
    assert api.get("/api/contracts", headers=admin).json() == []  # and nothing half-saved
    api.post("/api/stock/in", headers=admin, json={"product_id": pid, "branch_id": main, "qty": 3, "unit_cost": 41000})
    move = {"product_id": pid, "from_branch": main, "to_branch": second, "qty": 9}
    assert api.post("/api/stock/transfer", headers=admin, json=move).status_code == 400
    assert api.post("/api/stock/transfer", headers=admin, json=move | {"qty": 1}).status_code == 200
    contract = api.post("/api/contracts", headers=admin, json=sale).json()
    assert contract["item"] == "Phone" and (stock(main), stock(second)) == (1, 1)
    assert api.get("/api/products", headers=other).json() == []
    assert api.post("/api/stock/in", headers=other, json={
        "product_id": pid, "branch_id": main, "qty": 1, "unit_cost": 1}).status_code in (400, 404)

    # complaint with warranty
    x = api.post("/api/complaints", headers=admin, json={
        "customer_id": cust, "contract_id": contract["id"], "category": "warranty", "subject": "Screen issue"}).json()
    assert x["warranty_until"] and x["status"] == "open"
    close = {"status": "resolved", "priority": "medium"}
    assert api.put(f"/api/complaints/{x['id']}", headers=admin, json=close).status_code == 400
    done = api.put(f"/api/complaints/{x['id']}", headers=admin, json=close | {"note": "Replaced screen"}).json()
    assert done["resolved_at"] and len(done["notes"]) == 2
    assert api.get(f"/api/complaints/{x['id']}", headers=other).status_code == 404

    # return: accountant requests, only admin approves
    api.post("/api/users", headers=admin, json={"name": "Acc", "email": "acc@stock.pk", "role": "accountant",
                                                "branch_id": main, "password": "Password1"})
    acc = login(api, "acc@stock.pk")
    ask = {"contract_id": contract["id"], "reason": "Changed mind", "condition": "resellable", "refund_amount": 99999}
    assert api.post("/api/returns", headers=acc, json=ask).status_code == 400
    r = api.post("/api/returns", headers=acc, json=ask | {"refund_amount": 8000}).json()
    assert api.post(f"/api/returns/{r['id']}/decide", headers=acc, json={"approve": True}).status_code == 403
    assert api.post(f"/api/returns/{r['id']}/decide", headers=admin, json={"approve": True}).json()["written_off"] == 40000
    assert api.post(f"/api/returns/{r['id']}/decide", headers=admin, json={"approve": True}).status_code == 400
    assert stock(main) == 2
    assert api.post(f"/api/contracts/{contract['id']}/payments", headers=admin, json={"amount": 100}).status_code == 400
    assert api.get("/api/dashboard", headers=admin).json()["outstanding"] == 0
    rep = api.get(f"/api/reports?start={today()}&end={today()}", headers=admin).json()
    assert (rep["collected"], rep["refunds"], rep["net_cash"]) == (10000, 8000, 2000)

    # cancelling a sale puts the unit back
    c2 = api.post("/api/contracts", headers=admin, json=sale).json()
    assert stock(main) == 1
    api.post(f"/api/contracts/{c2['id']}/cancel", headers=admin, json={"reason": "wrong entry"})
    assert stock(main) == 2


PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()


def b64(book):
    out = io.BytesIO()
    book.save(out)
    return base64.b64encode(out.getvalue()).decode()


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def test_ten_features(api):
    sup = login(api, "s@x.pk")
    _, admin = make_company(api, sup, "Ten Co", "a@ten.pk", "Business")
    _, other = make_company(api, sup, "Else Co", "a@else.pk")
    branch = ok(api.get("/api/branches", headers=admin))[0]["id"]
    for name, email, role in [("Acc", "acc@ten.pk", "accountant"), ("Off", "off@ten.pk", "recovery")]:
        ok(api.post("/api/users", headers=admin, json={"name": name, "email": email, "role": role,
                                                       "branch_id": branch, "password": "Password1"}))
    acc, officer = login(api, "acc@ten.pk"), login(api, "off@ten.pk")
    officer_id = next(u["id"] for u in ok(api.get("/api/users", headers=admin)) if u["role"] == "recovery")

    # 1. import: a bad row saves nothing; a good file saves history without counting it as today's cash
    book = load_workbook(io.BytesIO(api.get("/api/import/template", headers=admin).content))
    sheet = book.worksheets[0]
    sheet.delete_rows(2)
    past = today() - timedelta(days=70)
    good = ["MB", "Old Buyer", "F", "42101-9999999-9", "03001112222", "Khi", "G", "42101-8888888-8", "0300", "TV",
            60000, 10000, 5, "monthly", past, 10000]
    sheet.append(good)
    sheet.append(["ZZ"] + good[1:])
    result = ok(api.post("/api/import", headers=admin, json={"filename": "a.xlsx", "data": b64(book), "commit": True}))
    assert not result["saved"] and len(result["errors"]) == 1 and ok(api.get("/api/customers", headers=admin)) == []
    sheet.delete_rows(3)
    result = ok(api.post("/api/import", headers=admin, json={"filename": "a.xlsx", "data": b64(book), "commit": True}))
    assert result["saved"] and result["contracts"] == 1
    old = ok(api.get("/api/contracts", headers=admin))[0]
    assert old["outstanding"] == 40000 and old["paid_total"] == 20000
    assert ok(api.get("/api/dashboard", headers=admin))["today_collection"] == 0
    assert api.get("/api/import/template", headers=acc).status_code == 403

    # 2. documents
    cid = old["customer_id"]
    bad = {"kind": "photo", "filename": "x.html", "data": base64.b64encode(b"<script>").decode()}
    assert api.post(f"/api/customers/{cid}/files", headers=admin, json=bad).status_code == 400
    ok(api.post(f"/api/customers/{cid}/files", headers=admin, json={"kind": "cnic_front", "filename": "c.png", "data": PNG}))
    fid = ok(api.get(f"/api/customers/{cid}/files", headers=admin))[0]["id"]
    assert api.get(f"/api/files/{fid}", headers=admin).headers["content-type"] == "image/png"
    assert api.get(f"/api/files/{fid}", headers=other).status_code == 404

    # 5 + 6. recovery officer sees only assigned customers and nothing of the office screens
    assert ok(api.get("/api/field/today", headers=officer))["cases"] == []
    assert api.get("/api/contracts", headers=officer).status_code == 403
    assert api.post("/api/field/collect", headers=officer, json={"contract_id": old["id"], "amount": 100}).status_code == 404
    ok(api.put(f"/api/customers/{cid}/officer", headers=admin, json={"officer_id": officer_id}))
    case = ok(api.get("/api/field/today", headers=officer))["cases"][0]
    assert case["overdue"] > 0
    ok(api.post("/api/field/collect", headers=officer, json={"contract_id": old["id"], "amount": 5000, "lat": 24.9, "lng": 67.0}))
    visit = {"kind": "call", "outcome": "promised"}
    assert api.post(f"/api/field/customers/{cid}/visits", headers=officer, json=visit).status_code == 400
    ok(api.post(f"/api/field/customers/{cid}/visits", headers=officer, json=visit | {"promise_date": str(today())}))
    ok(api.put(f"/api/customers/{cid}/blacklist", headers=admin, json={"blacklisted": True, "reason": "Defaulter"}))
    sale = {"customer_id": cid, "item": "Fan", "cash_price": 10000, "count": 2, "first_due": str(today())}
    assert "blacklisted" in api.post("/api/contracts", headers=admin, json=sale).json()["detail"]
    ok(api.put(f"/api/customers/{cid}/blacklist", headers=admin, json={"blacklisted": False}))
    assert ok(api.get(f"/api/customers/{cid}/risk", headers=admin))["warnings"]

    # 8. approval above the limit; nothing is collected until approved
    ok(api.put("/api/options", headers=admin, json={"approval_limit": 50000, "settle_discount": 50, "pay_instructions": "x"}))
    buyer = ok(api.post("/api/customers", headers=acc, json={"branch_id": branch, "name": "New", "cnic": "42101-7777777-7",
                                                             "phone": "03009998888"}))["id"]
    big = {"customer_id": buyer, "item": "Bike", "cash_price": 100000, "markup_percent": 20, "down_payment": 20000,
           "count": 8, "first_due": str(today() + timedelta(days=30))}
    pending = ok(api.post("/api/contracts", headers=acc, json=big))
    assert pending["status"] == "pending" and pending["paid_total"] == 0 and pending["outstanding"] == 0
    assert api.post(f"/api/contracts/{pending['id']}/payments", headers=acc, json={"amount": 10}).status_code == 400
    assert api.post(f"/api/contracts/{pending['id']}/decide", headers=acc, json={"approve": True}).status_code == 403
    live = ok(api.post(f"/api/contracts/{pending['id']}/decide", headers=admin, json={"approve": True}))
    assert live["status"] == "active" and live["paid_total"] == 20000 and live["outstanding"] == 96000

    # 7. early settlement: half of the markup on future installments is given back
    quote = ok(api.get(f"/api/contracts/{live['id']}/settlement", headers=acc))
    assert quote["discount"] == 8000 and quote["payable"] == 88000
    url = f"/api/contracts/{live['id']}/settlement"
    assert api.post(url, headers=acc, json={"amount": 90000}).status_code == 400
    receipt = ok(api.post(url, headers=acc, json={"amount": 88000}))
    assert ok(api.get(f"/api/contracts/{live['id']}", headers=acc))["status"] == "completed"
    assert api.post(f"/api/payments/{receipt['id']}/void", headers=admin, json={"reason": "test"}).status_code == 400

    # 9. supplier ledger
    supplier = ok(api.post("/api/suppliers", headers=acc, json={"name": "Dist"}))["id"]
    product = ok(api.post("/api/products", headers=admin, json={"name": "Iron", "sku": "IR", "sale_price": 3000}))["id"]
    ok(api.post("/api/stock/in", headers=acc, json={"product_id": product, "branch_id": branch, "qty": 10,
                                                   "unit_cost": 2000, "supplier_id": supplier}))
    ok(api.post(f"/api/suppliers/{supplier}/entries", headers=acc, json={"branch_id": branch, "kind": "payment", "amount": 3000}))
    assert ok(api.get("/api/suppliers", headers=acc))[0]["payable"] == 17000
    assert api.get(f"/api/suppliers/{supplier}/ledger", headers=other).status_code == 404

    # 10. portal
    pin = ok(api.post(f"/api/customers/{cid}/portal-pin", headers=admin))["pin"]
    assert api.post("/api/portal/login", json={"cnic": "42101-9999999-9", "pin": "x"}).status_code == 400
    token = ok(api.post("/api/portal/login", json={"cnic": "42101-9999999-9", "pin": pin}))["token"]
    first = {"Authorization": "Bearer " + token}
    assert api.get("/api/portal/me", headers=first).status_code == 403  # must replace the issued PIN
    for weak in (pin, "111111", "123456"):
        assert api.post("/api/portal/pin", headers=first, json={"current": pin, "new": weak}).status_code == 400
    token = ok(api.post("/api/portal/pin", headers=first, json={"current": pin, "new": "482915"}))["token"]
    assert api.get("/api/portal/me", headers=first).status_code == 401  # old session ends
    portal = {"Authorization": "Bearer " + token}
    assert api.get("/api/customers", headers=portal).status_code == 401  # never a staff token
    assert api.get("/api/portal/me", headers=admin).status_code == 401
    assert len(ok(api.get("/api/portal/me", headers=portal))["contracts"]) == 1
    claim = {"contract_id": old["id"], "amount": 1000, "method": "easypaisa", "reference": "TX12345"}
    ok(api.post("/api/portal/claims", headers=portal, json=claim))
    assert api.post("/api/portal/claims", headers=portal, json=claim).status_code == 400
    assert api.post("/api/portal/claims", headers=portal, json=claim | {"contract_id": live["id"]}).status_code == 404
    ok(api.post("/api/portal/complaints", headers=portal, json={"contract_id": old["id"], "subject": "Remote broken"}))
    claim_id = ok(api.get("/api/claims", headers=acc))[0]["id"]
    ok(api.post(f"/api/claims/{claim_id}/decide", headers=acc, json={"approve": True}))
    assert api.post(f"/api/claims/{claim_id}/decide", headers=acc, json={"approve": True}).status_code == 400

    # 3. cash closing locks the day
    figures = ok(api.get(f"/api/closing/preview?branch_id={branch}", headers=acc))
    assert figures["cash_in"] == 5000 + 20000 + 88000 and figures["cash_out"] == 3000
    counted = figures["expected"] - 500
    body = {"branch_id": branch, "counted": counted, "handed_over": 100000}
    assert api.post("/api/closings", headers=acc, json=body).status_code == 400  # needs a reason
    closing = ok(api.post("/api/closings", headers=acc, json=body | {"note": "short"}))
    assert closing["difference"] == -500
    late = api.post(f"/api/contracts/{old['id']}/payments", headers=acc, json={"amount": 100})
    assert late.status_code == 400 and "closed" in late.json()["detail"]
    ok(api.post(f"/api/contracts/{old['id']}/payments", headers=acc, json={"amount": 100, "method": "bank"}))
    assert api.delete(f"/api/closings/{closing['id']}", headers=acc).status_code == 403
    ok(api.delete(f"/api/closings/{closing['id']}", headers=admin))
    ok(api.post(f"/api/contracts/{old['id']}/payments", headers=acc, json={"amount": 100}))

    # 4. backup is for the platform owner only
    assert api.get("/api/backups", headers=admin).status_code == 403
    name = ok(api.post("/api/backups", headers=sup))["name"]
    assert api.get(f"/api/backups/{name}", headers=sup).content.startswith(b"SQLite format 3")
    (__import__("app.services.backup", fromlist=["x"]).FOLDER / name).unlink()


def test_serials_and_profit(api):
    sup = login(api, "s@x.pk")
    _, admin = make_company(api, sup, "Unit Co", "a@unit.pk", "Business")
    branches = [b["id"] for b in ok(api.get("/api/branches", headers=admin))]
    first = branches[0]
    second = ok(api.post("/api/branches", headers=admin, json={"name": "Two", "code": "TWO"}))["id"]
    product = ok(api.post("/api/products", headers=admin, json={"name": "Phone", "sku": "PH", "sale_price": 50000}))["id"]
    stock_in = {"product_id": product, "branch_id": first, "qty": 3, "unit_cost": 40000, "serials": "imei-1111\nimei-2222"}
    assert api.post("/api/stock/in", headers=admin, json=stock_in).status_code == 400  # 3 pieces, 2 serials
    ok(api.post("/api/stock/in", headers=admin, json=stock_in | {"serials": "imei-1111\nimei-2222\nimei-3333"}))
    assert api.post("/api/stock/in", headers=admin, json=stock_in | {"qty": 1, "serials": "IMEI-1111"}).status_code == 400
    buyer = ok(api.post("/api/customers", headers=admin, json={"branch_id": first, "name": "Buyer", "cnic": "42101-3333333-3",
                                                               "phone": "03001234567"}))["id"]
    sale = {"customer_id": buyer, "product_id": product, "cash_price": 50000, "markup_percent": 20, "count": 5,
            "first_due": str(today() + timedelta(days=30))}
    refused = api.post("/api/contracts", headers=admin, json=sale)  # every piece has a serial, so one must be chosen
    assert refused.status_code == 400 and "IMEI" in refused.json()["detail"]
    units = {u["serial"]: u for u in ok(api.get("/api/units", headers=admin))}
    sold = ok(api.post("/api/contracts", headers=admin, json=sale | {"unit_id": units["IMEI-1111"]["id"]}))
    assert sold["serial_no"] == "IMEI-1111"
    again = sale | {"unit_id": units["IMEI-1111"]["id"]}
    assert api.post("/api/contracts", headers=admin, json=again).status_code == 400

    move = {"product_id": product, "from_branch": first, "to_branch": second, "qty": 1}
    assert api.post("/api/stock/transfer", headers=admin, json=move).status_code == 400
    ok(api.post("/api/stock/transfer", headers=admin, json=move | {"serials": "imei-2222"}))
    assert next(u for u in ok(api.get("/api/units", headers=admin)) if u["serial"] == "IMEI-2222")["branch_id"] == second

    report = ok(api.get("/api/profit", headers=admin))
    assert report["sales"] == {"units": 1, "sales": 60000, "cost": 40000, "profit": 20000} and report["net"] == 20000
    assert report["by_product"][0]["profit"] == 20000 and report["by_month"][0]["units"] == 1
    ok(api.post("/api/expenses", headers=admin, json={"branch_id": first, "category": "Rent", "amount": 5000,
                                                     "spent_on": str(today())}))
    ok(api.post("/api/stock/adjust", headers=admin, json={"product_id": product, "branch_id": first, "qty": -1,
                                                         "note": "stolen", "serials": "imei-3333"}))
    report = ok(api.get("/api/profit", headers=admin))
    assert report["stock_loss"] == 40000 and report["net"] == 20000 - 5000 - 40000
    ok(api.post(f"/api/contracts/{sold['id']}/cancel", headers=admin, json={"reason": "wrong sale"}))
    assert next(u for u in ok(api.get("/api/units", headers=admin)) if u["serial"] == "IMEI-1111")["status"] == "in_stock"
    assert ok(api.get("/api/profit", headers=admin))["sales"]["units"] == 0


def test_admin_controls_charges_and_due_dates(api):
    sup = login(api, "s@x.pk")
    _, admin = make_company(api, sup, "Rules", "a@rules.pk", "Business")
    branch = api.get("/api/branches", headers=admin).json()[0]["id"]
    api.post("/api/users", headers=admin, json={"name": "Acc", "email": "acc@rules.pk", "password": "Password1",
                                                "role": "accountant", "branch_id": branch})
    staff = login(api, "acc@rules.pk")
    rules = {"charge_type": "monthly", "rate": 2, "plan_rates": "6=1.5", "min_down_percent": 10, "max_count": 12,
             "due_day": 10, "staff_change_rate": False, "staff_change_due": False, "late_fee_type": "fixed",
             "late_fee_value": 300, "grace_days": 3, "approval_limit": 0, "settle_discount": 40}
    assert api.put("/api/pricing", headers=staff, json=rules).status_code == 403
    saved = api.put("/api/pricing", headers=admin, json=rules).json()
    assert saved["percent"]["monthly"]["12"] == 24 and saved["percent"]["monthly"]["6"] == 9
    assert api.put("/api/pricing", headers=admin, json=rules | {"plan_rates": "abc"}).status_code == 400
    customer = api.post("/api/customers", headers=staff, json={
        "branch_id": branch, "name": "Buyer", "cnic": "42101-1111111-1", "phone": "0300-1111111"}).json()["id"]
    sale = {"customer_id": customer, "item": "Fan", "cash_price": 100000, "markup_percent": 0, "down_payment": 5000,
            "count": 12, "first_due": str(today() + timedelta(days=3))}
    assert api.post("/api/contracts", headers=staff, json=sale).status_code == 400  # down payment too small
    c = api.post("/api/contracts", headers=staff, json=sale | {"down_payment": 20000}).json()
    assert c["markup_percent"] == 24 and c["total_price"] == 119200
    assert c["first_due"].endswith("-10")
    cid = c["id"]
    url = f"/api/contracts/{cid}"
    first = api.get(url, headers=admin).json()["installments"][0]
    api.post(url + "/payments", headers=admin, json={"amount": first["amount"]})
    assert api.post(url + "/charges", headers=staff, json={"markup_percent": 10, "reason": "deal"}).status_code == 403
    d = api.post(url + "/charges", headers=admin, json={"markup_percent": 10, "reason": "deal"}).json()
    rows = d["installments"]
    assert d["total_price"] == 108000 and rows[0]["paid"] == first["amount"]
    assert sum(r["amount"] for r in rows) == 108000 - 20000
    second, third = rows[1], rows[2]
    body = {"installment_id": second["id"], "reason": "salary date"}
    assert api.post(url + "/due-dates", headers=admin,
                    json=body | {"due_date": third["due_date"]}).status_code == 400
    moved = date.fromisoformat(third["due_date"]) + timedelta(days=5)
    d = api.post(url + "/due-dates", headers=admin,
                 json=body | {"due_date": str(moved), "following": True}).json()
    assert d["installments"][1]["due_date"] == str(moved)
    assert d["installments"][2]["due_date"] == str(schedule.due_date(moved, 1, "monthly"))
    paid = body | {"installment_id": first["id"], "due_date": str(moved)}
    assert api.post(url + "/due-dates", headers=admin, json=paid).status_code == 400
