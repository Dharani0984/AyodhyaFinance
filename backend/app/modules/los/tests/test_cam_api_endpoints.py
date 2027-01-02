"""Route-level CAM regression tests using the real FastAPI handlers and SQLite."""
from datetime import UTC, datetime, timezone
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import (Boolean, Column, Date, DateTime, Integer, JSON, LargeBinary, MetaData,
                        String, Table, create_engine, select)

from app.modules.los.api import credit_workflow as cam_api
from app.modules.los.services.credit_rules import cam_draft_version


def _test_api(monkeypatch, eligibility_pass=True, database_path=None):
    url = f"sqlite:///{database_path}" if database_path else "sqlite://"
    engine = create_engine(url, connect_args={"check_same_thread": False})
    metadata = MetaData()
    schemas = {
        ("los", "application_details"): [Column("id", Integer, primary_key=True), Column("branch_id", Integer), Column("application_number", String)],
        ("los", "loan_requirement"): [Column("application_id", Integer), Column("product_version_id", Integer), Column("requested_amount", String), Column("tenure_months", Integer), Column("sub_product_code", String)],
        ("los", "los_summary"): [Column("application_id", Integer), Column("stage", String), Column("sub_stage", String), Column("status", String), Column("stage_entered_at", DateTime), Column("created_at", DateTime), Column("assignee_user_id", Integer)],
        ("los", "product_versions"): [Column("id", Integer, primary_key=True), Column("product_code", String), Column("sub_product_code", String), Column("product_name", String)],
        ("los", "credit_workflow_state"): [Column("application_id", Integer, primary_key=True), Column("assigned_analyst_id", Integer), Column("step_state", JSON), Column("priority", String), Column("tat_started_at", DateTime), Column("tat_due_at", DateTime), Column("tat_paused_at", DateTime), Column("decision_locked_at", DateTime), Column("tat_breached", Boolean), Column("updated_at", DateTime)],
        ("los", "application_sections"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("section_code", String), Column("payload", JSON)],
        ("los", "credit_appraisal_drafts"): [Column("application_id", Integer, primary_key=True), Column("payload", JSON), Column("completed_tabs", JSON), Column("updated_by", Integer), Column("updated_at", DateTime)],
        ("los", "credit_appraisal_draft_heads"): [Column("application_id", Integer, primary_key=True), Column("current_version", Integer), Column("status", String), Column("updated_at", DateTime), Column("updated_by", Integer), Column("reopen_reason", String)],
        ("los", "credit_appraisal_tab_drafts"): [Column("application_id", Integer, primary_key=True), Column("cam_version", Integer, primary_key=True), Column("tab_code", String, primary_key=True), Column("payload", JSON), Column("is_complete", Boolean), Column("updated_by", Integer), Column("updated_at", DateTime)],
        ("los", "credit_appraisals"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("version", Integer), Column("original_values", JSON), Column("assessed_values", JSON), Column("bank_analysis", JSON), Column("bureau_summary", JSON), Column("eligibility", JSON), Column("recommendation", JSON), Column("credit_memo", JSON), Column("comments", JSON), Column("status", String), Column("created_by", Integer), Column("created_at", DateTime), Column("memo_pdf", LargeBinary), Column("memo_pdf_sha256", String)],
        ("los", "credit_deviations"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("appraisal_id", Integer), Column("rule_code", String), Column("deviation_type", String), Column("actual_value", JSON), Column("policy_value", JSON), Column("reason_code", String), Column("mitigant", String), Column("approver_role", String), Column("status", String), Column("maker_id", Integer), Column("checker_id", Integer), Column("checker_comment", String), Column("created_at", DateTime), Column("updated_at", DateTime)],
        ("los", "stage_history"): [Column("id", Integer, primary_key=True), Column("application_id", Integer), Column("actor_id", Integer), Column("from_stage", String), Column("to_stage", String), Column("from_sub_stage", String), Column("to_sub_stage", String), Column("from_status", String), Column("to_status", String), Column("remarks", String), Column("elapsed_seconds", Integer), Column("created_at", DateTime)],
        ("los", "workflow_master"): [Column("id", Integer, primary_key=True), Column("configuration", JSON)],
        ("los", "policy_master"): [Column("id", Integer, primary_key=True), Column("product_code", String),
            Column("policy_key", String), Column("version", Integer), Column("policy_value", JSON),
            Column("description", String), Column("status", String), Column("effective_from", Date),
            Column("effective_to", Date), Column("change_reason", String), Column("created_by", Integer),
            Column("approved_by", Integer), Column("created_at", DateTime), Column("approved_at", DateTime)],
    }
    schemas[("los", "preops_case_state")] = [Column("application_id", Integer, primary_key=True), Column("screening", JSON)]
    schemas[("los", "credit_assignments")] = [Column("id", Integer, primary_key=True), Column("application_id", Integer),
        Column("analyst_id", Integer), Column("released_at", DateTime), Column("assigned_by", Integer),
        Column("allocation_type", String), Column("reason", String), Column("workload_snapshot", JSON),
        Column("assigned_at", DateTime)]
    schemas[("los", "allocation_assignments")] = [Column("id", Integer, primary_key=True), Column("application_id", Integer),
        Column("stage_code", String), Column("status", String), Column("team_id", Integer), Column("assigned_user_id", Integer)]
    schemas[("los", "credit_conditions")] = [Column("id", Integer, primary_key=True), Column("application_id", Integer),
        Column("condition_type", String), Column("description", String), Column("owner_role", String),
        Column("due_stage", String), Column("status", String), Column("source_template_code", String),
        Column("created_by", Integer), Column("created_at", DateTime)]
    schemas[("los", "allocation_stage_events")] = [Column("id", Integer, primary_key=True),
        Column("event_key", String, unique=True), Column("application_id", Integer), Column("stage_code", String),
        Column("source_stage", String), Column("created_at", DateTime), Column("result", String), Column("details", JSON)]
    schemas[("los", "loan_numbers")] = [Column("id", Integer, primary_key=True), Column("application_id", Integer)]
    schemas[("los", "loan_number_counters")] = [Column("id", Integer, primary_key=True)]
    schemas[("los", "credit_approval_chain")] = [Column("id", Integer, primary_key=True), Column("application_id", Integer),
        Column("chain_version", Integer), Column("level_order", Integer), Column("status", String),
        Column("assigned_to", Integer), Column("decided_by", Integer), Column("role_code", String),
        Column("started_at", DateTime), Column("decided_at", DateTime), Column("decision", String),
        Column("remarks", String), Column("details", JSON)]
    schemas[("los", "credit_approval_delegations")] = [Column("id", Integer, primary_key=True)]
    schemas[("los", "application_queries")] = [Column("id", Integer, primary_key=True),
        Column("application_id", Integer), Column("status", String)]
    schemas[("los", "credit_decisions")] = [Column("id", Integer, primary_key=True),
        Column("application_id", Integer), Column("decision_type", String), Column("decision", String),
        Column("payload", JSON), Column("status", String), Column("version", Integer),
        Column("maker_id", Integer), Column("reason_code", String), Column("created_at", DateTime)]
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
        "policies": {"foir_max_pct": 60, "credit_approval_authority_matrix": {"bands": [
            {"max_amount": 500000, "role": "CREDIT_MANAGER"}]},
            "credit_rate_bands": {"bands": [{"min_amount": 0,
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
    monkeypatch.setattr(cam_api, "los_role_codes", lambda *_args: {"CREDIT_ANALYST"})
    monkeypatch.setattr(cam_api, "branch_access", lambda *_args: None)
    monkeypatch.setattr(cam_api, "los_branch_access", lambda *_args: None)
    monkeypatch.setattr(cam_api, "get_application_product", lambda *_args: product)
    monkeypatch.setattr(cam_api, "reconcile_policy_snapshots", lambda: {
        "source_rows": 0, "inserted": 0, "updated": 0})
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
    return TestClient(app), tables, fees, schedule, engine


@pytest.mark.parametrize("eligibility_pass,referral", [(True, False), (False, False), (True, True)],
    ids=["clean-case", "foir-fail-case", "preops-referral"])
def test_cam_real_routes_preview_save_each_tab_submit_and_download_pdf(monkeypatch, tmp_path, eligibility_pass, referral):
    database_path = tmp_path / "cam.sqlite"
    client, tables, fees, schedule, engine = _test_api(monkeypatch, eligibility_pass=eligibility_pass,
        database_path=database_path)
    if referral:
        from app.modules.los.services.credit_rules import deviation_authority

        product = cam_api.get_application_product("PERSONAL_EMPLOYEE", "STANDARD")
        product["policies"]["credit_deviation_approval_matrix"]["rules"].append({
            "role": "CREDIT_MANAGER", "deviation_type": "BUREAU", "max_amount": 500000, "max_count": 10})
        monkeypatch.setattr(cam_api, "deviation_authority", deviation_authority)
        with engine.begin() as connection:
            connection.execute(tables[("los", "preops_case_state")].insert().values(
                application_id=8, screening={"credit_handoff": "CAM_REFERRAL", "bureau": {"policy_decision": "REFER"}}))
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
    version = None
    for code, values in tabs:
        response = client.post("/api/los/credit/cases/8/appraisal/draft", json={
            "tab_code": code, "values": values, "draft_version": version})
        assert response.status_code == 200, f"{code}: {response.text}"
        assert code in response.json()["completed_tabs"]
        assert len(response.json()["draft_version"].split(":", 1)[1]) == 64
        version = response.json()["draft_version"]

    eligibility = client.post("/api/los/credit/cases/8/appraisal/eligibility-preview", json={
        "proposal": {"amount": 300000, "tenure_months": 24, "annual_rate_pct": 24},
        "assessed_values": {"monthly_salary": 60000, "other_income": 0, "declared_obligations": 5000},
        "manual_bank_summary": {"emi_debits": 0}, "bureau_summary": {"score": 700, "active_loans": []},
        "draft_version": version})
    assert eligibility.status_code == 200, eligibility.text
    assert eligibility.json()["rules"][0]["passed"] is eligibility_pass
    version = eligibility.json()["draft_version"]
    deviation_values = [] if eligibility_pass else [{"rule_code": "FOIR", "deviation_type": "FOIR",
        "actual_value": "70", "policy_value": "60", "reason_code": "EXCEPTION",
        "mitigant": "Verified stable income and repayment history"}]
    if referral:
        assert eligibility.json()["eligible"] is False
        assert eligibility.json()["rules"][-1] == {
            "rule_code": "PREOPS_BUREAU_REFERRAL", "label": "Pre-Ops bureau referral",
            "actual_value": "REFER", "threshold": "PASS", "passed": False, "required_deviation_type": "BUREAU"}
        deviation_values = [{"rule_code": "PREOPS_BUREAU_REFERRAL", "deviation_type": "BUREAU",
            "actual_value": "REFER", "policy_value": "PASS", "reason_code": "EXCEPTION",
            "mitigant": "Synthetic independently reviewed referral"}]
    saved_eligibility = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "eligibility", "values": {"preview": eligibility.json(), "deviations": deviation_values},
        "draft_version": version})
    assert saved_eligibility.status_code == 200, saved_eligibility.text
    assert "eligibility" in saved_eligibility.json()["completed_tabs"]

    quote = terms.json()
    version = saved_eligibility.json()["draft_version"]
    proposed = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "proposed_terms", "values": {"terms": {"amount": 300000,
            "tenure_months": 24, "annual_rate_pct": 24}, "quote": quote}, "draft_version": version})
    assert proposed.status_code == 200, proposed.text
    assert "eligibility" not in proposed.json()["completed_tabs"]
    version = proposed.json()["draft_version"]

    refreshed = client.post("/api/los/credit/cases/8/appraisal/eligibility-preview", json={
        "proposal": {"amount": 300000, "tenure_months": 24, "annual_rate_pct": 24},
        "assessed_values": {"monthly_salary": 60000, "other_income": 0, "declared_obligations": 5000},
        "manual_bank_summary": {"emi_debits": 0}, "bureau_summary": {"score": 700, "active_loans": []},
        "draft_version": version})
    assert refreshed.status_code == 200, refreshed.text
    version = refreshed.json()["draft_version"]
    saved_refreshed = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "eligibility", "values": {"preview": refreshed.json(), "deviations": deviation_values},
        "draft_version": version})
    assert saved_refreshed.status_code == 200, saved_refreshed.text
    assert {"eligibility", "proposed_terms"}.issubset(saved_refreshed.json()["completed_tabs"])

    response = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "risks", "values": {"risks": "Income variation reviewed",
            "mitigants": "Stable salary history", "strengths": ""},
        "draft_version": saved_refreshed.json()["draft_version"]})
    assert response.status_code == 200, response.text
    assert "risks" in response.json()["completed_tabs"]
    saved_version = response.json()["draft_version"]
    expected_payload = response.json()["payload"]
    expected_completed = response.json()["completed_tabs"]

    rejected_submit = client.post("/api/los/credit/cases/8/appraisal", json={
        "draft_version": "stale-version"})
    assert rejected_submit.status_code == 409
    after_rejected_submit = client.get("/api/los/credit/cases/8/appraisal/draft").json()
    assert after_rejected_submit["payload"] == expected_payload
    assert after_rejected_submit["completed_tabs"] == expected_completed
    assert after_rejected_submit["draft_version"] == saved_version

    # A page reload and a fresh application/router process must read the exact
    # persisted values and status from the database-backed endpoint.
    reloaded = client.get("/api/los/credit/cases/8/appraisal/draft")
    assert reloaded.status_code == 200, reloaded.text
    assert reloaded.json()["payload"] == expected_payload
    assert reloaded.json()["completed_tabs"] == expected_completed
    client.close()
    engine.dispose()
    restarted_engine = create_engine(f"sqlite:///{database_path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(cam_api, "database", lambda _service: restarted_engine)
    restarted_app = FastAPI()
    restarted_app.include_router(cam_api.create_credit_workflow_router(lambda: 7))
    client = TestClient(restarted_app)
    restarted = client.get("/api/los/credit/cases/8/appraisal/draft")
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["payload"] == expected_payload
    assert restarted.json()["completed_tabs"] == expected_completed
    assert restarted.json()["draft_version"] == saved_version

    if referral:
        # A client cannot substitute a cheaper unrelated approval type.
        wrong = client.post("/api/los/credit/cases/8/appraisal/draft", json={
            "tab_code": "eligibility", "values": {"preview": refreshed.json(),
            "deviations": [dict(deviation_values[0], deviation_type="FOIR")]}, "draft_version": saved_version})
        assert wrong.status_code == 200, wrong.text
        denied = client.post("/api/los/credit/cases/8/appraisal", json={"draft_version": wrong.json()["draft_version"]})
        assert denied.status_code == 422 and "requires BUREAU" in denied.text
        corrected = client.post("/api/los/credit/cases/8/appraisal/draft", json={
            "tab_code": "eligibility", "values": expected_payload["eligibility"],
            "draft_version": wrong.json()["draft_version"]})
        assert corrected.status_code == 200, corrected.text
        saved_version = corrected.json()["draft_version"]
        # No current approved BUREAU route means no CAM submission.
        rules = product["policies"]["credit_deviation_approval_matrix"]["rules"]
        configured = rules.pop()
        unavailable = client.post("/api/los/credit/cases/8/appraisal", json={"draft_version": saved_version})
        assert unavailable.status_code == 409 and "matrix" in unavailable.text
        rules.append(configured)
    submitted = client.post("/api/los/credit/cases/8/appraisal", json={
        "draft_version": saved_version})
    assert submitted.status_code == 200, submitted.text
    assert {"version", "next_step", "memo_pdf_url", "memo_pdf_sha256"}.issubset(submitted.json())
    assert submitted.json()["next_step"] == ("Recommendation" if eligibility_pass and not referral else "Deviations")
    pdf = client.get("/api/los/credit/cases/8/memo.pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")

    if referral:
        # Even an otherwise eligible case must record a separate approval.
        devs = tables[("los", "credit_deviations")]
        with restarted_engine.connect() as connection:
            referral_row = connection.execute(select(devs)).mappings().one()
        assert referral_row["rule_code"] == "PREOPS_BUREAU_REFERRAL"
        assert referral_row["deviation_type"] == "BUREAU"
        assert referral_row["status"] == "PENDING"
        assert client.post("/api/los/credit/cases/8/deviations/complete").status_code == 409
        decision_url = f"/api/los/credit/cases/8/deviations/{referral_row['id']}/decision"
        assert client.post(decision_url, json={"decision": "APPROVE", "comment": "Maker cannot approve"}).status_code == 403
    # A manager creates a new draft generation from the submitted version; no
    # previously saved values or done states are reset.
    monkeypatch.setattr(cam_api, "role_codes", lambda *_args: {"CREDIT_MANAGER"})
    monkeypatch.setattr(cam_api, "los_role_codes", lambda *_args: {"CREDIT_MANAGER"})
    manager_app = FastAPI()
    manager_app.include_router(cam_api.create_credit_workflow_router(lambda: 8))
    manager = TestClient(manager_app)
    if referral:
        approved = manager.post(decision_url, json={"decision": "APPROVE", "comment": "Independent synthetic review"})
        assert approved.status_code == 200, approved.text
        assert approved.json()["next_step"] == "Recommendation"
        with restarted_engine.connect() as connection:
            saved = connection.execute(select(devs)).mappings().one()
        assert saved["checker_id"] == 8 and saved["maker_id"] == 7
    reopened = manager.post("/api/los/credit/cases/8/appraisal/reopen", json={"reason": "Correct CAM assessment"})
    assert reopened.status_code == 200, reopened.text
    next_draft = manager.get("/api/los/credit/cases/8/appraisal/draft")
    assert next_draft.status_code == 200, next_draft.text
    assert next_draft.json()["cam_version"] == 2, next_draft.json()
    assert {key: next_draft.json()["payload"][key] for key in expected_payload} == expected_payload
    assert next_draft.json()["completed_tabs"] == expected_completed


def test_cam_case_returns_deviation_types_from_draft_only_for_development(monkeypatch, tmp_path):
    from datetime import date

    client, tables, _, _, engine = _test_api(monkeypatch, database_path=tmp_path / "cam-dropdown.sqlite")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setattr(cam_api, "list_workflow_templates", lambda *_args: [])
    matrix = {"rules": [
        {"deviation_type": "BUREAU", "max_amount": 300000, "max_count": 3, "role": "CREDIT_MANAGER"},
        {"deviation_type": "FOIR", "max_amount": 1000000, "max_count": 5, "role": "REGIONAL_CREDIT"},
    ]}
    with engine.begin() as connection:
        connection.execute(tables[("los", "policy_master")].insert().values(
            product_code="PERSONAL_EMPLOYEE", policy_key="credit_deviation_approval_matrix",
            version=1, policy_value=matrix, description="Local draft options",
            status="DRAFT_PENDING_APPROVAL", effective_from=date.today(), effective_to=None,
            change_reason="Test-only sample", created_by=None, approved_by=None,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None), approved_at=None))

    response = client.get("/api/los/credit/cases/8")
    assert response.status_code == 200, response.text
    assert response.json()["deviation_types"] == ["BUREAU", "FOIR"]
    assert response.json()["deviation_types_source"] == "DEVELOPMENT_SAMPLE_PENDING_APPROVAL"

    monkeypatch.setenv("ENVIRONMENT", "production")
    production_response = client.get("/api/los/credit/cases/8")
    assert production_response.status_code == 200, production_response.text
    assert production_response.json()["deviation_types"] == ["FOIR"]
    assert production_response.json()["deviation_types_source"] == "APPROVED"


