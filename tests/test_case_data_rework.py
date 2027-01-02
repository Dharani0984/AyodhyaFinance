"""Correction safety against the actual migrated LOS tables."""
from datetime import datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi import HTTPException

from app.modules.los.services import case_data_rework as service


@pytest.fixture(scope="module")
def migrated(tmp_path_factory):
    db = tmp_path_factory.mktemp("case_rework") / "los.db"
    mp = pytest.MonkeyPatch()
    mp.setenv("LOS_DATABASE_URL", f"sqlite:///{db}")
    command.upgrade(Config("backend/services/los/alembic.ini"), "head")
    engine = sa.create_engine(f"sqlite:///{db}")
    md = sa.MetaData()
    md.reflect(engine)
    mp.undo()
    yield engine, md.tables
    engine.dispose()


@pytest.fixture
def scenario(migrated, monkeypatch):
    engine, tables = migrated
    connection = engine.connect()
    tx = connection.begin()
    monkeypatch.setattr(service, "table", lambda _, name: tables[name])
    now = datetime(2026, 12, 1)
    app = tables["application_details"]
    connection.execute(app.insert().values(id=900, application_number="CORRECTION-900", customer_id=901,
        user_id=5, sourced_by_user_id=5, branch_id=1, role_id=1, created_at=now))
    connection.execute(tables["los_summary"].insert().values(application_id=900, stage="Post-Ops",
        sub_stage="eNACH Mandate", status="In Progress", stage_entered_at=now, assignee_user_id=5))
    version = connection.scalar(sa.select(sa.func.min(tables["product_versions"].c.id)))
    connection.execute(tables["loan_requirement"].insert().values(application_id=900, product_version_id=version,
        requested_amount=200000, tenure_months=24, product_fields={"sanctioned_amount": 200000,
            "sanction_fee_breakup": {"total": 500}, "unrelated": "keep"}))
    connection.execute(tables["credit_workflow_state"].insert().values(application_id=900,
        step_state={"Credit Approval": "Completed"}, decision_locked_at=now, updated_at=now))
    connection.execute(tables["credit_appraisal_draft_heads"].insert().values(application_id=900,
        current_version=2,status="SUBMITTED",updated_at=now,updated_by=4))
    connection.execute(tables["credit_decisions"].insert().values(application_id=900, decision_type="FINAL_CREDIT_APPROVAL",
        version=1,decision="APPROVE",payload={"amount":200000},status="APPROVED",maker_id=4,checker_id=6,created_at=now))
    connection.execute(tables["preops_case_state"].insert().values(application_id=900, kyc_consent={"consented_at":"before"},
        kyc_results={"pan":{"status":"VERIFIED"}},screening={"done":True},completed_steps=["Document Scrutiny","KYC Verification"],
        step_state={"KYC Verification":"Completed"},updated_by=4,updated_at=now))
    docs=tables["application_documents"]
    for id, stage, category in [(1,"Post-Ops","AGREEMENT_SIGNED"),(2,"Application","PAN"),(3,"Sanction","KFS")]:
        connection.execute(docs.insert().values(id=id,application_id=900,stage=stage,sub_stage="Documents",category=category,
            file_name=f"{id}.pdf",storage_key=f"immutable/{id}",mime_type="application/pdf",size_bytes=500,
            sha256=str(id)*64,review_status="VERIFIED",uploaded_by=5,uploaded_at=now))
    connection.execute(tables["post_sanction_workflow_state"].insert().values(application_id=900,
        step_state={"Agreement Generation":"Completed","eNACH Mandate":"Completed"},
        documents=[{"id":1,"category":"AGREEMENT_SIGNED"},{"id":3,"category":"KFS"}],conditions=[],
        agreement={"signed_document":{"id":1}},esign={"status":"SIGNED"},sanction={"customer_acceptance":True},
        enach={"status":"ACTIVE"},fee_breakup={"total":500},updated_at=now))
    yield connection,tables
    tx.rollback()
    connection.close()


@pytest.mark.parametrize("code,expected", [
    ("borrower", {"kyc","cam","credit","fee","documents","mandate","qc"}),
    ("co_applicants_guarantors", {"kyc","cam","credit","fee","documents","mandate","qc"}),
    ("employment_income", {"cam","credit","fee","documents","mandate","qc"}),
    ("bank_accounts", {"cam","credit","fee","documents","mandate","qc"}),
    ("bank_summary", {"cam","credit","fee","documents","mandate","qc"}),
    ("bureau", {"cam","credit","fee","documents","mandate","qc"}),
    ("loan_details", {"cam","credit","fee","documents","mandate","qc"}),
    ("communication", {"fee","documents","mandate","qc"}),
])
def test_dependency_matrix(code, expected):
    assert set(service.dependencies(code, ["changed"])) == expected
    assert service.dependencies(code, []) == []


