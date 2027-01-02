from datetime import datetime, timedelta, timezone
import importlib

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import Column, DateTime, Integer, JSON, MetaData, String, Table, create_engine, select
from sqlalchemy.pool import StaticPool

from app.modules.los.services.application_queries import query_adjusted_tat, query_permissions, query_target_roles
from app.modules.los.services.case_data_rework import dependencies, route_for
from app.modules.los.tests.test_legacy_case_product_availability import isolated_case_api


BASE = datetime(2026, 1, 5, 9)


def hour(amount):
    return BASE + timedelta(hours=amount)


def project(rows, now, due=8, entered=0):
    return query_adjusted_tat(hour(due), hour(entered), hour(now), rows,
        lambda start, end: (end - start).total_seconds() / 3600,
        lambda start, hours: start + timedelta(hours=hours))


def test_past_pauses_merge_reopen_and_keep_current_pause_until_clear():
    def row(status, start=None, windows=()):
        return dict(status=status, tat_paused_at=hour(start) if start is not None else None,
            tat_pause_windows=[[hour(a).isoformat(), hour(b).isoformat()] for a, b in windows])
    rows = [row("CLEARED", windows=[(1, 3), (5, 6)]), row("CLEARED", windows=[(2, 4)])]
    assert project(rows, 9)["tat_due_at"] == hour(12)
    assert project(rows, 13)["tat_breached"] is True
    current = project([*rows, row("RESPONDED", 8)], 16)
    assert current == dict(tat_due_at=None, tat_paused_by_query=True, tat_breached=False)
    overdue = project([*rows, row("REOPENED", 13)], 16)
    assert overdue["tat_breached"] and not overdue["tat_paused_by_query"]
    assert project(rows, 10, entered=5)["tat_due_at"] == hour(9)


def test_projection_uses_working_time_not_wall_clock_extension():
    friday = datetime(2026, 1, 9, 9)
    monday = datetime(2026, 1, 12, 9)
    tuesday = datetime(2026, 1, 13, 9)
    stop = friday.replace(hour=15)
    resume = monday.replace(hour=15)
    calls = []

    def remaining(start, due):
        calls.append((start, due))
        return 3

    def resume_by_working_hours(start, hours):
        assert (start, hours) == (resume, 3)
        return tuesday.replace(hour=10)

    rows = [{"status": "CLEARED", "tat_paused_at": None, "tat_pause_windows": [[stop.isoformat(), resume.isoformat()]]}]
    projection = query_adjusted_tat(monday.replace(hour=10), friday, monday.replace(hour=16), rows,
        remaining, resume_by_working_hours)
    assert projection["tat_due_at"] == tuesday.replace(hour=10)
    assert calls == [(stop, monday.replace(hour=10))]


def test_permissions_keep_legacy_preops_and_hide_closed_actions():
    query = {"assigned_role": "SM", "raised_by": 5, "status": "OPEN"}
    assert query_permissions(query, 7, {"BM"}, "Pre-Ops", "Submitted")["respond"]
    assert not query_permissions(query, 7, {"BM"}, "Post-Ops", "In Progress")["respond"]
    assert query_target_roles("CREDIT_MANAGER") == {"CREDIT_MANAGER"}
    assert "CREDIT_MANAGER" in query_target_roles("CREDIT")
    generic_credit = {"assigned_role": "CREDIT", "raised_by": 5, "status": "OPEN"}
    specific_manager = {**generic_credit, "assigned_role": "CREDIT_MANAGER"}
    assert query_permissions(generic_credit, 7, {"CREDIT_MANAGER"}, "Sanction", "In Progress")["respond"]
    assert query_permissions(generic_credit, 7, {"CREDIT_ANALYST"}, "Sanction", "In Progress")["respond"]
    assert query_permissions(specific_manager, 7, {"CREDIT_MANAGER"}, "Sanction", "In Progress")["respond"]
    assert not query_permissions(specific_manager, 7, {"CREDIT_ANALYST"}, "Sanction", "In Progress")["respond"]
    assert not query_permissions(generic_credit, 7, {"SANCTION"}, "Sanction", "In Progress")["respond"]
    assert not any(query_permissions(query, 5, {"SUPER_ADMIN"}, "Post-Ops", "Completed").values())


