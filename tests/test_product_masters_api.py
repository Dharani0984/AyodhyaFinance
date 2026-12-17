from datetime import date, datetime

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, Table, create_engine, text

from backend.ayodhya.policy_master import create_policy_router
from backend.ayodhya.product_masters import create_product_master_router


def master_client(tmp_path, monkeypatch):
    identity_url = f"sqlite:///{tmp_path / 'identity.db'}"
    los_url = f"sqlite:///{tmp_path / 'los.db'}"
    monkeypatch.setenv("IDENTITY_DATABASE_URL", identity_url)
    monkeypatch.setenv("CUSTOMER_DATABASE_URL", f"sqlite:///{tmp_path / 'customer.db'}")
    monkeypatch.setenv("LOS_DATABASE_URL", los_url)
    command.upgrade(Config("backend/services/identity/alembic.ini"), "head")
    command.upgrade(Config("backend/services/los/alembic.ini"), "head")
    engines = {"identity": create_engine(identity_url), "los": create_engine(los_url)}

    def table(service, name):
        return Table(name, MetaData(), autoload_with=engines[service])

    def database(service):
        return engines[service]

    def actor(x_test_user: int = Header(default=2)):
        return x_test_user

    def identify(user_id, branch_id=None):
        role = {1: "SUPER_ADMIN", 2: "POLICY_MAKER", 3: "POLICY_APPROVER", 4: "ADMIN"}.get(user_id)
        return [{"code": role}] if role else []

    app = FastAPI()
    app.include_router(create_product_master_router(database, table, actor, identify))
    app.include_router(create_policy_router(database, table, actor, identify))
    return TestClient(app), engines, table


def test_product_charge_document_lifecycle_and_checker(tmp_path, monkeypatch):
    client, engines, table = master_client(tmp_path, monkeypatch)
    body = {
        "product_code": "TEST_LOAN", "sub_product_code": "STANDARD", "product_name": "Test Loan",
        "category": "UNSECURED", "rate_min_pa": 12, "rate_max_pa": 24,
        "interest_min_per_100_month": 1, "interest_max_per_100_month": 2,
        "amount_min": 10000, "amount_max": 200000, "tenure_min": 6, "tenure_max": 36,
        "tenure_unit": "MONTHS", "tenure_min_unit": "MONTHS", "tenure_max_unit": "MONTHS",
        "tenure_type": "FIXED_RANGE", "repayment_type": "EMI", "effective_from": date.today().isoformat(),
        "change_reason": "Initial test loan draft", "configuration": {"fields": []},
    }
    created = client.post("/api/masters/products", json=body, headers={"X-Test-User": "4"})
    assert created.status_code == 201, created.text
    product_id = created.json()["id"]
    assert created.json()["published_at"] is None
    assert created.json()["approval_status"] == "DRAFT_PENDING_APPROVAL"
    self_approval = client.post(f"/api/masters/products/{product_id}/approve", json={"remarks": "approve"},
        headers={"X-Test-User": "4"})
    assert self_approval.status_code == 409, self_approval.text

    charges = client.get("/api/masters/charges", headers={"X-Test-User": "2"}).json()["items"]
    docs = client.get("/api/masters/documents", headers={"X-Test-User": "2"}).json()["items"]
    assert len(charges) == 16 and len(docs) == 25
    assert client.post(f"/api/masters/charges/{charges[0]['id']}/approve",json={"remarks":"Seed charge reviewed"},headers={"X-Test-User":"3"}).status_code==200
    assert client.post(f"/api/masters/documents/{docs[0]['id']}/approve",json={"remarks":"Seed checklist reviewed"},headers={"X-Test-User":"3"}).status_code==200
    mapping = client.put(f"/api/masters/products/{product_id}/charges", json={"items":[{"charge_version_id":charges[0]["id"]}]}, headers={"X-Test-User":"2"})
    assert mapping.status_code == 200, mapping.text
    mapping = client.put(f"/api/masters/products/{product_id}/documents", json={"items":[{"document_version_id":docs[0]["id"],"needs_review":True}]}, headers={"X-Test-User":"2"})
    assert mapping.status_code == 200, mapping.text
    result = client.post(f"/api/masters/products/{product_id}/approve", json={"remarks":"Reviewed"}, headers={"X-Test-User":"3"})
    assert result.status_code == 200 and result.json()["published_at"]
    assert client.get("/api/masters/products/TEST_LOAN/STANDARD/history", headers={"X-Test-User":"3"}).json()["items"][0]["approval_status"] == "APPROVED"
    assert client.get(f"/api/masters/products/{product_id}/mappings", headers={"X-Test-User":"3"}).json()["documents"][0]["needs_review"] is True

    fee = client.post("/api/masters/charges", json={"charge_code":"TEST_FEE","name":"Test fee","calc_type":"FLAT","value":300,
        "gst_applicable":True,"gst_inclusive":False,"payable_stage":"DISBURSAL_DEDUCTION","refundable":False,"max_cap":300,
        "rules":{},"effective_from":date.today().isoformat(),"change_reason":"Initial test fee value"}, headers={"X-Test-User":"4"})
    assert fee.status_code == 201, fee.text
    fee_id=fee.json()["id"]
    assert client.post(f"/api/masters/charges/{fee_id}/approve",json={"remarks":"same maker"},headers={"X-Test-User":"4"}).status_code==409
    assert client.post(f"/api/masters/charges/{fee_id}/approve",json={"remarks":"checked"},headers={"X-Test-User":"3"}).status_code==200
    assert len(client.get("/api/masters/charges/TEST_FEE/history",headers={"X-Test-User":"3"}).json()["items"])==1

    doc = client.post("/api/masters/documents", json={"document_type":"TEST_PROOF","name":"Test proof","mandatory":True,
        "applicant_type":"BORROWER","allowed_formats":["pdf",".jpg"],"max_size_mb":5,"needs_review":False,
        "effective_from":date.today().isoformat(),"change_reason":"Initial test document"},headers={"X-Test-User":"2"})
    assert doc.status_code==201,doc.text
    assert client.post(f"/api/masters/documents/{doc.json()['id']}/approve",json={"remarks":"checked"},headers={"X-Test-User":"3"}).status_code==200
    for engine in engines.values(): engine.dispose()


