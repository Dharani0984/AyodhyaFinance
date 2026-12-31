"""Exercise final Pre-Ops readiness and the configured Credit destination."""
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    select,
)
from sqlalchemy.pool import StaticPool

from app.modules.los.api import preops


@pytest.mark.parametrize("decision,credit_steps,expected_status,expected_step", [
    ("PASS", ["CAM (Credit Appraisal Memo)", "Deviations"], 200, "CAM (Credit Appraisal Memo)"),
    ("REFER", ["CAM (Credit Appraisal Memo)", "Deviations"], 409, None),
    ("FAIL", ["CAM (Credit Appraisal Memo)", "Deviations"], 409, None),
    ("REFER", ["Credit Appraisal", "Deviation Review"], 200, "Deviation Review"),
])
def test_query_clearance_resolves_credit_route_before_recording_completion(
    monkeypatch, decision, credit_steps, expected_status, expected_step,
):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    meta = MetaData()
    states = Table("preops_case_state", meta, Column("application_id", Integer, primary_key=True),
        Column("kyc_consent", JSON), Column("kyc_results", JSON), Column("screening", JSON),
        Column("completed_steps", JSON), Column("step_state", JSON), Column("updated_by", Integer),
        Column("updated_at", DateTime))
    workflow = Table("workflow_master", meta, Column("id", Integer, primary_key=True), Column("configuration", JSON))
    Table("application_documents", meta, Column("id", Integer, primary_key=True), Column("application_id", Integer),
        Column("category", String), Column("review_status", String))
    Table("application_queries", meta, Column("id", Integer, primary_key=True), Column("application_id", Integer),
        Column("status", String))
    meta.create_all(engine)
    screening = {"bureau": {"policy_decision": decision}}
    prior = ["Document Scrutiny", "KYC Verification", "Screening (dedupe, bureau, CERSAI)"]
    stages = [{"label": "Pre-Ops", "steps": [{"label": label} for label in prior + ["Query Clearance"]]},
        {"label": "Credit", "steps": [{"label": label} for label in credit_steps]}]
    with engine.begin() as conn:
        conn.execute(states.insert().values(application_id=1, screening=screening, kyc_consent={},
            kyc_results={}, completed_steps=prior, step_state={"Query Clearance": "In Progress"}))
        conn.execute(workflow.insert().values(id=1, configuration={"stages": stages}))
    monkeypatch.setattr(preops, "database", lambda _: engine)
    monkeypatch.setattr(preops, "table", lambda _, name: meta.tables[name])
    record = {"id": 1, "branch_id": 1, "stage": "Pre-Ops", "status": "Submitted",
        "sub_stage": "Query Clearance", "product_code": "PERSONAL_EMPLOYEE", "stage_entered_at": datetime.now()}
    transitions = []
    app = FastAPI()
    app.include_router(preops.create_preops_router(lambda: 5, lambda *_: [{"code": "PREOPS"}],
        lambda *_: None, lambda *_: record,
        lambda *args: transitions.append(args), lambda _: credit_steps[0]))
    with TestClient(app) as client:
        result = client.post("/api/branches/1/cases/SYNTHETIC/preops/query-clearance/complete",
            json={"remarks": "Synthetic handoff verification"})
    assert result.status_code == expected_status, result.text
    with engine.connect() as conn:
        persisted = conn.execute(select(states)).mappings().one()
    assert persisted["screening"] == screening
    if expected_status == 409:
        assert "Credit policy owner" in result.json()["detail"]
        assert persisted["completed_steps"] == prior
        assert persisted["step_state"]["Query Clearance"] == "In Progress"
        assert transitions == []
    else:
        assert result.json()["step"] == expected_step
        assert persisted["completed_steps"] == prior + ["Query Clearance"]
        assert transitions[0][4:6] == ("Credit", expected_step)
