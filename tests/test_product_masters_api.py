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
    from app.shared.rule_registry import (
        application_document_requirements,
        evaluate_application_rules,
    )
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


def test_direct_current_catalog_preserves_frozen_product_and_checks_roles(tmp_path, monkeypatch):
    client, engines, _ = master_client(tmp_path, monkeypatch)
    admin = {"X-Test-User": "4"}
    maker = {"X-Test-User": "2"}
    fee = {"charge_code": "DIRECT_FEE", "name": "Direct fee", "calc_type": "FLAT",
           "value": 500, "gst_applicable": True, "gst_inclusive": False,
           "payable_stage": "DISBURSAL_DEDUCTION", "refundable": False, "change_reason": "Set current fee"}
    doc = {"document_type": "DIRECT_PROOF", "name": "Direct proof", "mandatory": True,
           "applicant_type": "BORROWER", "allowed_formats": ["pdf"], "max_size_mb": 5,
           "change_reason": "Set current proof"}
    assert client.post("/api/masters/charges?direct=true", json=fee, headers=maker).status_code == 403
    first_fee = client.post("/api/masters/charges?direct=true", json=fee, headers=admin)
    assert first_fee.status_code == 201, first_fee.text
    assert first_fee.json()["status"] == "APPROVED"
    fee_id = first_fee.json()["id"]
    first_doc = client.post("/api/masters/documents?direct=true", json=doc, headers=admin)
    assert first_doc.status_code == 201, first_doc.text
    doc_id = first_doc.json()["id"]
    assert client.post("/api/masters/documents?direct=true", json=doc, headers=admin).status_code == 409
    body = {"product_code": "DIRECT_LOAN", "sub_product_code": "STANDARD", "product_name": "Direct loan",
            "category": "UNSECURED", "rate_min_pa": 12, "rate_max_pa": 24,
            "interest_min_per_100_month": 1, "interest_max_per_100_month": 2,
            "amount_min": 10000, "amount_max": 200000, "tenure_min": 6, "tenure_max": 36,
            "tenure_unit": "MONTHS", "tenure_min_unit": "MONTHS", "tenure_max_unit": "MONTHS",
            "tenure_type": "FIXED_RANGE", "repayment_type": "EMI",
            "change_reason": "Set current loan", "configuration": {"fields": [], "required_documents": ["DIRECT_PROOF"]}}
    draft = client.post("/api/masters/products", json=body, headers=admin)
    assert draft.status_code == 201, draft.text
    product_id = draft.json()["id"]
    path = f"/api/masters/products/{product_id}?direct=true"
    mapped = {**body, "charge_items": [{"charge_version_id": fee_id}],
              "document_items": [{"document_version_id": doc_id}]}
    assert client.put(path, json=mapped, headers=maker).status_code == 403
    assert client.put(path, json={**mapped, "document_items": []}, headers=admin).status_code == 409
    history = "/api/masters/products/DIRECT_LOAN/STANDARD/history"
    assert len(client.get(history, headers=admin).json()["items"]) == 1
    result = client.put(path, json=mapped, headers=admin)
    assert result.status_code == 200, result.text
    current_id = result.json()["id"]
    assert result.json()["approval_status"] == "APPROVED"
    assert client.put(path, json=mapped, headers=admin).status_code == 409
    fee2 = client.put(f"/api/masters/charges/{fee_id}?direct=true", json={**fee, "value": 600}, headers=admin)
    assert fee2.status_code == 200, fee2.text
    assert client.put(f"/api/masters/charges/{fee_id}?direct=true", json=fee, headers=admin).status_code == 409
    doc2 = client.put(f"/api/masters/documents/{doc_id}?direct=true", json={**doc, "max_size_mb": 8}, headers=admin)
    assert doc2.status_code == 200, doc2.text
    current2 = client.put(f"/api/masters/products/{current_id}?direct=true", json={
        **mapped, "amount_max": 300000, "charge_items": [{"charge_version_id": fee2.json()["id"]}],
        "document_items": [{"document_version_id": doc2.json()["id"]}]}, headers=admin)
    assert current2.status_code == 200, current2.text
    rows = client.get("/api/masters/products", headers=admin).json()["items"]
    assert [r["id"] for r in rows if r["product_code"] == "DIRECT_LOAN" and r["is_effective"]] == [current2.json()["id"]]
    saved = client.get(f"/api/masters/products/{current_id}/mappings", headers=admin).json()
    assert saved["charges"][0]["charge_version_id"] == fee_id
    assert saved["documents"][0]["document_version_id"] == doc_id
    assert client.get("/api/masters/charges/DIRECT_FEE/history", headers=admin).json()["items"][1]["value"] == 500
    assert client.get("/api/masters/documents/DIRECT_PROOF/history", headers=admin).json()["items"][1]["max_size_mb"] == 5
    for engine in engines.values():
        engine.dispose()


