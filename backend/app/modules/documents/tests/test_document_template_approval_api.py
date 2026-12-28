from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from sqlalchemy import Boolean, Column, Date, DateTime, Numeric, Integer, JSON, MetaData, String, Table, create_engine
from sqlalchemy.pool import StaticPool

from app.modules.documents.api import router as documents_api


def _client(monkeypatch, *, body="", status="DRAFT", maker_id=11, user_id=12, audit_events=None, context=None):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    templates = Table("documents_template_versions", metadata,
        Column("id", Integer, primary_key=True), Column("maker_id", Integer),
        Column("html_body", String), Column("approval_status", String),
        Column("checker_id", Integer), Column("approved_at", DateTime),
        Column("doc_code", String), Column("product_code", String), Column("language", String),
        Column("version", Integer), Column("title", String), Column("stage", String),
        Column("signers", JSON), Column("required", Boolean), Column("customer_facing", Boolean),
        Column("include_in_pack", Boolean), Column("condition_json", JSON), Column("sort_order", Integer),
        Column("required_fields", JSON), Column("change_reason", String), Column("created_at", DateTime))
    mappings = Table("documents_execution_mappings", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String), Column("execution_stage", String),
        Column("language", String), Column("version", Integer), Column("approval_status", String),
        Column("template_ids", JSON), Column("maker_id", Integer), Column("checker_id", Integer),
        Column("change_reason", String), Column("created_at", DateTime), Column("approved_at", DateTime))
    configurations = Table("documents_workflow_configurations", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String), Column("sub_product_code", String),
        Column("language", String), Column("version", Integer), Column("approval_status", String),
        Column("rules", JSON), Column("maker_id", Integer), Column("checker_id", Integer),
        Column("change_reason", String), Column("created_at", DateTime), Column("approved_at", DateTime))
    values = Table("documents_application_template_values", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("values_json", JSON))
    stamp_rules = Table("documents_stamp_duty_rules", metadata,
        Column("id", Integer, primary_key=True), Column("state_code", String), Column("document_type", String),
        Column("rule_json", JSON), Column("cap_amount", Numeric(14, 2)), Column("effective_from", Date),
        Column("effective_to", Date), Column("approval_status", String), Column("version", Integer),
        Column("maker_id", Integer), Column("checker_id", Integer), Column("created_at", DateTime))
    packs = Table("documents_pack_versions", metadata, Column("id", Integer, primary_key=True),
                  Column("application_id", Integer), Column("status", String))
    certificates = Table("documents_stamp_certificates", metadata, Column("id", Integer, primary_key=True),
                         Column("application_id", Integer), Column("pack_id", Integer),
                         Column("document_type", String), Column("status", String))
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(templates.insert().values(id=1, maker_id=maker_id, html_body=body,
            approval_status=status, doc_code="ABFPL/PL/LD-02", product_code="*", language="EN",
            title="KFS", version=1, stage="PRE_DISBURSAL", signers=["borrower"], required=True,
            customer_facing=True, include_in_pack=True, condition_json={}, sort_order=20,
            required_fields=[], change_reason="Initial catalogue"))
    monkeypatch.setattr(documents_api, "database", lambda _service: engine)
    monkeypatch.setattr(documents_api, "table", lambda _service, name: {"pack_versions": packs, "stamp_certificates": certificates, "stamp_duty_rules": stamp_rules, "execution_mappings": mappings, "workflow_configurations": configurations, "application_template_values": values}.get(name, templates))
    monkeypatch.setattr(documents_api, "make_event", lambda **kwargs: kwargs)
    monkeypatch.setattr(documents_api, "publish_event", lambda event: audit_events.append(event) if audit_events is not None else None)
    app = FastAPI()
    def actor(x_user: int = Header(default=user_id)):
        return x_user
    app.include_router(documents_api.create_router(
        actor, lambda user: [{"code": "ADMIN" if user != 99 else "SANCTION"}], lambda *_args: context or {}))
    return TestClient(app), engine, templates


def test_blank_seed_template_returns_clear_actionable_approval_error(monkeypatch):
    client, _engine, _templates = _client(monkeypatch)

    response = client.post("/api/documents/templates/1/approve")

    assert response.status_code == 422
    assert response.json()["detail"]["message"] == (
        "This draft has no HTML document content. Edit the current draft or create a new version, "
        "import the approved legal wording, save it, then ask a different Admin to approve it.")


