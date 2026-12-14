"""Route-level CAM regression tests using the real FastAPI handlers and SQLite."""
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import (Column, DateTime, Integer, JSON, LargeBinary, MetaData,
                        String, Table, create_engine)
from sqlalchemy.pool import StaticPool

from app.modules.los.api import credit_workflow as cam_api
from app.modules.los.services.credit_rules import cam_draft_version


def _test_api(monkeypatch, eligibility_pass=True):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    schemas = {
        ("los", "application_details"): [Column("id", Integer, primary_key=True), Column("branch_id", Integer), Column("application_number", String)],
        ("los", "loan_requirement"): [Column("application_id", Integer), Column("product_version_id", Integer), Column("requested_amount", String), Column("tenure_months", Integer), Column("sub_product_code", String)],
        ("los", "los_summary"): [Column("application_id", Integer), Column("stage", String), Column("sub_stage", String), Column("status", String), Column("stage_entered_at", DateTime), Column("created_at", DateTime)],
        ("los", "product_versions"): [Column("id", Integer, primary_key=True), Column("product_code", String), Column("sub_product_code", String), Column("product_name", String)],
        ("los", "credit_workflow_state"): [Column("application_id", Integer, primary_key=True), Column("assigned_analyst_id", Integer), Column("step_state", JSON), Column("priority", String), Column("tat_started_at", DateTime), Column("tat_due_at", DateTime), Column("tat_paused_at", DateTime), Column("updated_at", DateTime)],
        ("los", "application_sections"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("section_code", String), Column("payload", JSON)],
        ("los", "credit_appraisal_drafts"): [Column("application_id", Integer, primary_key=True), Column("payload", JSON), Column("completed_tabs", JSON), Column("updated_by", Integer), Column("updated_at", DateTime)],
        ("los", "credit_appraisals"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("version", Integer), Column("original_values", JSON), Column("assessed_values", JSON), Column("bank_analysis", JSON), Column("bureau_summary", JSON), Column("eligibility", JSON), Column("recommendation", JSON), Column("credit_memo", JSON), Column("comments", JSON), Column("status", String), Column("created_by", Integer), Column("created_at", DateTime), Column("memo_pdf", LargeBinary), Column("memo_pdf_sha256", String)],
        ("los", "credit_deviations"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("appraisal_id", Integer), Column("rule_code", String), Column("deviation_type", String), Column("actual_value", JSON), Column("policy_value", JSON), Column("reason_code", String), Column("mitigant", String), Column("approver_role", String), Column("status", String), Column("maker_id", Integer), Column("checker_id", Integer), Column("checker_comment", String), Column("created_at", DateTime), Column("updated_at", DateTime)],
        ("los", "stage_history"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("actor_id", Integer), Column("from_stage", String), Column("to_stage", String), Column("from_sub_stage", String), Column("to_sub_stage", String), Column("from_status", String), Column("to_status", String), Column("remarks", String), Column("elapsed_seconds", Integer), Column("created_at", DateTime)],
        ("los", "workflow_master"): [Column("id", Integer, primary_key=True), Column("configuration", JSON)],
    }
    names = [
        "credit_assignments", "credit_conditions", "credit_decisions", "loan_numbers",
        "loan_number_counters", "credit_approval_chain", "credit_approval_delegations", "application_queries",
    ]
    for name in names:
        schemas[("los", name)] = [Column("id", Integer, primary_key=True)]
    for (service, name), columns in schemas.items():
        Table(name, metadata, *columns)
    tables = {key: metadata.tables[key[1]] for key in schemas}
    # Router construction reflects every declared table; unused tables need only an id.
    for name in ("applications", "requirements", "summary", "products", "sections", "assignments",
                 "state", "appraisals", "deviations", "conditions", "decisions", "loan_numbers",
                 "loan_number_counters", "approval_chain", "approval_delegations", "appraisal_drafts",
                 "history", "queries"):
        key = ("los", {"applications":"application_details", "requirements":"loan_requirement",
            "summary":"los_summary", "products":"product_versions", "sections":"application_sections",
            "assignments":"credit_assignments", "state":"credit_workflow_state", "appraisals":"credit_appraisals",
            "deviations":"credit_deviations", "conditions":"credit_conditions", "decisions":"credit_decisions",
            "loan_numbers":"loan_numbers", "loan_number_counters":"loan_number_counters",
            "approval_chain":"credit_approval_chain", "approval_delegations":"credit_approval_delegations",
            "appraisal_drafts":"credit_appraisal_drafts", "history":"stage_history", "queries":"application_queries"}[name])
        tables[key]

    metadata.create_all(engine)
    product = {
        "amount_min": "10000", "amount_max": "500000", "tenure_min": 6, "tenure_max": 60,
        "rate_min_pa": "20", "rate_max_pa": "30", "configuration": {"rate_min_pa": "20", "rate_max_pa": "30"},
        "policies": {"foir_max_pct": 60, "credit_rate_bands": {"bands": [{"min_amount": 0,
            "max_amount": 500000, "min_score": 300, "max_score": 900,
            "annual_rate_pct": 24, "rate_min_pa": 20, "rate_max_pa": 30}]},
            "credit_deviation_approval_matrix": {"rules": [{"role": "CREDIT_MANAGER",
                "deviation_type": "FOIR", "max_amount": 500000, "max_count": 10}]}}}
    fees = {"is_draft": False, "net_disbursal": "290000", "total_fees": "10000", "charges": [], "apr_pct": "25", "policy_versions": {"fees": "F1"}}
    schedule = {"is_draft": False, "emi": "15800", "apr_pct": "25", "policy_versions": {"schedule": "S1"}}
    passed_rule = {"rule_code": "FOIR", "label": "FOIR", "actual_value": "70" if not eligibility_pass else "40",
        "threshold": "60", "passed": eligibility_pass, "policy_key": "foir_max_pct"}
    monkeypatch.setattr(cam_api, "table", lambda service, name: tables[(service, name)])
    monkeypatch.setattr(cam_api, "database", lambda _service: engine)
    monkeypatch.setattr(cam_api, "role_codes", lambda *_args: {"CREDIT_ANALYST"})
    monkeypatch.setattr(cam_api, "branch_access", lambda *_args: None)
    monkeypatch.setattr(cam_api, "get_application_product", lambda *_args: product)
    monkeypatch.setattr(cam_api, "calculate_fee_breakup", lambda *_args, **_kwargs: fees)
    monkeypatch.setattr(cam_api, "calculate_schedule", lambda *_args, **_kwargs: schedule)
    monkeypatch.setattr(cam_api, "check_eligibility", lambda *_args, **_kwargs: {
        "is_draft": False, "eligible": eligibility_pass, "rules": [passed_rule], "policy_versions": {"policy": "P1"}})
    monkeypatch.setattr(cam_api, "analyze_bureau", lambda *_args: {"score": 700, "active_loans": [], "active_loan_count": 0})
    monkeypatch.setattr(cam_api, "analyze_bank_statement", lambda *_args: {"average_balance": "10000", "salary_credit_count": 3,
        "salary_credit_average": "60000", "salary_credit_months": 3, "bounce_count": 0, "emi_ecs_total": "0"})
    monkeypatch.setattr(cam_api, "employee_brief", lambda *_args: {"full_name": "Credit Analyst One"})
    monkeypatch.setattr(cam_api, "branch_employees_by_roles", lambda *_args: [{"id": 7,
        "employee_code": "CREDITANL001", "full_name": "Credit Analyst One", "role_code": "CREDIT_ANALYST"}])
    monkeypatch.setattr(cam_api, "workflow_credit_settings", lambda *_args: {"enabled": True, "rate_bands_policy_key": "credit_rate_bands"})
    monkeypatch.setattr(cam_api, "get_reason_code", lambda *_args: {"code": "EXCEPTION", "label": "Approved exception"})
    monkeypatch.setattr(cam_api, "deviation_authority", lambda *_args: {"role": "CREDIT_MANAGER"})
    monkeypatch.setattr(cam_api, "make_event", lambda **_kwargs: None)
    monkeypatch.setattr(cam_api, "publish_event", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(cam_api, "event_bus", SimpleNamespace(publish=lambda *_args, **_kwargs: None))

    with engine.begin() as connection:
        connection.execute(tables[("los", "application_details")].insert().values(
            id=8, branch_id=1, application_number="APP-CAM-DEMO-FOIR-001"))
        connection.execute(tables[("los", "loan_requirement")].insert().values(
            application_id=8, product_version_id=1, requested_amount="300000", tenure_months=24,
            sub_product_code="STANDARD"))
        connection.execute(tables[("los", "los_summary")].insert().values(application_id=8,
            stage="Credit", sub_stage="Credit Appraisal", status="Assigned",
            stage_entered_at=datetime.now(timezone.utc).replace(tzinfo=None), created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        connection.execute(tables[("los", "product_versions")].insert().values(
            id=1, product_code="PERSONAL_EMPLOYEE", sub_product_code="STANDARD", product_name="Personal / Employee Loan"))
        connection.execute(tables[("los", "credit_workflow_state")].insert().values(
            application_id=8, assigned_analyst_id=7, step_state={}, priority="NORMAL", updated_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        connection.execute(tables[("los", "application_sections")].insert().values(application_id=8,
            section_code="employment_income", payload={"net_salary": 60000, "other_income": 0,
                "existing_emis": 5000, "employer_type": "Salaried", "employment_months": 36}))
        connection.execute(tables[("los", "application_sections")].insert().values(application_id=8,
            section_code="borrower", payload={"full_name": "Demo Applicant", "date_of_birth": "1990-01-01"}))
        connection.execute(tables[("los", "application_sections")].insert().values(application_id=8,
            section_code="bureau", payload={"summary": {"score": 700, "active_loans": []}}))
    app = FastAPI()
    app.include_router(cam_api.create_credit_workflow_router(lambda: 7))
    return TestClient(app), tables, fees, schedule


@pytest.mark.parametrize("eligibility_pass", [True, False], ids=["clean-case", "foir-fail-case"])
def test_cam_real_routes_preview_save_each_tab_submit_and_download_pdf(monkeypatch, eligibility_pass):
    client, tables, fees, schedule = _test_api(monkeypatch, eligibility_pass=eligibility_pass)
    terms = client.post("/api/los/credit/cases/8/appraisal/terms-preview",
        json={"amount": 300000, "tenure_months": 24, "annual_rate_pct": 24})
    assert terms.status_code == 200, terms.text
    assert terms.json()["emi"] == schedule["emi"]
    assert terms.json()["fees"]["net_disbursal"] == fees["net_disbursal"]

    tabs = [
        ("applicant", {"analyst_remarks": "Reviewed applicant and residence"}),
        ("income", {"assessed_values": {"monthly_salary": 60000, "other_income": 0,
            "declared_obligations": 5000, "employment_type": "Salaried", "months_with_current_employer": 36}}),
        ("bureau", {"reviewed": True}),
        ("bank_analysis", {"average_balance": 10000, "salary_credit_count": 3,
            "salary_credit_average": 60000, "bounce_count": 0, "emi_debits": 0}),
    ]
    for code, values in tabs:
        response = client.post("/api/los/credit/cases/8/appraisal/draft", json={"tab_code": code, "values": values})
        assert response.status_code == 200, f"{code}: {response.text}"
        assert code in response.json()["completed_tabs"]
        assert len(response.json()["draft_version"]) == 64

    eligibility = client.post("/api/los/credit/cases/8/appraisal/eligibility-preview", json={
        "proposal": {"amount": 300000, "tenure_months": 24, "annual_rate_pct": 24},
        "assessed_values": {"monthly_salary": 60000, "other_income": 0, "declared_obligations": 5000},
        "manual_bank_summary": {"emi_debits": 0}, "bureau_summary": {"score": 700, "active_loans": []}})
    assert eligibility.status_code == 200, eligibility.text
    assert eligibility.json()["rules"][0]["passed"] is eligibility_pass
    deviation_values = [] if eligibility_pass else [{"rule_code": "FOIR", "deviation_type": "FOIR",
        "actual_value": "70", "policy_value": "60", "reason_code": "EXCEPTION",
        "mitigant": "Verified stable income and repayment history"}]
    saved_eligibility = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "eligibility", "values": {"preview": eligibility.json(), "deviations": deviation_values}})
    assert saved_eligibility.status_code == 200, saved_eligibility.text
    assert "eligibility" in saved_eligibility.json()["completed_tabs"]

    quote = terms.json()
    proposed = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "proposed_terms", "values": {"terms": {"amount": 300000,
            "tenure_months": 24, "annual_rate_pct": 24}, "quote": quote}})
    assert proposed.status_code == 200, proposed.text
    assert "eligibility" not in proposed.json()["completed_tabs"]

    refreshed = client.post("/api/los/credit/cases/8/appraisal/eligibility-preview", json={
        "proposal": {"amount": 300000, "tenure_months": 24, "annual_rate_pct": 24},
        "assessed_values": {"monthly_salary": 60000, "other_income": 0, "declared_obligations": 5000},
        "manual_bank_summary": {"emi_debits": 0}, "bureau_summary": {"score": 700, "active_loans": []}})
    assert refreshed.status_code == 200, refreshed.text
    saved_refreshed = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "eligibility", "values": {"preview": refreshed.json(), "deviations": deviation_values}})
    assert saved_refreshed.status_code == 200, saved_refreshed.text
    assert {"eligibility", "proposed_terms"}.issubset(saved_refreshed.json()["completed_tabs"])

    response = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "risks", "values": {"risks": "Income variation reviewed",
            "mitigants": "Stable salary history", "strengths": ""}})
    assert response.status_code == 200, response.text
    assert "risks" in response.json()["completed_tabs"]

    submitted = client.post("/api/los/credit/cases/8/appraisal", json={
        "draft_version": response.json()["draft_version"]})
    assert submitted.status_code == 200, submitted.text
    assert {"version", "next_step", "memo_pdf_url", "memo_pdf_sha256"}.issubset(submitted.json())
    assert submitted.json()["next_step"] == ("Recommendation" if eligibility_pass else "Deviations")
    pdf = client.get("/api/los/credit/cases/8/memo.pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")