def test_postops_income_edit_preserves_history_and_requires_fresh_approval(scenario):
    connection, tables = scenario
    current=service.lock_case(connection,900,"Post-Ops")
    routed=service.record_change(connection,900,current,"employment_income",{"net_salary":"50000"},
        {"net_salary":"45000"},"Correct salary",5)
    assert routed["stage"] == "Credit"
    def get(name):
        return connection.execute(sa.select(tables[name])).mappings().one()
    assert get("credit_decisions")["status"] == "SUPERSEDED"
    assert get("credit_decisions")["payload"] == {"amount":200000}
    assert service.credit_terms_locked(connection,900)
    assert get("credit_appraisal_draft_heads")["current_version"] == 3
    assert get("post_sanction_workflow_state")["agreement"] is None
    assert get("post_sanction_workflow_state")["enach"] is None
    assert get("loan_requirement")["product_fields"] == {"unrelated":"keep"}
    rows=connection.execute(sa.select(tables["application_documents"]).order_by(tables["application_documents"].c.id)).mappings().all()
    assert [x["review_status"] for x in rows] == ["SUPERSEDED","VERIFIED","SUPERSEDED"]
    assert rows[0]["sha256"] == "1"*64 and rows[0]["storage_key"] == "immutable/1"
    audit=get("case_data_changes")
    assert audit["old_values"] == {"net_salary":"50000"}
    assert audit["new_values"] == {"net_salary":"45000"}
    assert audit["superseded_snapshot"]["post_sanction"]["agreement"]["signed_document"]["id"] == 1


def test_missing_reason_noop_and_paid_guard(scenario):
    connection,tables=scenario
    current=service.lock_case(connection,900)
    assert service.record_change(connection,900,current,"borrower",{"name":"A"},{"name":"A"},"",5) is None
    with pytest.raises(HTTPException,match="422"):
        service.record_change(connection,900,current,"borrower",{"name":"A"},{"name":"B"},"",5)
    connection.execute(tables["los_summary"].update().values(status="Disbursed"))
    with pytest.raises(HTTPException,match="409"):
        service.lock_case(connection,900)
    assert connection.scalar(sa.select(sa.func.count()).select_from(tables["case_data_changes"])) == 0


def test_identity_correction_restarts_kyc(scenario):
    connection,tables=scenario
    current=service.lock_case(connection,900)
    routed=service.record_change(connection,900,current,"borrower",{"pan":"OLD"},{"pan":"NEW"},"Correct PAN",5)
    assert routed["stage"]=="Pre-Ops"
    pre=connection.execute(sa.select(tables["preops_case_state"])).mappings().one()
    assert pre["kyc_results"]=={} and pre["kyc_consent"]=={} and pre["screening"]=={}


def test_access_restricts_edit_stages_roles_assignee_and_terms():
    record={"stage":"Post-Ops","status":"In Progress","assignee_user_id":5,"credit_terms_locked":True}
    assert service.edit_access("borrower",record,{"POSTOPS"},5)[0]
    assert not service.edit_access("borrower",record,{"POSTOPS"},6)[0]
    assert not service.edit_access("loan_details",record,{"POSTOPS"},5)[0]
    assert not service.edit_access("borrower",{**record,"stage":"Credit"},{"CREDIT"},5)[0]
    assert not service.edit_access("borrower",{**record,"configuration":{"application_data_edit_stages":["Application"]}},{"POSTOPS"},5)[0]