def test_nonempty_template_can_be_approved_by_a_different_admin(monkeypatch):
    client, engine, templates = _client(monkeypatch, body="<h1>Approved wording</h1>")

    response = client.post("/api/documents/templates/1/approve")

    assert response.status_code == 200, response.text
    assert response.json() == {"id": 1, "approval_status": "APPROVED"}
    with engine.connect() as conn:
        row = conn.execute(templates.select()).mappings().one()
    assert row["approval_status"] == "APPROVED"
    assert row["checker_id"] == 12
    assert row["approved_at"] is not None


def test_already_approved_template_cannot_be_approved_again(monkeypatch):
    client, _engine, _templates = _client(monkeypatch, body="<p>Wording</p>", status="APPROVED")

    response = client.post("/api/documents/templates/1/approve")

    assert response.status_code == 409
    assert response.json()["detail"] == "Only a draft document template can be approved"


def test_seed_draft_can_be_edited_repeatedly_and_approved_without_new_version(monkeypatch):
    audit = []
    client, engine, templates = _client(monkeypatch, maker_id=None, audit_events=audit)
    base = "/api/documents/templates"
    edit = base + "/1"
    def draft():
        return client.get(base).json()["items"][0]
    def payload(row, body):
        keys = ("doc_code", "title", "product_code", "stage", "language", "signers", "required",
                "customer_facing", "include_in_pack", "condition_json", "sort_order", "required_fields")
        return {key: row[key] for key in keys} | {"html_body": body, "change_reason": "Update KFS wording",
                                                "expected_revision": row["draft_revision"]}

    initial = draft()
    first = payload(initial, "<p>First test wording</p>")
    assert client.put(edit, json=first, headers={"X-User": "99"}).status_code == 403
    assert client.put(edit, json=first | {"html_body": " "}).status_code == 422
    assert client.put(edit, json=first | {"language": "TE"}).status_code == 422
    first_save = client.put(edit, json=first)
    assert first_save.status_code == 200, first_save.text
    assert first_save.json()["version"] == 1
    saved = draft()
    assert saved["maker_id"] == 12
    assert saved["html_body"] == first["html_body"]
    assert client.put(edit, json=first).status_code == 409

    second = payload(saved, "<p>Second test wording</p>")
    assert client.put(edit, json=second).status_code == 200
    current = draft()
    # Stale checker cannot approve; same maker cannot approve latest draft.
    assert client.post(edit + "/approve", json={"expected_revision": saved["draft_revision"]}, headers={"X-User":"13"}).status_code == 409
    assert client.post(edit + "/approve", json={"expected_revision": current["draft_revision"]}).status_code == 409
    assert client.post(edit + "/approve", json={"expected_revision": current["draft_revision"]}, headers={"X-User":"13"}).status_code == 200
    assert client.put(edit, json=payload(draft(), "<p>Must not overwrite</p>")).status_code == 409
    with engine.connect() as conn:
        rows = conn.execute(templates.select()).mappings().all()
    assert len(rows) == 1 and rows[0]["version"] == 1
    assert rows[0]["html_body"] == second["html_body"] and rows[0]["checker_id"] == 13
    changes = [event for event in audit if event["action"] == "TEMPLATE_DRAFT_UPDATED"]
    assert len(changes) == 2
    assert changes[0]["new_value"]["new_revision"] == changes[1]["new_value"]["previous_revision"]
    # An explicit New version creates a new draft; approved v1 stays untouched.
    created = client.post(base, json=second)
    assert created.status_code == 201 and created.json()["version"] == 2
    with engine.connect() as conn:
        rows = conn.execute(templates.select().order_by(templates.c.version)).mappings().all()
    assert [(row["version"], row["approval_status"]) for row in rows] == [(1,"APPROVED"),(2,"DRAFT")]