def test_direct_policy_validation_and_history(tmp_path, monkeypatch):
    client, engines, _ = master_client(tmp_path, monkeypatch)
    admin = {"X-Test-User": "4"}
    maker = {"X-Test-User": "2"}
    rows = client.get("/api/policies?product_code=GLOBAL_DEFAULT", headers=maker)
    assert rows.status_code == 200
    row = next(r for r in rows.json()["items"] if r["policy_key"] == "foir_max_pct")
    path = f"/api/policies/{row['id']}?direct=true"
    payload = {"policy_value": 45, "description": "Maximum FOIR", "change_reason": "Set current FOIR"}
    assert client.put(path, json=payload, headers=maker).status_code == 403
    assert client.put(path, json={**payload, "policy_value": 120}, headers=admin).status_code == 422
    saved = client.put(path, json=payload, headers=admin)
    assert saved.status_code == 201, saved.text
    assert saved.json()["status"] == "APPROVED"
    assert client.put(path, json=payload, headers=admin).status_code == 409
    assert client.get("/api/policies/effective/BNPL", headers=admin).json()["policies"]["foir_max_pct"] == 45
    history = client.get("/api/policies/GLOBAL_DEFAULT/foir_max_pct/history", headers=admin).json()["items"]
    assert history[0]["policy_value"] == 45 and history[1]["id"] == row["id"]
    for engine in engines.values():
        engine.dispose()


def test_direct_deviation_and_company_profile(tmp_path, monkeypatch):
    from app.modules.los.services.credit_rules import deviation_authority
    client, engines, _ = master_client(tmp_path, monkeypatch)
    admin = {"X-Test-User": "4"}
    maker = {"X-Test-User": "2"}
    url = "/api/policies?direct=true"
    rule = {"deviation_type": "FOIR", "max_amount": 50000, "max_count": 2, "role": "CREDIT_MANAGER"}
    higher = {**rule, "max_amount": 100000, "max_count": 4, "role": "REGIONAL_CREDIT"}
    body = {"product_code": "TEST_LOAN", "policy_key": "credit_deviation_approval_matrix",
            "description": "Deviation authority", "change_reason": "Business policy update", "policy_value": {"rules": [rule, higher]}}
    assert client.post(url, headers=maker, json=body).status_code == 403
    for invalid in [{**rule, "role": "SUPER_ADMIN"}, {**rule, "max_count": 1.5}, {**rule, "max_amount": "NaN"}]:
        assert client.post(url, headers=admin, json={**body, "policy_value": {"rules": [invalid]}}).status_code == 422
    saved = client.post(url, headers=admin, json=body)
    assert saved.status_code == 201, saved.text
    matrix = client.get("/api/policies/effective/TEST_LOAN", headers=admin).json()["policies"]["credit_deviation_approval_matrix"]
    assert deviation_authority(matrix, "FOIR", 60000, 3)["role"] == "REGIONAL_CREDIT"
    assert deviation_authority(matrix, "FOIR", 120000, 3) is None
    profile = {"legal_name": "Fixture Finance", "registered_office": "Fixture office", "city": "Fixture city",
               "state": "Fixture state", "postal_code": "000000"}
    company = {**body, "policy_key": "company_profile", "policy_value": profile}
    assert client.post(url, headers=admin, json=company).status_code == 422
    company["product_code"] = "GLOBAL_DEFAULT"
    assert client.post(url, headers=admin, json={**company, "policy_value": {**profile, "api_key": "not-allowed"}}).status_code == 422
    assert client.post(url, headers=admin, json=company).status_code == 201
    assert client.get("/api/policies/effective/TEST_LOAN", headers=admin).json()["policies"]["company_profile"] == profile
    for engine in engines.values():
        engine.dispose()


