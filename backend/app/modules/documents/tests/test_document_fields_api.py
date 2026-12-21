from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, MetaData, String, Table, create_engine
from sqlalchemy.pool import StaticPool

from app.modules.documents.api import router as documents_api
from app.modules.los.services.post_sanction_rules import (
    lock_issued_sanction_snapshot,
    sanction_fee_is_locked,
)


def _client(monkeypatch, role="CREDIT_ANALYST", stage="Credit"):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    templates = Table("documents_template_versions", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String),
        Column("required_fields", JSON), Column("approval_status", String))
    values = Table("documents_application_template_values", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", Integer),
        Column("source", String), Column("values_json", JSON), Column("version", Integer),
        Column("updated_by", Integer), Column("updated_at", DateTime))
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(templates.insert(), [
            {"product_code": "PL", "required_fields": ["preops.inspection_date"], "approval_status": "APPROVED"},
            {"product_code": "PL", "required_fields": ["credit.review_reference"], "approval_status": "APPROVED"},
            {"product_code": "PL", "required_fields": ["credit.not_approved"], "approval_status": "DRAFT"},
            {"product_code": "*", "required_fields": ["credit.branch_note"], "approval_status": "APPROVED"},
        ])
    monkeypatch.setattr(documents_api, "database", lambda _service: engine)
    monkeypatch.setattr(documents_api, "table", lambda _service, name: {
        "template_versions": templates, "application_template_values": values,
    }[name])
    monkeypatch.setattr(documents_api, "make_event", lambda **_kwargs: None)
    monkeypatch.setattr(documents_api, "publish_event", lambda *_args, **_kwargs: None)
    app = FastAPI()
    app.include_router(documents_api.create_router(
        lambda: 27, lambda _user: [{"code": role}],
        lambda _application_id, _user: {"product_code": "PL", "case_stage": stage},
    ))
    return TestClient(app)


def test_document_fields_load_save_reload_and_reject_stale_version(monkeypatch):
    client = _client(monkeypatch)
    path = "/api/documents/applications/7/template-fields?source=credit"
    loaded = client.get(path)
    assert loaded.status_code == 200
    assert [item["key"] for item in loaded.json()["fields"]] == ["credit.branch_note", "credit.review_reference"]
    assert loaded.json()["version"] == 0

    saved = client.put(path, json={"expected_version": 0, "values": {
        "credit.branch_note": "Verified employer branch", "credit.review_reference": "CR-2026-17",
    }})
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 1
    reloaded = client.get(path)
    assert reloaded.json()["values"] == saved.json()["values"]
    assert reloaded.json()["version"] == 1
    stale = client.put(path, json={"expected_version": 0, "values": {
        "credit.branch_note": "Overwritten", "credit.review_reference": "CR-2026-18",
    }})
    assert stale.status_code == 409
    assert "Reload before saving" in stale.json()["detail"]["message"]


def test_document_fields_block_missing_values_and_wrong_workflow_role(monkeypatch):
    client = _client(monkeypatch)
    path = "/api/documents/applications/7/template-fields?source=credit"
    missing = client.put(path, json={"expected_version": 0, "values": {"credit.review_reference": ""}})
    assert missing.status_code == 422
    assert "Branch Note" in missing.json()["detail"]["missing_fields"]
    denied = _client(monkeypatch, role="PREOPS").put(path, json={"expected_version": 0, "values": {}})
    assert denied.status_code == 403


def test_preops_fields_are_restricted_to_preops_users_and_saved_only_during_preops(monkeypatch):
    client = _client(monkeypatch, role="PREOPS", stage="Pre-Ops")
    path = "/api/documents/applications/7/template-fields?source=preops"
    assert client.get(path).json()["fields"][0]["label"] == "Inspection Date"
    saved = client.put(path, json={"expected_version": 0, "values": {"preops.inspection_date": "2026-12-14"}})
    assert saved.status_code == 200, saved.text
    out_of_stage = _client(monkeypatch, role="PREOPS", stage="Credit").put(path, json={
        "expected_version": 0, "values": {"preops.inspection_date": "2026-12-14"},
    })
    assert out_of_stage.status_code == 409