def test_workflow_assignment_is_product_scoped_and_requires_valid_stage(monkeypatch):
    client, _engine, _templates = _client(monkeypatch, body="<p>Approved KFS</p>", status="APPROVED")
    base = "/api/documents/templates"
    payload = dict(doc_code="ABFPL/PL/LD-14", title="Loan Agreement",
                   product_code="PERSONAL_EMPLOYEE", stage="PRE_DISBURSAL", language="EN",
                   sort_order=10, html_body="<p>Approved agreement test wording</p>", change_reason="Configure workflow assignment")
    assert client.post(base, json=payload | {"condition_json":{"execution_stage":"SANCTION"}}).status_code == 422
    result = client.post(base, json=payload | {"condition_json":{"execution_stage":"POST_OPS"}})
    assert result.status_code == 201, result.text
    new_id = result.json()["id"]
    assert client.post(f"{base}/{new_id}/approve", headers={"X-User":"13"}).status_code == 200
    rows = client.get(base+"?product_code=PERSONAL_EMPLOYEE").json()["items"]
    assert {row["execution_stage"] for row in rows if row["effective_for_product"]} == {"POST_OPS","SANCTION"}
    assert all(row["id"] != new_id for row in client.get(base+"?product_code=OTHER_PRODUCT").json()["items"])

def test_independent_mapping_requires_approved_template_and_separate_checker(monkeypatch):
    client, engine, templates = _client(monkeypatch, body="<p>Approved agreement</p>", status="APPROVED")
    with engine.begin() as conn:
        conn.execute(templates.update().values(doc_code="ABFPL/PL/LD-14", product_code="LEGACY_PRODUCT"))
    base = "/api/documents/execution-mappings"
    payload = {"product_code":"LEGACY_PRODUCT","execution_stage":"POST_OPS","language":"EN",
               "template_ids":[1],"change_reason":"Configure agreement","expected_version":0}
    assert client.post(base, json=payload, headers={"X-User":"99"}).status_code == 403
    assert client.post(base, json=payload | {"language":"TE"}).status_code == 422
    assert client.post(base, json=payload | {"product_code":"OTHER"}).status_code == 422
    result = client.post(base, json=payload)
    assert result.status_code == 201, result.text
    ident = result.json()["id"]
    assert client.post(base, json=payload).status_code == 409
    assert client.post(f"{base}/{ident}/approve").status_code == 409
    assert client.post(f"{base}/{ident}/approve",headers={"X-User":"99"}).status_code == 403
    assert client.post(f"{base}/{ident}/approve",headers={"X-User":"13"}).status_code == 200
    assert client.get(base+"?product_code=LEGACY_PRODUCT").json()["items"][0]["approval_status"] == "APPROVED"
    from app.modules.documents.services.execution_mapping import mapped_templates
    from app.modules.documents.api import router as api
    with engine.connect() as conn:
        rows=conn.execute(templates.select()).mappings().all()
        result=mapped_templates(conn,api.table("documents","execution_mappings"),rows,
            {"product_code":"LEGACY_PRODUCT"},"EN","POST_OPS")
        assert [row["id"] for row in result] == [1]
        assert result[0]["mapping_revision_id"] == ident
        assert mapped_templates(conn,api.table("documents","execution_mappings"),rows,
            {"product_code":"OTHER"},"EN","POST_OPS") is None

def test_workflow_configuration_requires_distinct_checker_and_current_revision(monkeypatch):
    from app.modules.documents.services.workflow_configuration import personal_defaults
    client, engine, templates = _client(monkeypatch, body="<p>KFS wording</p>", status="APPROVED")
    base = "/api/documents/workflow-configurations"
    scope = {"product_code": "PERSONAL_EMPLOYEE", "sub_product_code": "STANDARD", "language": "EN"}
    query = client.get(base, params=scope)
    assert query.status_code == 200
    assert len(query.json()["suggested_rules"]) == 6
    assert query.json()["items"] == []
    rules = [dict(rule, template_id=i) for i, rule in enumerate(personal_defaults(), 1)]
    with engine.begin() as conn:
        for i, rule in enumerate(rules[1:], 2):
            conn.execute(templates.insert().values(id=i, maker_id=11, html_body="<p>Approved fixture</p>",
                approval_status="APPROVED", doc_code=f"TEST-{i}", product_code="*", language="EN",
                title=rule["name"], version=1, condition_json={}, stage="POST_DISBURSAL" if rule["generation_stage"]=="POST_DISBURSAL" else "PRE_DISBURSAL"))
    partial = dict(scope, rules=rules[:1], change_reason="Incomplete configuration", expected_version=0)
    first_partial = client.post(base, json=partial)
    assert first_partial.status_code == 201
    assert client.get(base, params=scope).json()["approval_blocker"]
    assert client.post(f"{base}/{first_partial.json()['id']}/approve", headers={"X-User":"11"}).status_code == 422
    payload = dict(scope, rules=rules, change_reason="Configure documents", expected_version=1)
    assert client.post(base, json=payload, headers={"X-User": "99"}).status_code == 403
    first = client.post(base, json=payload)
    assert first.status_code == 201, first.text
    ident = first.json()["id"]
    assert client.post(base, json=payload).status_code == 409
    assert client.post(f"{base}/{ident}/approve").status_code == 409
    second = client.post(base, json=dict(payload, expected_version=2))
    assert second.status_code == 201
    assert client.get(base, params=scope).json()["approval_blocker"] is None
    assert client.post(f"{base}/{ident}/approve", headers={"X-User": "11"}).status_code == 409
    assert client.post(f"{base}/{second.json()['id']}/approve", headers={"X-User": "11"}).status_code == 200
    assert client.get(base, params=scope).json()["items"][0]["approval_status"] == "APPROVED"
    mapping = documents_api.table("documents", "execution_mappings")
    with engine.begin() as conn:
        conn.execute(mapping.insert().values(product_code="PERSONAL_EMPLOYEE", execution_stage="POST_OPS",
            language="EN", version=1, approval_status="APPROVED", template_ids=[3], maker_id=11, checker_id=12))
    listing = client.get(base, params=scope).json()
    assert listing["legacy_mappings"][0]["template_ids"] == [3]
    assert listing["items"][0]["rules"] == rules
    assert client.get(base, params=scope, headers={"X-User":"99"}).status_code == 403