def test_correction_endpoints_enforce_reason_assignment_and_terms(scenario, monkeypatch):
    from contextlib import nullcontext
    from fastapi.testclient import TestClient
    from app.modules.los.tests.test_legacy_case_product_availability import isolated_case_api

    connection, tables = scenario
    api = isolated_case_api(monkeypatch)
    monkeypatch.setattr(api.stage_move, "installed", lambda _: False)
    # Execute the real HTTP handlers in the same isolated migration-backed transaction.
    class FixtureDatabase:
        def begin(self):
            return nullcontext(connection)

    actor_id = [5]
    api.app.dependency_overrides[api.actor] = lambda: actor_id[0]
    monkeypatch.setattr(api, "table", lambda _, name: tables[name])
    monkeypatch.setattr(api, "database", lambda _: FixtureDatabase())
    monkeypatch.setattr(api, "role_codes", lambda *_: {"POSTOPS"})
    monkeypatch.setattr(api, "los_role_codes", lambda *_: {"POSTOPS"})
    monkeypatch.setattr(api, "branch_access", lambda *_: {"code": "POSTOPS"})
    monkeypatch.setattr(api, "los_branch_access", lambda *_: {"code": "POSTOPS"})
    monkeypatch.setattr(service, "allocate_return", lambda *_: None)

    def detail(*_):
        current = dict(connection.execute(sa.select(tables["los_summary"])).mappings().one())
        current.update(id=900, configuration={}, credit_terms_locked=True, sections={})
        return current

    monkeypatch.setattr(api, "case_detail", detail)
    client = TestClient(api.app)
    base = "/api/branches/1/cases/CORRECTION-900"
    payload = {"payload": {"net_salary": "45000"}, "completion_status": "DRAFT"}
    assert client.put(base + "/sections/employment_income", json=payload).status_code == 422
    actor_id[0] = 7
    assert client.put(base + "/sections/employment_income", json={**payload, "change_reason": "Review"}).status_code == 403
    assert client.post(base + "/data-change-request", json={"section_code": "loan_details", "reason": "Review terms"}).status_code == 403
    actor_id[0] = 5
    assert client.put(base + "/sections/loan_details", json={"payload": {"amount": "5000"}, "change_reason": "Review amount"}).status_code == 403
    assert client.put(base + "/sections/employment_income", json={**payload, "change_reason": "Verified corrected salary"}).status_code == 200
    assert detail()["stage"] == "Credit"
    assert connection.scalar(sa.select(sa.func.count()).select_from(tables["case_data_changes"])) == 1


def test_request_change_endpoint_sends_locked_terms_to_credit(scenario, monkeypatch):
    from contextlib import nullcontext
    from fastapi.testclient import TestClient
    from app.modules.los.tests.test_legacy_case_product_availability import isolated_case_api

    connection, tables = scenario
    api = isolated_case_api(monkeypatch)
    monkeypatch.setattr(api.stage_move, "installed", lambda _: False)

    class FixtureDatabase:
        def begin(self):
            return nullcontext(connection)

    api.app.dependency_overrides[api.actor] = lambda: 5
    monkeypatch.setattr(api, "table", lambda _, name: tables[name])
    monkeypatch.setattr(api, "database", lambda _: FixtureDatabase())
    monkeypatch.setattr(api, "case_detail", lambda *_: {"id": 900, "stage": "Post-Ops"})
    monkeypatch.setattr(service, "allocate_return", lambda *_: None)
    client = TestClient(api.app)
    result = client.post("/api/branches/1/cases/CORRECTION-900/data-change-request",
                         json={"section_code": "loan_details", "reason": "Credit needs revised terms"})
    assert result.status_code == 200, result.text
    assert result.json()["stage"] == "Credit"
    audit = connection.execute(sa.select(tables["case_data_changes"])).mappings().one()
    assert audit["action"] == "REQUEST_CHANGE"
    assert "credit" in audit["dependencies"]

@pytest.mark.parametrize("code", list(service.DATA_SECTIONS))
def test_credit_data_access_before_final_approval(code):
    record = {"stage": "Credit", "status": "Pending Review", "assignee_user_id": 5}
    for role in service.CREDIT_ROLES:
        assert service.edit_access(code, record, {role}, 6)[0]
        assert not service.edit_access(code, {**record, "credit_terms_locked": True}, {role}, 6)[0]
    assert not service.edit_access(code, record, {"POSTOPS"}, 5)[0]
    assert not service.edit_access(code, record, {"SUPER_ADMIN"}, 5)[0]


def test_credit_correction_restarts_appraisal_even_for_communication(scenario):
    connection, tables = scenario
    connection.execute(tables["credit_decisions"].update().values(decision_type="RECOMMENDATION", status="PENDING"))
    connection.execute(tables["los_summary"].update().values(stage="Credit", sub_stage="Credit Approval", status="Pending Review"))
    current = service.lock_case(connection, 900, "Credit")
    assert not service.credit_terms_locked(connection, 900)
    routed = service.record_change(connection, 900, current, "communication",
        {"nominee_name":"Old"}, {"nominee_name":"New"}, "Correct nominee", 6)
    assert (routed["stage"], routed["step"]) == ("Credit", "CAM (Credit Appraisal Memo)")
    assert connection.scalar(sa.select(tables["credit_decisions"].c.status)) == "SUPERSEDED"
    assert connection.scalar(sa.select(tables["credit_appraisal_draft_heads"].c.current_version)) == 3