def test_bank_account_correction_from_sanction_routes_for_reappraisal():
    deps = dependencies("bank_accounts", ["bank_accounts"])
    assert {"cam", "credit", "fee", "documents", "mandate", "qc"} <= set(deps)
    assert route_for("bank_accounts", "Sanction", deps, request_only=True) == ("Pre-Ops", "Document Scrutiny")


def test_query_api_routes_to_branch_role_and_records_each_pause_after_0049(monkeypatch):
    api = isolated_case_api(monkeypatch)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    md = MetaData()
    queries = Table("application_queries", md, Column("id", Integer, primary_key=True),
        Column("application_id", Integer), Column("status", String), Column("assigned_role", String),
        Column("raised_by", Integer), Column("response_text", String), Column("responded_by", Integer),
        Column("tat_paused_at", DateTime), Column("tat_pause_seconds", Integer), Column("updated_at", DateTime))
    summary = Table("los_summary", md, Column("application_id", Integer, primary_key=True), Column("stage", String),
        Column("sub_stage", String), Column("status", String), Column("assignee_user_id", Integer),
        Column("stage_entered_at", DateTime))
    Table("application_stage_cases", md, Column("id", Integer, primary_key=True),
        Column("legacy_application_id", Integer), Column("sales_locked", Integer))
    md.create_all(engine)
    with engine.begin() as connection:
        connection.execute(summary.insert().values(application_id=9, stage="Post-Ops", sub_stage="Agreement Generation",
            status="In Progress", stage_entered_at=BASE, assignee_user_id=5))
        connection.execute(queries.insert().values(id=11, application_id=9, status="OPEN", assigned_role="CREDIT",
            raised_by=5, tat_paused_at=datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)-timedelta(hours=1), tat_pause_seconds=0))
        migration = importlib.import_module("services.los.alembic.versions.0049_query_pause_windows")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
    queries.append_column(Column("tat_pause_windows", JSON))
    monkeypatch.setattr(api, "database", lambda module: engine)
    monkeypatch.setattr(api, "table", lambda module, name: md.tables[name])
    monkeypatch.setattr(api, "case_detail", lambda branch, number, user: {"id": 9, "stage": "Post-Ops", "status": "In Progress"})
    monkeypatch.setattr(api, "audit_case_action", lambda *args, **kwargs: None)
    branch_roles = {5: {"POSTOPS"}, 6: {"CREDIT_MANAGER"}, 7: {"SM"}, 8: {"PREOPS"}}
    monkeypatch.setattr(api, "role_codes", lambda user, branch=None: branch_roles.get(int(user), set()) if branch == 1 else set())
    monkeypatch.setattr(api, "los_role_codes", lambda user, branch=None: branch_roles.get(int(user), set()) if branch == 1 else set())
    api.app.dependency_overrides[api.actor] = lambda: 7
    try:
        client = TestClient(api.app)
        base = "/api/branches/1/cases/TEST/queries"
        def choose(actor):
            api.app.dependency_overrides[api.actor] = lambda: actor

        assert client.post(f"{base}/11/respond", json={"response_text": "Not authorized"}).status_code == 403
        choose(6)
        payload = client.get(base).json()[0]
        assert payload["permissions"]["respond"] and "tat_pause_windows" not in payload
        assert client.post(f"{base}/11/respond", json={"response_text": "Credit checked"}).status_code == 200
        assert client.post(f"{base}/11/clear").status_code == 403
        choose(8)
        assert client.post(f"{base}/11/clear").status_code == 403
        choose(5)
        assert client.post(f"{base}/11/clear").status_code == 200
        assert client.post(f"{base}/11/reopen").status_code == 200
        choose(6)
        assert client.post(f"{base}/11/respond", json={"response_text": "Reviewed again"}).status_code == 200
        choose(5)
        assert client.post(f"{base}/11/clear").status_code == 200
        with engine.connect() as connection:
            persisted = connection.execute(select(queries)).mappings().one()
            assert persisted["id"] == 11 and len(persisted["tat_pause_windows"]) == 2
            assert persisted["tat_pause_seconds"] >= 3600
    finally:
        api.app.dependency_overrides.pop(api.actor, None)


