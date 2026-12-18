"""QA sweep: permissions, company and branch isolation, bad input and money rules."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.config import today
from app.database import SessionLocal
from app.main import app
from app.models import User
from app.routers import (auth, company, files, finance, inventory, operations, platform, portal, profit, recovery,
                         sales, service)
from app.security import _failures, hash_password
from create_admin import ensure_plans

ROUTERS = (auth, platform, company, sales, operations, inventory, service, finance, recovery, files, portal, profit)
ROUTES = [(method, r.path, r) for m in ROUTERS for r in m.router.routes if isinstance(r, APIRoute)
          for method in r.methods]
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 40).decode()


def guard(route) -> str:
    names = set()

    def walk(dependant):
        for d in dependant.dependencies:
            names.add(getattr(d.call, "__name__", ""))
            walk(d)

    walk(route.dependant)
    return next((n for n in ("super_user", "officer_user", "admin_user", "tenant_user", "portal_customer",
                             "current_user") if n in names), "public")


def ok(response):
    assert response.status_code == 200, f"{response.request.method} {response.request.url} {response.text[:300]}"
    return response.json()


@pytest.fixture(scope="module")
def world():
    """Two companies; the first one has two branches and one record of every kind."""
    _failures.clear()
    with TestClient(app, raise_server_exceptions=False) as api:
        with SessionLocal() as db:
            ensure_plans(db)
            db.add(User(name="QA", email="qa-super@x.pk", role="super_admin", password_hash=hash_password("Password1")))
            db.commit()

        def login(email):
            return {"Authorization": "Bearer " + ok(api.post("/api/auth/login", json={
                "email": email, "password": "Password1"}))["token"]}

        sup = login("qa-super@x.pk")
        plan = next(p["id"] for p in ok(api.get("/api/platform/plans", headers=sup)) if p["name"] == "Business")
        w = {"api": api, "super": sup, "plan": plan, "login": login}
        for key in ("a", "b"):
            company_ = ok(api.post("/api/platform/tenants", headers=sup, json={
                "name": f"QA {key}", "plan_id": plan, "months": 2, "admin_name": "Admin",
                "admin_email": f"qa-{key}@x.pk", "admin_password": "Password1"}))
            w[key] = login(f"qa-{key}@x.pk")
            w[key + "_tenant"] = company_["id"]
        admin = w["a"]
        b1 = ok(api.get("/api/branches", headers=admin))[0]["id"]
        b2 = ok(api.post("/api/branches", headers=admin, json={"name": "Two", "code": "T2"}))["id"]
        users = {}
        for key, role, branch in [("acc1", "accountant", b1), ("acc2", "accountant", b2), ("officer", "recovery", b1)]:
            users[key] = ok(api.post("/api/users", headers=admin, json={
                "name": key, "email": f"qa-{key}@x.pk", "password": "Password1", "role": role, "branch_id": branch}))["id"]
            w[key] = login(f"qa-{key}@x.pk")

        ids = {"branch_id": b1, "branch2": b2, "user_id": users["acc1"], "tenant_id": w["a_tenant"], "plan_id": plan}
        ids["customer_id"] = ok(api.post("/api/customers", headers=admin, json={
            "branch_id": b1, "name": "Buyer", "cnic": "42101-9000000-1", "phone": "0300-9000000"}))["id"]
        ids["product_id"] = ok(api.post("/api/products", headers=admin, json={
            "name": "Phone", "sku": "QA1", "sale_price": 60000, "cost_price": 45000}))["id"]
        ids["supplier_id"] = ok(api.post("/api/suppliers", headers=admin, json={"name": "Supplier"}))["id"]
        ok(api.post("/api/stock/in", headers=admin, json={
            "product_id": ids["product_id"], "branch_id": b1, "qty": 10, "unit_cost": 45000,
            "supplier_id": ids["supplier_id"], "serials": "\n".join(f"QAIMEI{i:04d}" for i in range(10))}))
        units = ok(api.get("/api/units", headers=admin))
        sale = {"customer_id": ids["customer_id"], "product_id": ids["product_id"], "unit_id": units[0]["id"],
                "cash_price": 60000, "markup_percent": 20, "down_payment": 10000, "count": 5,
                "first_due": str(today() + timedelta(days=30))}
        contract = ok(api.post("/api/contracts", headers=admin, json=sale))
        ids["contract_id"] = contract["id"]
        ids["installment_id"] = ok(api.get(f"/api/contracts/{contract['id']}", headers=admin))["installments"][0]["id"]
        ids["payment_id"] = ok(api.post(f"/api/contracts/{contract['id']}/payments", headers=admin,
                                        json={"amount": 1000}))["id"]
        ids["complaint_id"] = ok(api.post("/api/complaints", headers=admin, json={
            "customer_id": ids["customer_id"], "contract_id": contract["id"], "category": "product",
            "subject": "Battery"}))["id"]
        ids["return_id"] = ok(api.post("/api/returns", headers=admin, json={
            "contract_id": contract["id"], "reason": "Fault", "condition": "resellable"}))["id"]
        ok(api.post(f"/api/customers/{ids['customer_id']}/files", headers=admin,
                    json={"kind": "photo", "filename": "p.png", "data": PNG}))
        ids["file_id"] = ok(api.get(f"/api/customers/{ids['customer_id']}/files", headers=admin))[0]["id"]
        ok(api.put(f"/api/customers/{ids['customer_id']}/officer", headers=admin, json={"officer_id": users["officer"]}))
        pin = ok(api.post(f"/api/customers/{ids['customer_id']}/portal-pin", headers=admin))["pin"]
        issued = ok(api.post("/api/portal/login", json={"cnic": "42101-9000000-1", "pin": pin}))["token"]
        w["portal"] = {"Authorization": "Bearer " + ok(api.post(
            "/api/portal/pin", headers={"Authorization": "Bearer " + issued},
            json={"current": pin, "new": "482915"}))["token"]}
        ok(api.post("/api/portal/claims", headers=w["portal"], json={
            "contract_id": contract["id"], "amount": 500, "method": "bank", "reference": "QAREF1"}))
        ids["claim_id"] = ok(api.get("/api/claims", headers=admin))[0]["id"]
        # a second branch closes its cash so that there is a closing to attack
        ids["closing_id"] = ok(api.post("/api/closings", headers=admin, json={
            "branch_id": b2, "counted": 0, "opening": 0, "handed_over": 0}))["id"]
        ids["name"] = "qistpro-20000101-000000.db"
        ids["reminder_id"] = 1
        w.update(ids=ids, users=users, sale=sale)
        yield w


def url(path: str, ids: dict) -> str:
    for key, value in ids.items():
        path = path.replace("{" + key + "}", str(value))
    return path


def test_every_route_needs_the_right_login(world):
    api, problems = world["api"], []
    allowed = {"super_user": {"super"}, "admin_user": {"a"}, "tenant_user": {"a", "acc1"}, "officer_user": {"officer"},
               "portal_customer": {"portal"}, "current_user": {"super", "a", "acc1", "officer"}}
    for method, path, route in ROUTES:
        need = guard(route)
        if need == "public":
            continue
        target = url(path, world["ids"])
        r = api.request(method, target)
        if r.status_code != 401:
            problems.append(f"no login: {method} {path} -> {r.status_code}")
        for who in ("super", "a", "acc1", "officer", "portal"):
            if who in allowed[need]:
                continue
            r = api.request(method, target, headers=world[who], json={})
            if r.status_code not in (401, 403):
                problems.append(f"{who}: {method} {path} -> {r.status_code}")
    assert not problems, "\n".join(problems)


def attacks(world):
    """Well-formed requests that point at the records of company A, branch 1."""
    i = world["ids"]
    later = str(today() + timedelta(days=45))
    cid, cu = i["contract_id"], i["customer_id"]
    return [
        ("put", f"/api/branches/{i['branch_id']}", {"name": "Hacked", "code": "HK"}),
        ("put", f"/api/users/{i['user_id']}", {"name": "Hacked", "email": "h@x.pk", "role": "admin"}),
        ("put", f"/api/customers/{cu}", {"branch_id": i["branch_id"], "name": "Hacked", "cnic": "1-1-1", "phone": "03000000000"}),
        ("get", f"/api/contracts/{cid}", None),
        ("get", f"/api/contracts/{cid}/settlement", None),
        ("post", f"/api/contracts/{cid}/settlement", {"amount": 1}),
        ("post", f"/api/contracts/{cid}/decide", {"approve": True}),
        ("post", f"/api/contracts/{cid}/reschedule", {"count": 3, "first_due": later}),
        ("post", f"/api/contracts/{cid}/charges", {"markup_percent": 1, "reason": "hack"}),
        ("post", f"/api/contracts/{cid}/due-dates", {"installment_id": i["installment_id"], "due_date": later, "reason": "hack"}),
        ("post", f"/api/contracts/{cid}/cancel", {"reason": "hack"}),
        ("post", f"/api/contracts/{cid}/payments", {"amount": 1}),
        ("post", f"/api/installments/{i['installment_id']}/waive", {"reason": "hack"}),
        ("post", f"/api/payments/{i['payment_id']}/void", {"reason": "hack"}),
        ("get", f"/api/complaints/{i['complaint_id']}", None),
        ("put", f"/api/complaints/{i['complaint_id']}", {"status": "closed", "priority": "low", "note": "hack"}),
        ("post", f"/api/returns/{i['return_id']}/decide", {"approve": True}),
        ("post", "/api/returns", {"contract_id": cid, "reason": "hack", "condition": "damaged"}),
        ("post", "/api/complaints", {"customer_id": cu, "category": "other", "subject": "hack"}),
        ("post", "/api/contracts", world["sale"]),
        ("get", f"/api/customers/{cu}/profile", None),
        ("get", f"/api/customers/{cu}/risk", None),
        ("get", f"/api/customers/{cu}/visits", None),
        ("post", f"/api/customers/{cu}/visits", {"kind": "call", "outcome": "other"}),
        ("put", f"/api/customers/{cu}/blacklist", {"blacklisted": True, "reason": "hack"}),
        ("put", f"/api/customers/{cu}/officer", {"officer_id": None}),
        ("get", f"/api/customers/{cu}/files", None),
        ("post", f"/api/customers/{cu}/files", {"kind": "other", "filename": "x.png", "data": PNG}),
        ("get", f"/api/files/{i['file_id']}", None),
        ("delete", f"/api/files/{i['file_id']}", None),
        ("post", f"/api/customers/{cu}/portal-pin", None),
        ("post", f"/api/claims/{i['claim_id']}/decide", {"approve": True}),
        ("get", f"/api/closing/preview?branch_id={i['branch_id']}", None),
        ("post", "/api/closings", {"branch_id": i["branch_id"], "counted": 0, "opening": 0, "handed_over": 0}),
        ("delete", f"/api/closings/{i['closing_id']}", None),
        ("post", "/api/expenses", {"branch_id": i["branch_id"], "category": "Hack", "amount": 1, "spent_on": str(today())}),
        ("post", "/api/stock/in", {"product_id": i["product_id"], "branch_id": i["branch_id"], "qty": 1, "unit_cost": 1}),
        ("post", "/api/units", {"product_id": i["product_id"], "branch_id": i["branch_id"], "serials": "HACK0001"}),
        ("post", f"/api/suppliers/{i['supplier_id']}/entries", {"branch_id": i["branch_id"], "kind": "payment", "amount": 1}),
    ]


def test_other_company_cannot_touch_anything(world):
    api, problems = world["api"], []
    extra = [("put", f"/api/products/{world['ids']['product_id']}", {"name": "Hack", "sku": "H", "sale_price": 1}),
             ("get", f"/api/suppliers/{world['ids']['supplier_id']}/ledger", None)]
    for method, path, body in attacks(world) + extra:
        r = api.request(method, path, headers=world["b"], json=body)
        if r.status_code not in (400, 403, 404):
            problems.append(f"{method} {path} -> {r.status_code} {r.text[:120]}")
    assert not problems, "\n".join(problems)
    for path in ("customers", "contracts", "products", "payments", "returns", "complaints", "claims", "units",
                 "suppliers", "expenses", "closings", "reminders", "defaulters", "stock/movements", "installments"):
        assert ok(api.get("/api/" + path, headers=world["b"])) == [], path


def test_other_branch_staff_cannot_touch_anything(world):
    api, problems = world["api"], []
    for method, path, body in attacks(world):
        r = api.request(method, path, headers=world["acc2"], json=body)
        if r.status_code not in (400, 403, 404):
            problems.append(f"{method} {path} -> {r.status_code} {r.text[:120]}")
    assert not problems, "\n".join(problems)
    b1 = world["ids"]["branch_id"]
    for path in ("customers", "contracts", "payments", "returns", "complaints", "claims", "units"):
        assert ok(api.get(f"/api/{path}?branch_id={b1}", headers=world["acc2"])) == [], path


def test_bad_input_never_crashes(world):
    api, problems = world["api"], []
    huge = 10 ** 30
    junk = [{}, [], "x", {"amount": huge, "qty": huge, "branch_id": huge, "product_id": huge, "customer_id": huge,
                          "count": huge, "cash_price": huge, "counted": huge, "name": "a" * 5000},
            {"amount": -5, "qty": -1, "count": 0, "first_due": "31-31-2026", "approve": "maybe"}]
    who = {"super_user": "super", "officer_user": "officer", "portal_customer": "portal"}
    for method, path, route in ROUTES:
        headers = world[who.get(guard(route), "a")]
        if path in ("/api/auth/password", "/api/auth/login", "/api/portal/login"):
            continue
        target = url(path, world["ids"])
        if method in ("POST", "PUT"):
            for body in junk:
                r = api.request(method, target, headers=headers, json=body)
                if r.status_code >= 500:
                    problems.append(f"{method} {path} {str(body)[:60]} -> {r.status_code}")
        if "{" in path:
            r = api.request(method, url(path, {k: huge for k in world["ids"]}), headers=headers, json={})
            if r.status_code >= 500:
                problems.append(f"{method} {path} huge id -> {r.status_code}")
        if method == "GET" and "{" not in path:
            query = f"branch_id={huge}&product_id={huge}&start=abc&date_from=9999-99-99&q=%27%22%25"
            for q in (query, f"branch_id={huge}", f"product_id={huge}", "q=%27%22%25&status=zzz",
                      "start=2030-01-01&end=2000-01-01"):
                r = api.get(f"{target}?{q}", headers=headers)
                if r.status_code >= 500:
                    problems.append(f"GET {path}?{q[:40]} -> {r.status_code}")
    assert not problems, "\n".join(sorted(set(problems)))


def test_money_rules(world):
    api, admin, ids = world["api"], world["a"], world["ids"]
    url_ = f"/api/contracts/{ids['contract_id']}"
    before = ok(api.get(url_, headers=admin))
    total = before["total_price"]
    assert sum(i["amount"] for i in before["installments"]) == total - before["down_payment"]
    for amount in (0, -1, before["outstanding"] + 1):
        assert api.post(url_ + "/payments", headers=admin, json={"amount": amount}).status_code in (400, 422), amount
    later = str(today() + timedelta(days=30))
    d = ok(api.post(url_ + "/reschedule", headers=admin, json={"count": 8, "first_due": later}))
    assert sum(i["amount"] for i in d["installments"]) == total - d["down_payment"]
    assert d["outstanding"] == before["outstanding"]
    d = ok(api.post(url_ + "/payments", headers=admin, json={"amount": 2500}))
    ok(api.post(f"/api/payments/{d['id']}/void", headers=admin, json={"reason": "wrong entry"}))
    assert api.post(f"/api/payments/{d['id']}/void", headers=admin, json={"reason": "again"}).status_code == 400
    assert ok(api.get(url_, headers=admin))["outstanding"] == before["outstanding"]
    ok(api.post(f"/api/returns/{ids['return_id']}/decide", headers=admin, json={"approve": True}))
    assert api.post(f"/api/returns/{ids['return_id']}/decide", headers=admin, json={"approve": True}).status_code == 400
    assert api.post(url_ + "/payments", headers=admin, json={"amount": 1}).status_code == 400
    # the pending online claim of a returned contract cannot become money
    assert api.post(f"/api/claims/{ids['claim_id']}/decide", headers=admin, json={"approve": True}).status_code == 400
    product = next(p for p in ok(api.get("/api/products", headers=admin)) if p["id"] == ids["product_id"])
    assert product["stock"] == 10


def test_accounts_and_sessions(world):
    api, admin, sup = world["api"], world["a"], world["super"]
    for _ in range(8):
        assert api.post("/api/auth/login", json={"email": "nobody@x.pk", "password": "x"}).status_code == 401
    assert api.post("/api/auth/login", json={"email": "nobody@x.pk", "password": "x"}).status_code == 429
    old = world["acc2"]
    new = ok(api.post("/api/auth/password", headers=old, json={"current": "Password1", "new": "Password2"}))["token"]
    assert api.get("/api/auth/me", headers=old).status_code == 401
    assert api.get("/api/auth/me", headers={"Authorization": "Bearer " + new}).status_code == 200
    ok(api.put(f"/api/users/{world['users']['acc1']}", headers=admin, json={
        "name": "acc1", "email": "qa-acc1@x.pk", "role": "accountant", "branch_id": world["ids"]["branch_id"],
        "active": False}))
    assert api.get("/api/customers", headers=world["acc1"]).status_code == 401
    tenant = {"name": "QA a", "plan_id": world["plan"], "status": "suspended"}
    ok(api.put(f"/api/platform/tenants/{world['a_tenant']}", headers=sup, json=tenant))
    assert api.get("/api/customers", headers=admin).status_code == 402
    assert api.get("/api/field/today", headers=world["officer"]).status_code == 402
    assert api.get("/api/portal/me", headers=world["portal"]).status_code == 401
    ok(api.put(f"/api/platform/tenants/{world['a_tenant']}", headers=sup, json=tenant | {"status": "active"}))
    assert api.get("/api/customers", headers=admin).status_code == 200
    assert api.get("/%2e%2e/%2e%2e/backend/.secret").text.startswith("<!doctype html>")


def test_payments_arriving_together_are_all_counted(world):
    """SQLite has no row locks; without the single-writer rule, totals get overwritten."""
    api, admin = world["api"], world["a"]
    cid = ok(api.post("/api/contracts", headers=admin, json=world["sale"] | {"unit_id": None, "product_id": None,
                                                                              "item": "Fan"}))["id"]
    with ThreadPoolExecutor(10) as pool:
        replies = list(pool.map(lambda _: api.post(f"/api/contracts/{cid}/payments", headers=admin,
                                                   json={"amount": 1000, "method": "bank"}), range(10)))
    assert [r.status_code for r in replies] == [200] * 10
    after = ok(api.get(f"/api/contracts/{cid}", headers=admin))
    assert sum(i["paid"] for i in after["installments"]) == 10000


def test_app_works_when_called_without_startup(world):
    """seed_all.py and similar scripts do this."""
    del app.state.write_lock
    r = TestClient(app).post("/api/auth/password", headers=world["a"], json={"current": "wrong", "new": "Password9"})
    assert r.status_code in (400, 402), r.text