def test_admin_current_mapping_keeps_history_and_pending_checker(tmp_path, monkeypatch):
    from app.modules.product_policy import public
    client, engines, table = master_client(tmp_path, monkeypatch)
    monkeypatch.setattr(public, "database", lambda service: engines[service])
    monkeypatch.setattr(public, "table", table)
    admin, maker, checker = ({"X-Test-User": str(user)} for user in (4, 2, 3))
    product = next(row for row in client.get("/api/masters/products", headers=admin).json()["items"]
                   if row["product_code"] == "PERSONAL_EMPLOYEE" and row["sub_product_code"] == "STANDARD")
    with engines["los"].begin() as conn:
        p = table("los", "product_versions")
        d = table("los", "document_checklist_versions")
        conn.execute(p.update().where(p.c.id == product["id"]).values(approval_status="APPROVED", published_at=datetime.now()))
        conn.execute(d.update().values(status="APPROVED"))
    url = "/api/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD"
    state = client.get(url, headers=admin).json()
    before = state["active_items"]
    items = [{**row, "needs_review": not row["needs_review"]} for row in before]
    payload = {"product_version_id": product["id"], "expected_active_id": None, "expected_pending_id": None,
               "change_reason": "Review checklist requirements", "items": items}
    assert client.post(url+"?direct=true", headers=maker, json=payload).status_code == 403
    assert client.post(url+"?direct=true", headers=admin, json={**payload, "items": items[:1]}).status_code == 422
    approved = client.post(url+"?direct=true", headers=admin, json=payload)
    assert approved.status_code == 201, approved.text
    row = approved.json()
    assert row["status"] == "APPROVED" and row["previous_items"] == before
    assert client.post(url+"?direct=true", headers=admin, json=payload).status_code == 409
    current = client.get(url, headers=admin).json()
    assert current["active_revision"]["id"] == row["id"] and current["active_items"] == items
    second = {**payload, "expected_active_id": row["id"], "items": before}
    pending = client.post(url, headers=maker, json=second)
    assert pending.status_code == 201, pending.text
    assert client.post(url+"?direct=true", headers=admin, json={**second, "expected_pending_id": pending.json()["id"]}).status_code == 409
    assert client.post(f"{url}/{pending.json()['id']}/reject", headers=checker, json={"remarks": "Retain current mapping"}).status_code == 200
    assert client.get(url, headers=admin).json()["active_revision"]["id"] == row["id"]
    for engine in engines.values():
        engine.dispose()