def test_cam_eligibility_refreshes_approved_policy_snapshot_before_resolving(monkeypatch, tmp_path):
    client, _tables, _fees, _schedule, _engine = _test_api(monkeypatch,
        database_path=tmp_path / "cam-policy-refresh.sqlite")
    calls = []
    monkeypatch.setattr(cam_api, "reconcile_policy_snapshots", lambda: calls.append("refresh") or {
        "source_rows": 1, "inserted": 0, "updated": 1})
    response = client.post("/api/los/credit/cases/8/appraisal/eligibility-preview", json={
        "proposal": {"amount": 300000, "tenure_months": 24, "annual_rate_pct": 24},
        "assessed_values": {"monthly_salary": 60000, "other_income": 0,
            "declared_obligations": 5000, "employment_type": "Salaried",
            "months_with_current_employer": 36},
        "manual_bank_summary": {"emi_debits": 0}, "bureau_summary": {"score": 700, "active_loans": []},
    })
    assert response.status_code == 200, response.text
    assert calls == ["refresh"]


def test_credit_options_api_returns_readable_active_deviation_reasons(monkeypatch, tmp_path):
    client, _tables, _, _, _engine = _test_api(monkeypatch, database_path=tmp_path / "cam-options.sqlite")
    reasons = [{"code": "INCOME_STABILITY", "text": "Income stability supported by verified records", "status": "ACTIVE"}]
    monkeypatch.setattr(cam_api, "list_reason_codes", lambda reason_type, stage: reasons
        if (reason_type, stage) == ("DEVIATION", "Credit") else [])
    response = client.get("/api/los/credit/options")
    assert response.status_code == 200, response.text
    assert response.json()["deviation_reasons"] == reasons