def test_pdf_form_draft_approval_requires_valid_mapping(monkeypatch):
    from app.modules.documents.tests.test_workflow_configuration import form_template
    client, engine, templates = _client(monkeypatch)
    config = form_template()["condition_json"]
    with engine.begin() as conn:
        conn.execute(templates.update().values(condition_json=config))
    assert client.post("/api/documents/templates/1/approve").status_code == 200

def test_pdf_preview_is_read_only_and_reports_missing_data(monkeypatch):
    from app.modules.documents.tests.test_workflow_configuration import form_template
    context = {"product_code": "PERSONAL_EMPLOYEE", "template_values": {}}
    client, engine, templates = _client(monkeypatch, context=context)
    with engine.begin() as conn:
        conn.execute(templates.update().values(condition_json=form_template()["condition_json"]))
    url = "/api/documents/templates/1/preview?application_id=13"
    assert client.get(url, headers={"X-User": "99"}).status_code == 403
    missing = client.get(url)
    assert missing.status_code == 200
    assert missing.json()["missing_fields"] == ["borrower.full_name"]
    assert missing.json()["readiness"][0]["owner_stage"] == "Pre-Ops"
    context["template_values"]["borrower"] = {"full_name": "Sample Person"}
    preview = client.get(url)
    assert preview.status_code == 200
    assert preview.headers["cache-control"] == "no-store"
    assert preview.json()["pdf_base64"].startswith("JVBER")
    with engine.connect() as conn:
        assert conn.execute(templates.select()).mappings().one()["approval_status"] == "DRAFT"


def test_personal_employee_legacy_mapping_write_and_approval_are_closed(monkeypatch):
    client, engine, _ = _client(monkeypatch, body="<p>KFS wording</p>", status="APPROVED")
    mapping = documents_api.table("documents", "execution_mappings")
    payload = {"product_code":"PERSONAL_EMPLOYEE","execution_stage":"POST_OPS","language":"EN",
               "template_ids":[1],"change_reason":"Earlier mapping","expected_version":0}
    with engine.begin() as conn:
        conn.execute(mapping.insert().values(id=1, **{k:v for k,v in payload.items() if k!="expected_version"},
            maker_id=11, version=1, approval_status="DRAFT"))
    assert client.post("/api/documents/execution-mappings", json=payload).status_code == 409
    assert client.post("/api/documents/execution-mappings/1/approve").status_code == 409
    with engine.connect() as conn:
        assert conn.execute(mapping.select()).mappings().one()["approval_status"] == "DRAFT"