def test_simple_document_master_direct_edit_preserves_history_and_scopes(tmp_path, monkeypatch):
    from app.shared.product_document_mapping import mapped_document_rows
    client, engines, table = master_client(tmp_path, monkeypatch)
    admin = {"X-Test-User": "4"}
    body = {"document_type": "EXTRA_STATEMENT", "name": "Additional bank statement",
            "mandatory": False, "applicant_type": "BORROWER", "allowed_formats": ["pdf"],
            "max_size_mb": 10, "needs_review": True, "change_reason": "Configure document master",
            "master_config": {"phase": "KYC_PRE_SANCTION", "category": "Bank", "sub_category": "Statements",
                              "applies_to": ["BORROWER", "CO_BORROWER"], "products": [], "active": True}}
    assert client.post("/api/masters/documents?direct=true", json=body).status_code == 403
    assert client.post("/api/masters/documents", json=body).status_code == 403
    created = client.post("/api/masters/documents?direct=true", json=body, headers=admin)
    assert created.status_code == 201, created.text
    first = created.json()
    products = table("los", "product_versions")
    with engines["los"].connect() as connection:
        product = connection.execute(products.select()).mappings().first()
        assert any(row["document_type"] == "EXTRA_STATEMENT" for row in mapped_document_rows(
            connection, lambda name: table("los", name), product, date.today()))
    body["master_config"]["active"] = False
    saved = client.put(f"/api/masters/documents/{first['id']}?direct=true", json=body, headers=admin)
    assert saved.status_code == 200, saved.text
    assert client.put(f"/api/masters/documents/{first['id']}?direct=true", json=body, headers=admin).status_code == 409
    history = client.get("/api/masters/documents/EXTRA_STATEMENT/history", headers=admin).json()["items"]
    assert [row["master_config"]["active"] for row in history] == [False, True]
    with engines["los"].connect() as connection:
        assert not any(row["document_type"] == "EXTRA_STATEMENT" for row in mapped_document_rows(
            connection, lambda name: table("los", name), product, date.today()))
    for engine in engines.values():
        engine.dispose()


def test_simple_document_master_product_scope_and_post_sanction(tmp_path, monkeypatch):
    from app.modules.product_policy.public import get_post_sanction_documents
    from app.shared.product_document_mapping import mapped_document_rows
    client, engines, table = master_client(tmp_path, monkeypatch)
    products = table("los", "product_versions")
    with engines["los"].connect() as connection:
        rows = connection.execute(products.select()).mappings().all()
        first = rows[0]
        second = next(row for row in rows if row["product_code"] != first["product_code"])
    scope = f'{first["product_code"]}|{first["sub_product_code"]}'
    body = {"document_type": "POST_AGREEMENT", "name": "Agreement", "mandatory": True,
            "applicant_type": "BORROWER", "allowed_formats": ["pdf"], "max_size_mb": 10,
            "change_reason": "Configure post sanction documents",
            "master_config": {"phase": "POST_SANCTION", "category": "Agreement", "applies_to": ["BORROWER"],
                              "products": [scope], "active": True}}
    headers = {"X-Test-User": "4"}
    response = client.post("/api/masters/documents?direct=true", json=body, headers=headers)
    assert response.status_code == 201, response.text
    assert [doc["document_code"] for doc in get_post_sanction_documents(first)] == ["POST_AGREEMENT"]
    assert get_post_sanction_documents(second) == []
    with engines["los"].connect() as connection:
        assert all(row["document_type"] != "POST_AGREEMENT" for row in mapped_document_rows(
            connection, lambda name: table("los", name), first, date.today()))
    for engine in engines.values():
        engine.dispose()


def test_simple_master_cannot_remove_approved_policy_document(tmp_path, monkeypatch):
    client, engines, table = master_client(tmp_path, monkeypatch)
    products = table("los", "product_versions")
    docs = table("los", "document_checklist_versions")
    with engines["los"].begin() as connection:
        product = connection.execute(products.select()).mappings().first()
        connection.execute(products.update().where(products.c.id == product["id"]).values(
            approval_status="APPROVED", published_at=datetime.now(), effective_from=date.today(),
            configuration={"required_documents": ["pan"]}))
        pan = connection.execute(docs.select().where(docs.c.document_type == "PAN")).mappings().first()
    body = {"document_type": "PAN", "name": "PAN", "mandatory": False, "applicant_type": "BORROWER",
            "allowed_formats": ["pdf"], "max_size_mb": 10, "change_reason": "Attempt to remove mandatory document",
            "master_config": {"phase": "KYC_PRE_SANCTION", "category": "Identity", "applies_to": ["BORROWER"],
                              "products": [], "active": False}}
    response = client.put(f"/api/masters/documents/{pan['id']}?direct=true", json=body, headers={"X-Test-User": "4"})
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["field"] == "mandatory"
    for engine in engines.values():
        engine.dispose()