def test_cam_tab_saves_reject_stale_writer_and_failed_submit_keeps_saved_values(monkeypatch, tmp_path):
    client, tables, _fees, _schedule, _engine = _test_api(monkeypatch, eligibility_pass=True,
        database_path=tmp_path / "cam-stale.sqlite")
    first = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "applicant", "values": {"analyst_remarks": "Saved applicant notes"},
        "mark_complete": False})
    assert first.status_code == 200, first.text
    stale_version = first.json()["draft_version"]
    latest = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "risks", "values": {"risks": "Saved risk notes", "mitigants": "Saved mitigant notes"},
        "draft_version": stale_version, "mark_complete": False})
    assert latest.status_code == 200, latest.text
    overwritten = client.post("/api/los/credit/cases/8/appraisal/draft", json={
        "tab_code": "applicant", "values": {"analyst_remarks": "Other user's stale edit"},
        "draft_version": stale_version, "mark_complete": False})
    assert overwritten.status_code == 409
    before = client.get("/api/los/credit/cases/8/appraisal/draft").json()
    failed = client.post("/api/los/credit/cases/8/appraisal", json={
        "draft_version": latest.json()["draft_version"]})
    assert failed.status_code == 422
    after = client.get("/api/los/credit/cases/8/appraisal/draft").json()
    assert after["payload"] == before["payload"]
    assert after["completed_tabs"] == before["completed_tabs"]
    assert after["payload"]["applicant"]["analyst_remarks"] == "Saved applicant notes"
    assert after["payload"]["risks"]["mitigants"] == "Saved mitigant notes"