def test_direct_admin_document_save_keeps_old_template_and_checks_stale_revision(monkeypatch):
    client, engine, templates = _client(monkeypatch, body="<p>Original</p>", status="APPROVED")
    base = "/api/documents/templates"
    original = client.get(base).json()["items"][0]
    keys = ("doc_code", "title", "product_code", "stage", "language", "signers", "required",
            "customer_facing", "include_in_pack", "condition_json", "sort_order", "required_fields")
    payload = {key: original[key] for key in keys} | {
        "html_body": "<p>Updated</p>", "change_reason": "Update approved wording",
        "expected_revision": original["draft_revision"]}
    path = base+"/1?direct=true"
    assert client.put(path, json=payload, headers={"X-User": "99"}).status_code == 403
    assert client.put(path, json=payload | {"html_body": " "}).status_code == 422
    saved = client.put(path, json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()["approval_status"] == "APPROVED"
    assert client.put(path, json=payload).status_code == 409
    assert client.post(base+"?direct=true", json=payload).status_code == 409
    with engine.connect() as conn:
        rows = conn.execute(templates.select().order_by(templates.c.version)).mappings().all()
    assert [row["html_body"] for row in rows] == ["<p>Original</p>", "<p>Updated</p>"]
    assert rows[0]["id"] == 1 and rows[1]["id"] != 1


def test_current_stamp_rule_validation_history_and_permissions(monkeypatch):
    audit = []
    client, engine, _ = _client(monkeypatch, audit_events=audit)
    url = "/api/documents/stamp-duty-rules"
    payload = {"state_code": "ZZ", "document_type": "KFS", "rule_json": {"calculation": "FLAT", "amount": "10"},
               "change_reason": "Fixture rule"}
    assert client.get(url, headers={"X-User": "99"}).status_code == 403
    assert client.post(url+"?direct=true", json=payload, headers={"X-User": "99"}).status_code == 403
    for amount in ("NaN", "not a number", "-1"):
        assert client.post(url+"?direct=true", json={**payload, "rule_json": {"calculation": "FLAT", "amount": amount}}).status_code == 422
    first = client.post(url+"?direct=true", json=payload)
    assert first.status_code == 201, first.text
    assert client.post(url+"?direct=true", json=payload).status_code == 409
    assert client.get(url).json()["items"][0]["status"] == "ACTIVE"
    second = client.post(url+"?direct=true", json={**payload, "expected_id": first.json()["id"],
        "rule_json": {"calculation": "FLAT", "amount": "20"}})
    assert second.status_code == 201, second.text
    assert client.post(url+"?direct=true", json={**payload, "expected_id": first.json()["id"]}).status_code == 409
    history = client.get(f"{url}/{second.json()['id']}/history").json()["items"]
    assert [r["rule_json"]["amount"] for r in history] == ["20", "10"]
    assert audit[-1]["new_value"]["before"]["id"] == first.json()["id"]
    assert client.post(f"{url}/{first.json()['id']}/approve", headers={"X-User": "13"}).status_code == 409
    engine.dispose()


def test_existing_stamp_certificate_blocks_repeat_after_rule_update(monkeypatch):
    client, engine, _ = _client(monkeypatch)
    metadata = MetaData()
    packs = Table("documents_pack_versions", metadata, autoload_with=engine)
    certificates = Table("documents_stamp_certificates", metadata, autoload_with=engine)
    with engine.begin() as conn:
        conn.execute(packs.insert().values(id=1, application_id=15, status="GENERATED"))
        conn.execute(certificates.insert().values(application_id=15, pack_id=1, document_type="KFS", status="SUCCESS"))
    def no_vendor(*args, **kwargs):
        raise AssertionError("Must not call stamping vendor twice")
    monkeypatch.setattr(documents_api, "request_estamp", no_vendor)
    response = client.post("/api/documents/applications/15/packs/1/stamp", json={"document_type": "KFS"})
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]
    engine.dispose()


def test_review_source_cannot_be_approved_or_direct_saved(monkeypatch):
    body = '<section data-source-review-only="true">Blank legal review</section>'
    client, engine, templates = _client(monkeypatch, body=body)
    response = client.post("/api/documents/templates/1/approve")
    assert response.status_code == 422
    assert "review-only" in response.json()["detail"]
    row = client.get("/api/documents/templates").json()["items"][0]
    keys = ("doc_code", "title", "product_code", "stage", "language", "signers", "required",
            "customer_facing", "include_in_pack", "condition_json", "sort_order", "required_fields")
    payload = {key: row[key] for key in keys} | {"html_body": body,
                "change_reason": "Review source", "expected_revision": row["draft_revision"]}
    response = client.put("/api/documents/templates/1?direct=true", json=payload)
    assert response.status_code == 422
    assert "review-only" in response.json()["detail"]
    with engine.connect() as conn:
        assert conn.execute(templates.select()).mappings().one()["approval_status"] == "DRAFT"
