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
    # Execute the real HTTP handlers in the same isolated migration-backed transaction.
    class FixtureDatabase:
        def begin(self):
            return nullcontext(connection)

    actor_id = [5]
    api.app.dependency_overrides[api.actor] = lambda: actor_id[0]
    monkeypatch.setattr(api, "table", lambda _, name: tables[name])
    monkeypatch.setattr(api, "database", lambda _: FixtureDatabase())
    monkeypatch.setattr(api, "role_codes", lambda *_: {"POSTOPS"})
    monkeypatch.setattr(api, "branch_access", lambda *_: {"code": "POSTOPS"})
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