def test_cam_submit_returns_tab_and_field_for_missing_saved_value(monkeypatch, tmp_path):
    client, tables, _fees, _schedule, _engine = _test_api(monkeypatch, eligibility_pass=True,
        database_path=tmp_path / "cam-missing.sqlite")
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
    version = f"1:{cam_draft_version(payload, completed, stamp)}"
    response = client.post("/api/los/credit/cases/8/appraisal", json={"draft_version": version})
    assert response.status_code == 422
    issue = response.json()["detail"]["missing_fields"][0]
    assert issue["tab"] == "Applicant"
    assert issue["field_label"] == "Analyst remarks"
    assert issue["message"] == "Applicant tab - Analyst remarks must contain at least 2 characters"
    assert "String should have at least" not in response.text


def test_assigned_credit_analyst_can_submit_recommendation(monkeypatch, tmp_path):
    client, tables, _fees, _schedule, engine = _test_api(
        monkeypatch, database_path=tmp_path / "credit-analyst-recommendation.sqlite")
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as connection:
        connection.execute(tables[("los", "los_summary")].update().where(
            tables[("los", "los_summary")].c.application_id == 8).values(sub_stage="Recommendation"))
        connection.execute(tables[("los", "credit_appraisals")].insert().values(
            application_id=8, version=2, recommendation={"amount": "300000", "tenure_months": 24,
                "annual_rate_pct": "24"}, status="SUBMITTED", created_by=7, created_at=stamp))
    response = client.post("/api/los/credit/cases/8/recommendation", json={
        "decision": "APPROVE", "remarks": "Stable income and acceptable repayment capacity."})

    assert response.status_code == 200, response.text
    assert response.json()["decision"] == "APPROVE"
    assert response.json()["status"] == "APPROVED"

