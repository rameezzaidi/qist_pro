"""Books, profit, payment allocation, document encryption, lockout and restore testing."""
import base64
import sqlite3
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.config import today
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AuditLog, Plan, User
from app.security import hash_password
from app.services import backup, ledger

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"secret-cnic-image" * 20).decode()


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def test_books_profit_allocation_security_and_restore(tmp_path, monkeypatch):
    Base.metadata.create_all(engine)
    monkeypatch.setattr(backup, "FOLDER", tmp_path / "backups")
    with SessionLocal() as db:
        plan = Plan(name="Books", price=0, max_branches=3, max_users=10)
        db.add(plan)
        db.add(User(name="Root", email="books-root@x.pk", role="super_admin", password_hash=hash_password("Password1")))
        db.commit()
        plan_id = plan.id

    with TestClient(app) as api:
        def login(email, password="Password1"):
            return api.post("/api/auth/login", json={"email": email, "password": password})

        def auth(email):
            return {"Authorization": "Bearer " + ok(login(email))["token"]}

        root = auth("books-root@x.pk")
        ok(api.post("/api/platform/tenants", headers=root, json={
            "name": "Books Co", "plan_id": plan_id, "admin_name": "Owner", "admin_email": "books@x.pk",
            "admin_password": "Password1"}))
        admin = auth("books@x.pk")
        branch = ok(api.get("/api/branches", headers=admin))[0]["id"]

        def balances():
            tb = ok(api.get("/api/accounting/trial-balance", headers=admin))
            assert tb["balanced"] and tb["debit"] == tb["credit"]
            return {r["account"]: r["debit"] - r["credit"] for r in tb["rows"]}

        supplier = ok(api.post("/api/suppliers", headers=admin, json={"name": "Maker"}))["id"]
        product = ok(api.post("/api/products", headers=admin,
                              json={"name": "Fridge", "sku": "FR", "sale_price": 60000}))["id"]
        ok(api.post("/api/stock/in", headers=admin, json={"product_id": product, "branch_id": branch, "qty": 3,
                                                          "unit_cost": 45000, "supplier_id": supplier}))
        assert balances() == {"1200": 135000, "2000": -135000}

        customer = ok(api.post("/api/customers", headers=admin, json={
            "branch_id": branch, "name": "Ali", "cnic": "42101-7000000-1", "phone": "03007000001"}))["id"]
        options = ok(api.post("/api/schedule/options", headers=admin, json={"cash_price": 60000, "down_payment": 12000}))
        six = next(o for o in options["options"] if o["count"] == 6)
        assert six["markup_percent"] == 20 and six["total"] == 69600 and six["installment"] == 9600
        fewest = next(o for o in options["options"] if o["installment"] <= 6000)
        assert fewest["count"] == 10
        assert api.post("/api/schedule/options", headers=admin, json={"cash_price": 1000, "down_payment": 1000}).status_code == 400
        sale = {"customer_id": customer, "product_id": product, "cash_price": 60000, "markup_percent": 20,
                "down_payment": 12000, "count": 6, "first_due": str(today() + timedelta(days=30))}
        contract = ok(api.post("/api/contracts", headers=admin, json=sale))
        url = f"/api/contracts/{contract['id']}"
        b = balances()
        assert (b["1100"], b["1000"], b["4000"], b["5000"], b["1200"]) == (57600, 12000, -69600, 45000, 90000)

        # partial + advance payment: preview matches what is saved
        preview = ok(api.post(url + "/payments/preview", headers=admin, json={"amount": 15000}))
        assert preview["advance"] == 15000 and preview["balance_after"] == 42600
        assert [x["principal"] for x in preview["lines"]] == [9600, 5400]
        payment = ok(api.post(url + "/payments", headers=admin, json={"amount": 15000, "method": "bank"}))
        saved = ok(api.get(f"/api/payments/{payment['id']}/allocation", headers=admin))
        assert saved["lines"] == preview["lines"]
        b = balances()
        assert (b["1010"], b["1100"]) == (15000, 42600)

        report = ok(api.get("/api/accounting/profitability", headers=admin))
        row = report["rows"][0]
        assert (row["cost"], row["markup"], row["collected"], row["outstanding"]) == (45000, 9600, 27000, 42600)
        assert (row["profit"], row["realised"], row["unrealised"], row["realised_markup"]) == (24600, 9543, 15057, 3724)

        # reversal is a new entry, the old one stays
        before = len(ok(api.get("/api/accounting/journal", headers=admin))["rows"])
        ok(api.post(f"/api/payments/{payment['id']}/void", headers=admin, json={"reason": "wrong entry"}))
        b = balances()
        assert "1010" not in b and b["1100"] == 57600
        assert len(ok(api.get("/api/accounting/journal", headers=admin))["rows"]) == before + 2
        cash = ok(api.get("/api/accounting/journal?account=1000", headers=admin))
        assert cash["closing"] == 12000 and cash["rows"][-1]["balance"] == 12000

        # expense and return
        ok(api.post("/api/expenses", headers=admin, json={"branch_id": branch, "category": "Rent", "amount": 2000,
                                                          "spent_on": str(today())}))
        ret = ok(api.post("/api/returns", headers=admin, json={
            "contract_id": contract["id"], "reason": "Fault", "condition": "resellable", "refund_amount": 4000}))
        ok(api.post(f"/api/returns/{ret['id']}/decide", headers=admin, json={"approve": True}))
        b = balances()
        assert "1100" not in b and "4000" not in b and "5000" not in b
        assert (b["4200"], b["1000"], b["1200"], b["5200"]) == (-8000, 6000, 135000, 2000)
        with SessionLocal() as db:
            tenant = db.scalar(select(User.tenant_id).where(User.email == "books@x.pk"))
            assert ledger.sync(db, tenant) == 0  # nothing is posted twice

        # cancelled sale: the money received is held, not income
        other = ok(api.post("/api/contracts", headers=admin, json=sale))
        balances()
        ok(api.post(f"/api/contracts/{other['id']}/cancel", headers=admin, json={"reason": "mistake"}))
        b = balances()
        assert b["2200"] == -12000 and "1100" not in b and "4000" not in b

        # documents are encrypted in the database and every viewing is logged
        ok(api.post(f"/api/customers/{customer}/files", headers=admin,
                    json={"kind": "cnic_front", "filename": "c.png", "data": PNG}))
        file_id = ok(api.get(f"/api/customers/{customer}/files", headers=admin))[0]["id"]
        with engine.connect() as con:
            stored = con.execute(text("SELECT data FROM attachments WHERE id = :i"), {"i": file_id}).scalar()
        assert stored.startswith(b"QPENC1:") and b"secret-cnic-image" not in stored
        assert api.get(f"/api/files/{file_id}", headers=admin).content == base64.b64decode(PNG)
        with SessionLocal() as db:
            assert db.scalar(select(AuditLog.id).where(AuditLog.action == "file.view"))

        # restore test passes on a good backup and fails on a damaged one
        made = ok(api.post("/api/backups", headers=root))
        assert made["test"]["ok"], [c for c in made["test"]["checks"] if not c["ok"]]
        assert ok(api.get("/api/backups", headers=root))["items"][0]["test"]["ok"]
        damaged = sqlite3.connect(backup.FOLDER / made["name"])
        damaged.execute("UPDATE journal_lines SET debit = debit + 1 WHERE debit > 0")
        damaged.commit()
        damaged.close()
        assert not ok(api.post(f"/api/backups/{made['name']}/verify", headers=root))["ok"]
        (backup.FOLDER / made["name"]).write_bytes(b"not a database" * 100)
        assert not ok(api.post(f"/api/backups/{made['name']}/verify", headers=root))["ok"]

        # five wrong passwords lock the account, also after a restart
        for _ in range(5):
            assert login("books@x.pk", "nope").status_code == 401
    from app import security
    security._failures.clear()  # what a restart would do
    with TestClient(app) as api:
        assert api.post("/api/auth/login", json={"email": "books@x.pk", "password": "Password1"}).status_code == 429