def test_effective_policy_uses_product_override_then_global(tmp_path, monkeypatch):
    client, engines, table = master_client(tmp_path, monkeypatch)
    policies = table("los", "policy_master")
    with engines["los"].begin() as connection:
        for scope, value in (("GLOBAL_DEFAULT", 40), ("HOUSING", 55)):
            connection.execute(policies.update().where(policies.c.product_code == scope,
                policies.c.policy_key == "foir_max_pct").values(status="APPROVED", policy_value=value))
    result=client.get("/api/policies/effective/HOUSING",headers={"X-Test-User":"3"})
    assert result.status_code==200 and result.json()["policies"]["foir_max_pct"]==55
    result=client.get("/api/policies/effective/BNPL",headers={"X-Test-User":"3"})
    assert result.status_code==200 and result.json()["policies"]["foir_max_pct"]==40
    for engine in engines.values(): engine.dispose()


def test_document_approval_does_not_replace_product_mapping_until_checker_publishes(tmp_path, monkeypatch):
    from app.modules.product_policy import public
    from app.shared.rule_registry import application_document_requirements, evaluate_application_rules
    client, engines, table = master_client(tmp_path, monkeypatch)
    monkeypatch.setattr(public, "database", lambda service: engines[service])
    monkeypatch.setattr(public, "table", table)
    maker, checker = {"X-Test-User": "2"}, {"X-Test-User": "3"}
    products = client.get("/api/masters/products", headers=maker).json()["items"]
    product = next(row for row in products if row["product_code"] == "PERSONAL_EMPLOYEE" and row["sub_product_code"] == "STANDARD")
    product_id = product["id"]
    mappings = client.get(f"/api/masters/products/{product_id}/mappings", headers=maker).json()
    selected = mappings["documents"]
    assert {item["document_type"] for item in selected} >= {"AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "SALARY_SLIPS", "BANK_STATEMENT", "EMPLOYMENT_ID"}
    # Simulate the legacy partial catalogue: approved product, only Aadhaar mapped.
    with engines["los"].begin() as conn:
        p = table("los", "product_versions")
        d = table("los", "document_checklist_versions")
        m = table("los", "product_document_mappings")
        c = table("los", "charge_versions")
        conn.execute(p.update().where(p.c.id == product_id).values(approval_status="APPROVED", published_at=datetime.now()))
        conn.execute(d.update().where(d.c.id.in_([item["document_version_id"] for item in selected])).values(status="APPROVED"))
        conn.execute(c.update().where(c.c.id.in_([item["charge_version_id"] for item in mappings["charges"]])).values(status="APPROVED"))
        aadhaar = next(item for item in selected if item["document_type"] == "AADHAAR")
        conn.execute(m.delete().where(m.c.product_version_id == product_id, m.c.document_version_id != aadhaar["document_version_id"]))
    def available():
        return public.get_document_checklist("PERSONAL_EMPLOYEE", "STANDARD")
    assert [row["document_code"] for row in available()] == ["AADHAAR"]
    docs = client.get("/api/masters/documents", headers=maker).json()["items"]
    pan = next(item for item in docs if item["document_type"] == "PAN")
    assert not any(link["product_version_id"] == product_id for link in pan["mapped_products"])
    assert client.put(f"/api/masters/products/{product_id}/documents", json={"items": selected}, headers=maker).status_code == 409
    body = {**product, "change_reason": "Correct mandatory product document mapping"}
    revised = client.put(f"/api/masters/products/{product_id}", json=body, headers=maker)
    assert revised.status_code == 200, revised.text
    draft_id = revised.json()["id"]
    assert client.post(f"/api/masters/products/{draft_id}/approve", json={"remarks": "Missing docs"}, headers=checker).status_code == 409
    payload = {"items": [{"document_version_id": item["document_version_id"], "needs_review": item["needs_review"]} for item in selected]}
    assert client.put(f"/api/masters/products/{draft_id}/documents", json=payload, headers=checker).status_code == 403
    assert client.put(f"/api/masters/products/{draft_id}/documents", json={"items": payload["items"] + payload["items"][:1]}, headers=maker).status_code == 422
    assert client.put(f"/api/masters/products/{draft_id}/documents", json=payload, headers=maker).status_code == 200
    assert [row["document_code"] for row in available()] == ["AADHAAR"]
    assert client.post(f"/api/masters/products/{draft_id}/approve", json={"remarks": "Self approval"}, headers=maker).status_code == 403
    approved = client.post(f"/api/masters/products/{draft_id}/approve", json={"remarks": "Verified all mandatory mappings"}, headers=checker)
    assert approved.status_code == 200, approved.text
    catalog = available()
    assert {row["document_code"] for row in catalog} == {item["document_type"] for item in selected}
    config = product["configuration"]
    requirements = application_document_requirements(catalog, evaluate_application_rules(config), [])
    assert all(item["upload_code"] for item in requirements if item["mandatory"])
    pan = next(item for item in client.get("/api/masters/documents", headers=maker).json()["items"] if item["document_type"] == "PAN")
    assert any(link["product_version_id"] == draft_id and link["effective"] for link in pan["mapped_products"])
    # Independent revisions must not create another loan terms version.
    url = "/api/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD"
    original_products = client.get("/api/masters/products", headers=maker).json()["items"]
    state = client.get(url, headers=maker).json()
    assert state["product_version_id"] == draft_id
    assert state["active_revision"] is None
    original_items = state["active_items"]
    admin = {"X-Test-User": "4"}
    new_doc = client.put(f"/api/masters/documents/{pan['id']}", json={**pan, "max_size_mb": 6,
        "change_reason": "Update PAN limit independently"}, headers=maker)
    assert new_doc.status_code == 200, new_doc.text
    replacement = new_doc.json()
    items = [{**item, "document_version_id": replacement["id"] if item["document_version_id"] == pan["id"]
              else item["document_version_id"]} for item in original_items]
    payload = {"product_version_id": draft_id, "expected_active_id": None, "expected_pending_id": None,
               "change_reason": "Independent checklist update", "items": items}
    assert client.post(url, json=payload, headers=checker).status_code == 403
    assert client.post(url, json={**payload, "items": items[:1]}, headers=maker).status_code == 422
    assert client.post(url, json={**payload, "items": items + items[:1]}, headers=maker).status_code == 422
    assert client.post(url, json={**payload, "items": [{**i, "mandatory": False} for i in items]}, headers=maker).status_code == 422
    pending = client.post(url, json=payload, headers=admin)
    assert pending.status_code == 201, pending.text
    revision_id = pending.json()["id"]
    assert client.post(url, json=payload, headers=admin).status_code == 409
    assert client.post(f"{url}/{revision_id}/approve", json={"remarks": "Self approval"}, headers=admin).status_code == 409
    assert client.post(f"{url}/{revision_id}/approve", json={"remarks": "Master not approved"}, headers=checker).status_code == 409
    assert next(d for d in available() if d["document_code"] == "PAN")["max_size_mb"] == pan["max_size_mb"]
    assert client.post(f"/api/masters/documents/{replacement['id']}/approve", json={"remarks": "Checked new limit"}, headers=checker).status_code == 200
    approved = client.post(f"{url}/{revision_id}/approve", json={"remarks": "Checked mapping"}, headers=checker)
    assert approved.status_code == 200, approved.text
    assert next(d for d in available() if d["document_code"] == "PAN")["max_size_mb"] == 6
    assert client.get("/api/masters/products", headers=maker).json()["items"] == original_products
    state = client.get(url, headers=maker).json()
    assert state["active_revision"]["id"] == revision_id
    assert state["pending_revision"] is None
    pending = client.post(url, json={**payload, "expected_active_id": revision_id, "items": original_items}, headers=maker)
    assert pending.status_code == 201, pending.text
    rejected = client.post(f"{url}/{pending.json()['id']}/reject", json={"remarks": "Keep approved limit"}, headers=checker)
    assert rejected.status_code == 200
    assert next(d for d in available() if d["document_code"] == "PAN")["max_size_mb"] == 6
    assert client.get(url, headers=maker).json()["history"][0]["status"] == "REJECTED"
    for engine in engines.values(): engine.dispose()