def test_new_credit_owner_created_and_reassignment_revokes_cam_access(monkeypatch, tmp_path):
    from app.modules.los.services import allocation_service
    client, tables, _, _, engine = _test_api(monkeypatch, database_path=tmp_path/"owner.sqlite")
    monkeypatch.setattr(cam_api, "list_workflow_templates", lambda *_args: [])
    monkeypatch.setattr(allocation_service, "table", lambda service, name: tables[(service,name)])
    state = tables[("los","credit_workflow_state")]
    assignments = tables[("los","credit_assignments")]
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as connection:
        connection.execute(state.delete())
    assert client.get("/api/los/credit/cases/8").status_code == 200
    with engine.begin() as connection:
        allocation_service.sync_credit_owner(connection, 8, 7, stamp)
        allocation_service.sync_credit_owner(connection, 8, 7, stamp)
    response = client.get("/api/los/credit/cases/8")
    assert response.status_code == 200, response.text
    assert response.json()["assigned_analyst_id"] == 7
    with engine.begin() as connection:
        assert len(connection.execute(assignments.select()).all()) == 1
        allocation_service.sync_credit_owner(connection, 8, 9, stamp, actor_id=5, allocation_type="MANUAL")
    assert client.get("/api/los/credit/cases/8").status_code == 200
    assert client.get("/api/los/credit/cases/8/appraisal/draft").status_code == 200
    with engine.begin() as connection:
        allocation_service.sync_credit_owner(connection, 8, None, stamp)
        assert not connection.execute(assignments.select().where(assignments.c.released_at.is_(None))).all()
    assert client.get("/api/los/credit/cases/8").status_code == 200