def test_document_correction_requests_reuse_kyc_and_credit_rework():
    from app.modules.los.services.case_data_rework import DATA_SECTIONS, REQUEST_SECTIONS
    assert "customer_documents" in REQUEST_SECTIONS
    assert "customer_documents" not in DATA_SECTIONS
    deps = dependencies("customer_documents", ["customer_documents"])
    assert {"kyc", "cam", "credit", "documents", "qc"} <= set(deps)
    for stage in ("Sanction", "Post-Ops", "QC", "Disbursal"):
        assert route_for("customer_documents", stage, deps, request_only=True) == ("Pre-Ops", "Document Scrutiny")


def test_direct_corrections_are_assigned_stage_role_only():
    from app.modules.los.services.case_data_rework import direct_correction_access, DIRECT_CORRECTION_ROLES
    for stage, roles in DIRECT_CORRECTION_ROLES.items():
        record = {"stage": stage, "status": "In Progress", "assignee_user_id": 7}
        assert direct_correction_access("bank_accounts", record, roles, 7)[0]
        assert direct_correction_access("customer_documents", record, roles, 7)[0]
        assert not direct_correction_access("bank_accounts", record, roles, 8)[0]
        assert not direct_correction_access("bank_accounts", record, {"SUPER_ADMIN"}, 7)[0]
        assert not direct_correction_access("qc", record, roles, 7)[0]
        assert not direct_correction_access("bank_accounts", {**record, "status": "Disbursed"}, roles, 7)[0]


def test_direct_correction_api_denies_missing_otp_before_any_write(monkeypatch):
    import pytest
    from fastapi import HTTPException
    api = isolated_case_api(monkeypatch)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("CUSTOMER_EDIT_TEST_OTP", "123456")
    record = {"id": 1, "stage": "Sanction", "sub_stage": "Customer Acceptance",
        "status": "In Progress", "assignee_user_id": 7, "sections": {}, "credit_terms_locked": True}
    monkeypatch.setattr(api, "case_detail", lambda *args: record)
    monkeypatch.setattr(api, "role_codes", lambda *args: {"SANCTION"})
    monkeypatch.setattr(api, "los_role_codes", lambda *args: {"SANCTION"})
    monkeypatch.setattr(api, "branch_access", lambda *args: {"code": "SANCTION"})
    monkeypatch.setattr(api, "los_branch_access", lambda *args: {"code": "SANCTION"})
    monkeypatch.setattr(api, "database", lambda *args: pytest.fail("Must not write before OTP validation"))
    for otp in (None, "000000"):
        data = api.ApplicationSectionInput(payload={"bank_accounts_json": "[{}]"}, change_reason="Add account",
            correction_intent=True, customer_otp=otp)
        with pytest.raises(HTTPException) as exc:
            api.save_application_section(1, "CASE", "employment_income", data, 7)
        assert exc.value.status_code == 422
    data = api.ApplicationSectionInput(payload={"bank_accounts_json": "[{}]"}, change_reason="Add account",
        correction_intent=True, customer_otp="123456")
    with pytest.raises(HTTPException) as exc:
        api.save_application_section(1, "CASE", "employment_income", data, 8)
    assert exc.value.status_code == 403


def test_direct_correction_verifies_before_edit_without_moving_case(monkeypatch):
    import pytest
    from fastapi import HTTPException
    api = isolated_case_api(monkeypatch)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("CUSTOMER_EDIT_TEST_OTP", "123456")
    record = {"id": 1, "stage": "Sanction", "sub_stage": "Customer Acceptance",
              "status": "In Progress", "assignee_user_id": 7}
    monkeypatch.setattr(api, "case_detail", lambda *args: record)
    monkeypatch.setattr(api, "role_codes", lambda *args: {"SANCTION"})
    monkeypatch.setattr(api, "los_role_codes", lambda *args: {"SANCTION"})
    monkeypatch.setattr(api, "branch_access", lambda *args: {"code": "SANCTION"})
    monkeypatch.setattr(api, "los_branch_access", lambda *args: {"code": "SANCTION"})
    monkeypatch.setattr(api, "database", lambda *args: pytest.fail("Verification must never mutate the case"))
    data = api.DirectChangeVerification(section_code="bank_accounts", reason="Add account", customer_otp="123456")
    assert api.verify_case_data_change(1, "CASE", data, 7) == {"verified": True}
    assert record["stage"] == "Sanction"
    with pytest.raises(HTTPException) as exc:
        api.verify_case_data_change(1, "CASE", data.model_copy(update={"customer_otp": "000000"}), 7)
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException) as exc:
        api.verify_case_data_change(1, "CASE", data, 8)
    assert exc.value.status_code == 403