def test_credit_new_evidence_reopens_scrutiny_and_preserves_files(scenario):
    connection, tables = scenario
    connection.execute(tables["credit_decisions"].update().values(decision_type="RECOMMENDATION", status="PENDING"))
    connection.execute(tables["los_summary"].update().values(stage="Credit", sub_stage="Credit Approval", status="Pending Review"))
    routed = service.record_change(connection, 900, service.lock_case(connection, 900, "Credit"),
        "customer_documents", {}, {"document_id": 4}, "New income evidence", 6)
    assert routed["stage"] == "Pre-Ops"
    assert connection.scalar(sa.select(tables["preops_case_state"].c.completed_steps)) == []
    assert connection.scalar(sa.select(tables["application_documents"].c.sha256).where(tables["application_documents"].c.id == 2)) == "2"*64
    assert connection.scalar(sa.select(tables["credit_decisions"].c.status)) == "SUPERSEDED"

def test_credit_edit_and_upload_http(scenario, monkeypatch, tmp_path):
    from contextlib import nullcontext
    from fastapi.testclient import TestClient
    from app.modules.los.tests.test_legacy_case_product_availability import isolated_case_api

    connection, tables = scenario
    connection.execute(tables["credit_decisions"].update().values(decision_type="RECOMMENDATION", status="PENDING"))
    connection.execute(tables["los_summary"].update().values(stage="Credit", sub_stage="Credit Approval", status="Pending Review"))
    api = isolated_case_api(monkeypatch)
    class FixtureDatabase:
        def begin(self):
            return nullcontext(connection)
        def connect(self):
            return nullcontext(connection)
    roles = [{"CREDIT_MANAGER"}]
    api.app.dependency_overrides[api.actor] = lambda: 6
    monkeypatch.setattr(api, "table", lambda _, name: tables[name])
    monkeypatch.setattr(api, "database", lambda _: FixtureDatabase())
    monkeypatch.setattr(api, "role_codes", lambda *_: roles[0])
    monkeypatch.setattr(api, "los_role_codes", lambda *_: roles[0])
    monkeypatch.setattr(api, "branch_access", lambda *_: {"code": "CREDIT_MANAGER"})
    monkeypatch.setattr(api, "los_branch_access", lambda *_: {"code": "CREDIT_MANAGER"})
    monkeypatch.setattr(service, "allocate_return", lambda *_: None)
    monkeypatch.setattr(api, "document_storage_root", lambda: tmp_path)
    monkeypatch.setattr(api, "workflow_stage_config", lambda _: {"sub_stages":["Credit Approval", "CAM (Credit Appraisal Memo)"]})
    def detail(*_):
        current = dict(connection.execute(sa.select(tables["los_summary"])).mappings().one())
        current.update(id=900, configuration={}, credit_terms_locked=False, sections={})
        return current
    monkeypatch.setattr(api, "case_detail", detail)
    client = TestClient(api.app)
    base = "/api/branches/1/cases/CORRECTION-900"
    change = {"payload":{"net_salary":"45000"}, "change_reason":"Correct salary"}
    roles[0] = {"SM"}
    assert client.put(base+"/sections/employment_income", json=change).status_code == 403
    roles[0] = {"CREDIT_MANAGER"}
    assert client.put(base+"/sections/employment_income", json={**change, "change_reason":""}).status_code == 422
    # Simulate stale browser approval flag; transaction must still reject edits.
    connection.execute(tables["credit_decisions"].update().values(decision_type="FINAL_CREDIT_APPROVAL",status="APPROVED"))
    assert client.put(base+"/sections/employment_income", json=change).status_code == 409
    connection.execute(tables["credit_decisions"].update().values(decision_type="RECOMMENDATION",status="PENDING"))
    response=client.put(base+"/sections/employment_income", json=change)
    assert response.status_code == 200, response.text
    assert detail()["sub_stage"] == "CAM (Credit Appraisal Memo)"
    fields={"stage":"Credit","sub_stage":"CAM (Credit Appraisal Memo)","category":"salary_slips"}
    def upload(data):
        return client.post(base+"/documents", data=data, files={"file":("salary.pdf",b"%PDF-1.4 test", "application/pdf")})
    assert upload(fields).status_code == 422
    assert not list(tmp_path.rglob("*.pdf"))
    result=upload({**fields,"change_reason":"Updated salary slip"})
    assert result.status_code == 201, result.text
    assert detail()["stage"] == "Pre-Ops"
    assert result.json()["review_status"] == "PENDING"
    assert len(list(tmp_path.rglob("*.pdf"))) == 1
    assert connection.scalar(sa.select(sa.func.count()).select_from(tables["case_data_changes"])) == 2