def test_existing_valid_global_credit_assignment_repairs_missing_workspace_owner(monkeypatch, tmp_path):
    from app.modules.los.services import allocation_service
    from app.modules.identity_org import public as identity_public
    client, tables, _, _, engine = _test_api(monkeypatch, database_path=tmp_path/"repair.sqlite")
    monkeypatch.setattr(cam_api, "list_workflow_templates", lambda *_args: [])
    monkeypatch.setattr(allocation_service, "table", lambda service,name: tables[(service,name)])
    monkeypatch.setattr(allocation_service, "database", lambda _: engine)
    monkeypatch.setattr(allocation_service, "allocation_stage_team", lambda *args, **kwargs: {"team_id": 11})
    monkeypatch.setattr(allocation_service, "allocation_member_available", lambda *args, **kwargs: True)
    monkeypatch.setattr(identity_public, "role_codes", lambda *args: {"CREDIT_ANALYST"})
    monkeypatch.setattr(identity_public, "los_role_codes", lambda *args: {"CREDIT_ANALYST"})
    state, summary, allocation = (tables[("los",name)] for name in
        ("credit_workflow_state","los_summary","allocation_assignments"))
    with engine.begin() as connection:
        connection.execute(state.delete())
        connection.execute(summary.update().values(assignee_user_id=7))
        connection.execute(allocation.insert().values(application_id=8, stage_code="Credit",
            status="OPEN", team_id=11, assigned_user_id=9))
    assert allocation_service.reconcile_missing_credit_owners() == 0
    assert client.get("/api/los/credit/cases/8").status_code == 200
    with engine.begin() as connection:
        connection.execute(allocation.update().values(assigned_user_id=7))
    assert allocation_service.reconcile_missing_credit_owners() == 1
    assert allocation_service.reconcile_missing_credit_owners() == 0
    assert client.get("/api/los/credit/cases/8").status_code == 200