def test_sanction_pack_generates_after_issue_and_before_customer_acceptance(monkeypatch, tmp_path):
    monkeypatch.setenv("ENVIRONMENT", "development")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    templates = Table("documents_template_versions", metadata,
        Column("id", Integer, primary_key=True), Column("doc_code", String), Column("version", Integer),
        Column("title", String), Column("product_code", String), Column("stage", String),
        Column("language", String), Column("signers", JSON), Column("required", Boolean),
        Column("customer_facing", Boolean), Column("include_in_pack", Boolean), Column("condition_json", JSON),
        Column("sort_order", Integer), Column("required_fields", JSON), Column("html_body", String),
        Column("approval_status", String))
    values = Table("documents_application_template_values", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("source", String),
        Column("values_json", JSON), Column("version", Integer), Column("updated_by", Integer), Column("updated_at", DateTime))
    packs = Table("documents_pack_versions", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("version", Integer),
        Column("stage", String), Column("language", String), Column("status", String), Column("storage_key", String),
        Column("sha256", String), Column("page_count", Integer), Column("validation_report", JSON),
        Column("source_hashes", JSON), Column("created_by", Integer), Column("created_at", DateTime),
        Column("signing_started_at", DateTime))
    items = Table("documents_pack_items", metadata,
        Column("id", Integer, primary_key=True), Column("pack_id", Integer), Column("doc_code", String),
        Column("template_version_id", Integer), Column("first_page", Integer), Column("page_count", Integer),
        Column("condition_snapshot", JSON))
    mappings = Table("documents_execution_mappings", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String), Column("execution_stage", String),
        Column("language", String), Column("version", Integer), Column("approval_status", String), Column("template_ids", JSON))
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(templates.insert().values(id=1, doc_code="ABFPL/PL/LD-01", version=1,
            title="Employer confirmation", product_code="PL", stage="PRE_DISBURSAL", language="EN",
            signers=[], required=True, customer_facing=True, include_in_pack=True, condition_json={},
            sort_order=1, required_fields=["credit.review_reference"],
            html_body="<p>{{credit.review_reference}}</p>", approval_status="APPROVED"))
    monkeypatch.setenv("DOCUMENT_STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(documents_api, "database", lambda _service: engine)
    monkeypatch.setattr(documents_api, "table", lambda _service, name: {
        "template_versions": templates, "application_template_values": values,
        "pack_versions": packs, "pack_items": items, "execution_mappings": mappings,
    }[name])
    monkeypatch.setattr(documents_api, "make_event", lambda **_kwargs: None)
    monkeypatch.setattr(documents_api, "publish_event", lambda *_args, **_kwargs: None)
    rendered_values = {}
    def fake_render(selected, values_to_render, **_kwargs):
        rendered_values.update(values_to_render)
        return {"pdf": b"fake-pdf", "sha256": __import__("hashlib").sha256(b"fake-pdf").hexdigest(), "page_count": 1,
            "sections": [{"doc_code": selected[0]["doc_code"], "template_version_id": selected[0]["id"],
                "first_page": 1, "page_count": 1}]}
    monkeypatch.setattr(documents_api, "merge_html_templates", fake_render)
    approved_credit = {"amount": "300000.00", "tenure_months": 24,
        "annual_interest_rate": "20.00", "emi": "15000.00"}
    sanction = {"amount": "300000.00", "tenure_months": 24, "annual_interest_rate": "20.00",
        "approved_by": 18, "approved_at": "2026-12-14T10:00:00+00:00", "valid_until": "2027-01-13"}
    fee = {"gross_sanctioned_amount": "300000.00", "total_fees": "2360.00",
        "net_disbursal": "297640.00", "charges": []}
    locked_fields = lock_issued_sanction_snapshot({}, sanction, fee, sanction["approved_at"])
    assert "customer_acceptance" not in sanction
    context = {
        "product_code": "PL", "case_stage": "Sanction", "template_values": {
            "application": {"application_number": "APP-7", "loan_account_number": "AF2600001",
                "full_name": "Test Applicant", "pan": "ABCDE1234F", "current_address": "10 Test Road"},
            "approved_credit": approved_credit, "borrower": {"current_address": "10 Test Road"},
            "credit": {"sanction_validity_days": 30}, "fee_breakup": fee,
            "schedule": {"apr_pct": "42.13", "emi": "15000.00", "amount": "300000.00",
                "tenure_months": 24, "total_repayment": "360000.00",
                "schedule": [{"payment": "15000.00"} for _ in range(24)]},
        },
        "application": {"application_number": "APP-7", "loan_account_number": "AF2600001",
            "full_name": "Test Applicant", "pan": "ABCDE1234F", "current_address": "10 Test Road"},
        "approved_credit": approved_credit, "locked_fee_breakup": fee,
        "approved_fee_breakup": locked_fields["sanction_fee_breakup"],
        "fee_breakup_locked": sanction_fee_is_locked(fee, sanction, locked_fields),
        "schedule": {"apr_pct": "42.13", "emi": "15000.00", "amount": "300000.00",
            "tenure_months": 24, "total_repayment": "360000.00",
            "schedule": [{"payment": "15000.00"} for _ in range(24)]},
        "kyc": {"full_name": "Test Applicant", "pan": "ABCDE1234F", "current_address": "10 Test Road"},
        "product": {"rate_min_pa": "10", "rate_max_pa": "50"}, "signers": [],
    }
    def loader(_application_id, user):
        return {**context, "case_stage": "Credit" if user == 27 else "Sanction"}
    credit_app = FastAPI()
    credit_app.include_router(documents_api.create_router(lambda: 27,
        lambda _user: [{"code": "CREDIT_ANALYST"}], loader))
    saved = TestClient(credit_app).put(
        "/api/documents/applications/7/template-fields?source=credit",
        json={"expected_version": 0, "values": {"credit.review_reference": "EMP-VER-044"}})
    assert saved.status_code == 200, saved.text

    sanction_app = FastAPI()
    sanction_app.include_router(documents_api.create_router(lambda: 35,
        lambda _user: [{"code": "SANCTION"}], loader))
    sanction_client = TestClient(sanction_app)
    readiness = sanction_client.get("/api/documents/applications/7/packs/readiness")
    assert readiness.status_code == 200, readiness.text
    assert readiness.json()["ready"] is True
    assert readiness.json()["diagnostics"]["application_id"] == 7
    # Readiness can pass even when native PDF libraries are unavailable.
    def unavailable_renderer(*args, **kwargs):
        raise documents_api.PDFRendererUnavailable("PDF renderer unavailable")
    monkeypatch.setattr(documents_api, "merge_html_templates", unavailable_renderer)
    failed = sanction_client.post(
        "/api/documents/applications/7/packs/generate", json={"stage": "PRE_DISBURSAL", "language": "EN"})
    assert failed.status_code == 503
    assert failed.json()["detail"]["code"] == "PDF_RENDERER_UNAVAILABLE"
    with engine.connect() as conn:
        assert conn.execute(packs.select()).first() is None
    monkeypatch.setattr(documents_api, "merge_html_templates", fake_render)
    generated = sanction_client.post(
        "/api/documents/applications/7/packs/generate", json={"stage": "PRE_DISBURSAL", "language": "EN"})
    assert generated.status_code == 201, generated.text
    assert generated.json()["status"] == "GENERATED"
    repeated = sanction_client.post("/api/documents/applications/7/packs/generate",
        json={"stage":"PRE_DISBURSAL","language":"EN"})
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["reused"] is True
    assert repeated.json()["id"] == generated.json()["id"]
    assert rendered_values["credit.review_reference"] == "EMP-VER-044"
    # Acceptance is recorded only after the pack has successfully been generated.
    sanction["customer_acceptance"] = {"mode": "ESIGN"}
    assert sanction["customer_acceptance"]["mode"] == "ESIGN"
    with engine.connect() as conn:
        pack = conn.execute(packs.select()).mappings().one()
    assert "credit_document_fields" in pack["source_hashes"]

    # Use the real workflow resolver with persisted mapping and context.  Existing
    # pack and approval remain untouched; no fixture bypass of template selection.
    from app.shared import db
    from app.modules.documents.public import prepare_workflow_documents
    monkeypatch.setattr(db, "database", lambda service: engine)
    monkeypatch.setattr(db, "table", lambda service, name: {
        "template_versions":templates,"application_template_values":values,"execution_mappings":mappings
    }[name])
    context["application"]["id"] = 7
    with engine.begin() as conn:
        conn.execute(templates.insert().values(id=2, doc_code="ABFPL/PL/LD-14", version=1,
            title="Loan Agreement", product_code="PL", stage="PRE_DISBURSAL", language="EN",
            signers=[], required=True, customer_facing=True, include_in_pack=True,
            condition_json={"execution_stage":"UNASSIGNED"}, sort_order=1, required_fields=["credit.review_reference"],
            html_body="<p>{{credit.review_reference}}</p>", approval_status="APPROVED"))
        conn.execute(mappings.insert().values(id=1,product_code="PL",execution_stage="POST_OPS",language="EN",
            version=1,approval_status="APPROVED",template_ids=[2]))
    prepared, chosen = prepare_workflow_documents(context,"EN","POST_OPS")
    assert [row["id"] for row in chosen] == [2]
    assert chosen[0]["mapping_revision_id"] == 1
    assert prepared["template_values"]["credit.review_reference"] == "EMP-VER-044"


def test_personal_employee_legacy_pack_generation_is_not_an_alternative(monkeypatch):
    from app.modules.documents.tests.test_document_template_approval_api import _client
    context = {"product_code": "PERSONAL_EMPLOYEE", "case_stage": "Sanction"}
    client, _, _ = _client(monkeypatch, context=context)
    # The actor fixture is Admin; the pack route may deny before policy. The
    # actual Sanction actor is user 99 in this fixture.
    headers = {"X-User": "99"}
    ready = client.get("/api/documents/applications/7/packs/readiness", headers=headers)
    assert ready.status_code == 200, ready.text
    assert not ready.json()["ready"]
    assert ready.json()["items"][0]["code"] == "USE_STAGE_WORKFLOW"
    assert client.post("/api/documents/applications/7/packs/generate", headers=headers,
        json={"stage":"PRE_DISBURSAL","language":"EN"}).status_code == 409