def test_preops_employment_complete_accepts_yes_and_rejects_no(scenario, monkeypatch):
    """Regression: Yes in the Financial dropdown must complete the returned case's section."""
    from contextlib import nullcontext
    from fastapi.testclient import TestClient
    from app.modules.los.tests.test_legacy_case_product_availability import isolated_case_api

    connection, tables = scenario
    connection.execute(tables["los_summary"].update().values(
        stage="Pre-Ops", sub_stage="Document Scrutiny", status="Submitted"))
    config = {"application_stage": {"mandatory_sections": ["employment_income"],
        "sections": {"employment_income": {
            "mandatory_fields": ["salary_account"], "must_be_true_fields": ["salary_account"]
        }}}}
    payroll = {"employer_name": "Test employer", "employer_type": "Private", "designation": "Manager",
        "employment_since": "2022-01-31", "employee_id": "TEST001", "employment_type": "Salaried",
        "gross_salary": "50000", "net_salary": "48000", "salary_bank_name": "Test bank",
        "salary_account": "Yes"}
    sections = tables["application_sections"]
    connection.execute(sections.insert().values(application_id=900, section_code="employment_income",
        payload=payroll, completion_status="DRAFT", updated_by=5, updated_at=datetime(2026, 12, 1)))

    class FixtureDatabase:
        def begin(self):
            return nullcontext(connection)

    api = isolated_case_api(monkeypatch)
    api.app.dependency_overrides[api.actor] = lambda: 5
    monkeypatch.setattr(api, "table", lambda _, name: tables[name])
    monkeypatch.setattr(api, "database", lambda _: FixtureDatabase())
    monkeypatch.setattr(api, "los_role_codes", lambda *_: {"PREOPS"})
    monkeypatch.setattr(api, "los_branch_access", lambda *_: {"code": "PREOPS"})
    monkeypatch.setattr(service, "allocate_return", lambda *_: None)
    monkeypatch.delenv("CUSTOMER_EDIT_TEST_OTP", raising=False)

    def detail(*_):
        current = dict(connection.execute(sa.select(tables["los_summary"])).mappings().one())
        stored = connection.scalar(sa.select(sections.c.payload).where(sections.c.section_code == "employment_income"))
        return current | {"id": 900, "configuration": config, "credit_terms_locked": True,
                          "sections": {"employment_income": stored}}

    monkeypatch.setattr(api, "case_detail", detail)
    client = TestClient(api.app)
    url = "/api/branches/1/cases/CORRECTION-900/sections/employment_income"
    for invalid in ("No", "", False, None, "unknown"):
        response = client.put(url, json={"payload": payroll | {"salary_account": invalid},
                                         "completion_status": "COMPLETE", "change_reason": "Check account"})
        assert response.status_code == 422, response.text
        assert "Salary bank account available" in response.text
        assert connection.scalar(sa.select(sections.c.completion_status)) == "DRAFT"
    response = client.put(url, json={"payload": payroll, "completion_status": "COMPLETE",
                                     "change_reason": "Complete verified data"})
    assert response.status_code == 200, response.text
    assert response.json()["completion_status"] == "COMPLETE"
    assert response.json()["payload"]["salary_account"] == "Yes"
    # Completing existing data is not a material change to approval evidence.
    assert connection.scalar(sa.select(sa.func.count()).select_from(tables["case_data_changes"])) == 0