def test_deviation_manager_route_and_current_cam_blockers(monkeypatch, tmp_path):
    client, tables, _, _, engine = _test_api(monkeypatch, database_path=tmp_path/"deviation-review.sqlite")
    summary = tables[("los", "los_summary")]
    appraisals = tables[("los", "credit_appraisals")]
    deviations = tables[("los", "credit_deviations")]
    with engine.begin() as conn:
        conn.execute(summary.update().values(sub_stage="Deviations", status="Pending Review"))
        conn.execute(appraisals.insert().values(id=1, application_id=8, version=1, status="SUBMITTED", created_by=9))
        conn.execute(appraisals.insert().values(id=2, application_id=8, version=2, status="SUBMITTED", created_by=9,
            eligibility={"rules":[{"rule_code":"EMPLOYER_TENURE_MIN","passed":False}]},
            recommendation={"amount":"300000","tenure_months":24,"annual_rate_pct":"24"}))
        conn.execute(deviations.insert().values(id=1, application_id=8, appraisal_id=1, rule_code="FOIR",
            approver_role="CREDIT_MANAGER", status="REJECTED", maker_id=9))
        conn.execute(deviations.insert().values(id=2, application_id=8, appraisal_id=2,
            rule_code="EMPLOYER_TENURE_MIN", approver_role="CREDIT_MANAGER", status="PENDING", maker_id=9))
    url="/api/los/credit/cases/8/deviations"
    payload={"decision":"APPROVE","comment":"Evidence checked"}
    assert client.post(url+"/2/decision",json=payload).status_code==403
    assert client.post(url+"/complete",json={}).status_code==409
    monkeypatch.setattr(cam_api,"role_codes",lambda _, branch_id=None: {"CREDIT_MANAGER"} if branch_id is None else {"CREDIT_ANALYST"})
    monkeypatch.setattr(cam_api,"los_role_codes",lambda _, branch_id=None: {"CREDIT_MANAGER"} if branch_id is None else {"CREDIT_ANALYST"})
    assert client.post(url+"/2/decision",json=payload).status_code==403
    monkeypatch.setattr(cam_api,"role_codes",lambda *_: {"CREDIT_MANAGER"})
    monkeypatch.setattr(cam_api,"los_role_codes",lambda *_: {"CREDIT_MANAGER"})
    assert client.post(url+"/1/decision",json=payload).status_code==404
    result=client.post(url+"/2/decision",json=payload)
    assert result.status_code==200,result.text
    assert result.json()["next_step"]=="Recommendation"
    with engine.connect() as conn:
        assert conn.execute(summary.select()).mappings().one()["sub_stage"]=="Recommendation"
        assert conn.execute(deviations.select().where(deviations.c.id==1)).mappings().one()["status"]=="REJECTED"
        assert conn.execute(deviations.select().where(deviations.c.id==2)).mappings().one()["status"]=="APPROVED"
    monkeypatch.setattr(cam_api,"role_codes",lambda *_: {"CREDIT_ANALYST"})
    monkeypatch.setattr(cam_api,"los_role_codes",lambda *_: {"CREDIT_ANALYST"})
    result=client.post("/api/los/credit/cases/8/recommendation",json={"decision":"APPROVE","remarks":"All deviations approved"})
    assert result.status_code==200,result.text
    with engine.connect() as conn:
        assert conn.execute(summary.select()).mappings().one()["sub_stage"]=="Credit Approval"
        chain=conn.execute(tables[("los","credit_approval_chain")].select()).mappings().one()
        assert chain["role_code"]=="CREDIT_MANAGER" and chain["status"]=="PENDING"