def test_cam_submit_returns_tab_and_field_for_missing_saved_value(monkeypatch):
    client, tables, _fees, _schedule = _test_api(monkeypatch, eligibility_pass=True)
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    payload = {
        "applicant": {"analyst_remarks": ""},
        "income": {"assessed_values": {"monthly_salary": 60000, "other_income": 0,
            "declared_obligations": 5000, "employment_type": "Salaried", "months_with_current_employer": 36}},
        "bureau": {"reviewed": True},
        "bank_analysis": {"average_balance": 10000, "salary_credit_count": 3,
            "salary_credit_average": 60000, "bounce_count": 0, "emi_debits": 0},
        "eligibility": {"preview": {"rules": [{"rule_code": "FOIR", "passed": True}]}, "deviations": []},
        "proposed_terms": {"terms": {"amount": 300000, "tenure_months": 24,
            "annual_rate_pct": 24}, "quote": {"emi": 15800, "fees": {"net_disbursal": 290000,
                "total_fees": 10000}}},
        "risks": {"risks": "Income stability checked", "mitigants": "Stable salary records"},
    }
    completed = ["applicant", "income", "bureau", "bank_analysis", "eligibility", "proposed_terms", "risks"]
    with cam_api.database("los").begin() as connection:
        connection.execute(tables[("los", "credit_appraisal_drafts")].insert().values(
            application_id=8, payload=payload, completed_tabs=completed, updated_by=7, updated_at=stamp))
    version = cam_draft_version(payload, completed, stamp)
    response = client.post("/api/los/credit/cases/8/appraisal", json={"draft_version": version})
    assert response.status_code == 422
    issue = response.json()["detail"]["missing_fields"][0]
    assert issue["tab"] == "Applicant"
    assert issue["field_label"] == "Analyst remarks"
    assert issue["message"] == "Applicant tab - Analyst remarks must contain at least 2 characters"
    assert "String should have at least" not in response.text