def test_returned_preops_can_advance_verified_document_scrutiny_and_record_consent(scenario, monkeypatch):
    """A returned current step with valid completed evidence is not a dead end."""
    from contextlib import contextmanager, nullcontext
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.los.api import preops
    from app.modules.identity_org import public as identity

    connection, tables = scenario
    summary, states, docs, queries = (tables[name] for name in (
        "los_summary", "preops_case_state", "application_documents", "application_queries"))
    connection.execute(summary.update().values(stage="Pre-Ops", sub_stage="Document Scrutiny", status="Submitted"))
    connection.execute(states.update().values(completed_steps=["Document Scrutiny"],
        step_state={"Document Scrutiny": "Completed", "KYC Verification": "Needs Redo"},
        kyc_consent={}, kyc_results={}, screening={}))
    steps = ["Document Scrutiny", "KYC Verification", "Screening (dedupe, bureau, CERSAI)", "Query Clearance"]
    connection.execute(tables["workflow_master"].update().where(tables["workflow_master"].c.id == 1).values(
        configuration={"stages": [{"label": "Pre-Ops", "steps": [{"label": step} for step in steps]}]}))

    class FixtureDatabase:
        def connect(self):
            return nullcontext(connection)
        @contextmanager
        def begin(self):
            with connection.begin_nested():
                yield connection

    actor_id = [5]
    monkeypatch.setattr(preops, "database", lambda _: FixtureDatabase())
    monkeypatch.setattr(preops, "table", lambda _, name: tables[name])
    monkeypatch.setattr(preops, "los_role_codes", lambda *_: {"PREOPS"})
    monkeypatch.setattr(preops, "publish_event", lambda *_: None)
    monkeypatch.setattr(identity, "employee_brief", lambda *_: {"full_name": "Assigned officer"})

    def record(*_):
        current = dict(connection.execute(sa.select(summary)).mappings().one())
        return current | {"id": 900, "branch_id": 1, "product_code": "LAP",
                          "configuration": {"required_documents": ["PAN"]}}

    app = FastAPI()
    app.include_router(preops.create_preops_router(lambda: actor_id[0], lambda *_: [],
        lambda *_: None, record, lambda *_: pytest.fail("This is an in-stage transition"), lambda _: ""))
    client = TestClient(app)
    url = "/api/branches/1/cases/CORRECTION-900/preops"
    consent = {"consented": True, "purpose": "Identity verification", "consent_mode": "IN_PERSON", "source": "CUSTOMER"}
    complete = {"remarks": "Rechecked prior document verification"}
    assert client.post(url + "/kyc/consent", json=consent).status_code == 409
    actor_id[0] = 6
    assert client.post(url + "/document-scrutiny/complete", json=complete).status_code == 403
    actor_id[0] = 5
    connection.execute(docs.update().where(docs.c.category == "PAN").values(review_status="PENDING"))
    assert client.post(url + "/document-scrutiny/complete", json=complete).status_code == 409
    connection.execute(docs.update().where(docs.c.category == "PAN").values(review_status="VERIFIED"))

    now = datetime(2026, 12, 1)
    connection.execute(queries.insert().values(application_id=900, subject="Existing query",
        query_text="Pending verification", raised_by=5, assigned_role="PREOPS", status="OPEN",
        created_at=now, updated_at=now, due_at=now, tat_paused_at=now, tat_pause_seconds=0))
    assert client.post(url + "/document-scrutiny/complete", json=complete).status_code == 409
    connection.execute(queries.update().values(status="CLEARED"))
    response = client.post(url + "/document-scrutiny/complete", json=complete)
    assert response.status_code == 200, response.text
    assert response.json()["step"] == "KYC Verification"
    assert record()["sub_stage"] == "KYC Verification"
    assert client.post(url + "/document-scrutiny/complete", json=complete).status_code == 409
    persisted = connection.execute(sa.select(states)).mappings().one()
    assert persisted["completed_steps"] == ["Document Scrutiny"]
    assert persisted["kyc_consent"] == {}
    assert connection.scalar(sa.select(sa.func.count()).select_from(tables["stage_history"])) == 1

    # Stale KYC completion on a returned step must permit obtaining real missing consent.
    connection.execute(states.update().values(
        completed_steps=["Document Scrutiny", "KYC Verification"],
        step_state={"Document Scrutiny": "Completed", "KYC Verification": "Completed"}))
    actor_id[0] = 6
    assert client.post(url + "/kyc/consent", json=consent).status_code == 403
    actor_id[0] = 5
    assert client.post(url + "/kyc/consent", json={**consent, "consented": False}).status_code == 422
    response = client.post(url + "/kyc/consent", json=consent)
    assert response.status_code == 200, response.text
    assert response.json()["consented_by_user_id"] == 5
    assert connection.scalar(sa.select(states.c.kyc_consent))["source"] == "CUSTOMER"
    assert client.post(url + "/kyc-verification/complete", json=complete).status_code == 409