def test_legacy_deviation_review_can_complete_without_blockers(monkeypatch,tmp_path):
    client,tables,_,_,engine=_test_api(monkeypatch,database_path=tmp_path/"deviation-complete.sqlite")
    with engine.begin() as conn:
        conn.execute(tables[("los","los_summary")].update().values(sub_stage="Deviation Review",status="Pending Review"))
        conn.execute(tables[("los","credit_appraisals")].insert().values(application_id=8,version=1,status="SUBMITTED",
            created_by=7,eligibility={"rules":[{"rule_code":"EMPLOYER_TENURE_MIN","passed":True}]}))
    result=client.post("/api/los/credit/cases/8/deviations/complete",json={})
    assert result.status_code==200,result.text
    assert result.json()["next_step"]=="Recommendation"


def test_conditions_review_gates_and_queues_sanction_allocation(monkeypatch, tmp_path):
    client, tables, _, _, engine = _test_api(monkeypatch, database_path=tmp_path/"presanction.sqlite")
    summary = tables[("los", "los_summary")]
    conditions = tables[("los", "credit_conditions")]
    queries = tables[("los", "application_queries")]
    workflow = tables[("los", "workflow_master")]
    events = tables[("los", "allocation_stage_events")]
    state = tables[("los", "credit_workflow_state")]
    monkeypatch.setattr(cam_api, "list_workflow_templates", lambda *_args: [])
    stamp = datetime.now(UTC).replace(tzinfo=None)
    with engine.begin() as connection:
        connection.execute(summary.update().values(stage="Pre-Sanction", sub_stage="Conditions Review",
            status="Credit approved", assignee_user_id=7))
        connection.execute(state.update().values(decision_locked_at=stamp,
            step_state={"Conditions Review": "In Progress"}))
        connection.execute(conditions.insert().values(application_id=8, description="Prior synthetic condition",
            status="OPEN"))
        connection.execute(queries.insert().values(application_id=8, status="OPEN"))
        connection.execute(workflow.insert().values(id=1, configuration={}))
    data = {"items": [{"description": "Synthetic evidence", "condition_type": "SANCTION",
        "owner_role": "SANCTION", "due_stage": "Sanction Decision"}], "remarks": "Reviewed synthetic evidence"}
    endpoint = "/api/los/credit/cases/8/conditions"
    assert client.post(endpoint, json=data).status_code == 403
    monkeypatch.setattr(cam_api, "role_codes", lambda *_args: {"PRESANCTION"})
    monkeypatch.setattr(cam_api, "los_role_codes", lambda *_args: {"PRESANCTION"})
    for status in ("OPEN", "RESPONDED", "CLEARED"):
        with engine.begin() as connection:
            connection.execute(queries.update().values(status=status))
        result = client.post(endpoint, json=data)
        assert result.status_code == 409, result.text
        assert ("queries" if status != "CLEARED" else "not configured") in result.json()["detail"]
        with engine.connect() as connection:
            assert connection.scalar(select(conditions.c.status)) == "OPEN"
            assert connection.scalar(select(summary.c.stage)) == "Pre-Sanction"
            assert connection.scalar(select(events.c.id)) is None
            assert connection.scalar(select(state.c.step_state)) == {"Conditions Review": "In Progress"}
    with engine.begin() as connection:
        connection.execute(workflow.update().values(configuration={"allowed_stage_transitions": [
            {"from": "Pre-Sanction", "to": "Sanction"}]}))
    result = client.post(endpoint, json=data)
    assert result.status_code == 200, result.text
    assert result.json()["next_step"] == "Sanction Decision"
    assert client.post(endpoint, json=data).status_code in (403, 409)
    with engine.connect() as connection:
        row = connection.execute(select(summary)).mappings().one()
        assert (row["stage"], row["sub_stage"], row["assignee_user_id"]) == ("Sanction", "Sanction Decision", None)
        assert connection.execute(select(conditions.c.status).order_by(conditions.c.id)).scalars().all() == ["SUPERSEDED", "OPEN"]
        event = connection.execute(select(events)).mappings().one()
        assert (event["stage_code"], event["source_stage"], event["result"]) == ("Sanction", "Pre-Sanction", "PENDING")
        assert event["event_key"] == f"8:Sanction:{row['stage_entered_at'].isoformat()}"
        assert connection.scalar(select(state.c.step_state)) == {"Conditions Review": "Completed"}
