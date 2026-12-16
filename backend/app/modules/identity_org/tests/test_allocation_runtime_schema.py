from sqlalchemy import BigInteger, Column, Date, DateTime, Integer, MetaData, String, Table, create_engine

from app.modules.identity_org.api import auth
from app.modules.los.services import allocation_service


def test_login_session_payload_loads_allocation_manager_date(monkeypatch):
    metadata = MetaData()
    users = Table("identity_users", metadata,
        Column("id", Integer, primary_key=True), Column("employee_code", String), Column("full_name", String))
    teams = Table("identity_allocation_teams", metadata,
        Column("id", Integer, primary_key=True), Column("manager_user_id", Integer), Column("status", String),
        Column("effective_from", Date), Column("effective_to", Date))
    members = Table("identity_team_members", metadata,
        Column("id", Integer, primary_key=True), Column("team_id", Integer), Column("user_id", Integer),
        Column("level", String), Column("status", String), Column("effective_from", Date), Column("effective_to", Date))
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(users.insert().values(id=7, employee_code="OPS007", full_name="Ops Seven"))

    monkeypatch.setattr(auth, "table", lambda _service, name: {
        "users": users, "allocation_teams": teams, "team_members": members,
    }[name])
    monkeypatch.setattr(auth, "database", lambda _service: engine)
    monkeypatch.setattr(auth, "identify", lambda _user_id: [])
    monkeypatch.setattr("app.modules.identity_org.services.application_context.accessible_branches", lambda _user_id: [])
    monkeypatch.setattr(auth, "permission_codes", lambda _user_id: [])

    payload = auth.session_payload(7)
    assert payload["full_name"] == "Ops Seven"
    assert payload["allocation_manager"] is False


def test_allocation_maintenance_reads_branch_from_application_details(monkeypatch):
    metadata = MetaData()
    cases = Table("application_details", metadata,
        Column("id", BigInteger, primary_key=True), Column("branch_id", BigInteger))
    summary = Table("los_summary", metadata,
        Column("application_id", BigInteger, primary_key=True), Column("stage", String),
        Column("assignee_user_id", BigInteger), Column("stage_entered_at", DateTime))
    assignments = Table("allocation_assignments", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", BigInteger), Column("stage_code", String),
        Column("team_id", BigInteger), Column("assigned_user_id", BigInteger), Column("assigned_at", DateTime),
        Column("status", String))
    events = Table("allocation_stage_events", metadata,
        Column("id", Integer, primary_key=True), Column("event_key", String), Column("application_id", BigInteger),
        Column("stage_code", String), Column("source_stage", String), Column("created_at", DateTime),
        Column("result", String))
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    tables = {"application_details": cases, "los_summary": summary,
        "allocation_assignments": assignments, "allocation_stage_events": events}
    monkeypatch.setattr(allocation_service, "table", lambda _service, name: tables[name])
    monkeypatch.setattr(allocation_service, "database", lambda _service: engine)

    assert allocation_service.process_pending_stage_events() == []
    assert allocation_service.reconcile_unavailable_assignments() == 0


def test_branch_choices_match_effective_branch_access(monkeypatch):
    from datetime import date, timedelta
    from zoneinfo import ZoneInfo
    from datetime import datetime
    import pytest
    from fastapi import HTTPException
    from app.modules.identity_org.services import application_context, identity_service

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    metadata = MetaData()
    branches = Table("identity_branches", metadata, Column("id", Integer, primary_key=True),
        Column("name", String), Column("branch_code", String), Column("status", String),
        Column("deleted_at", DateTime), Column("effective_from", Date), Column("effective_to", Date))
    engine = create_engine("sqlite://")
    metadata.create_all(engine)
    with engine.begin() as connection:
        for i, changes in enumerate([
            {"status": "inactive"}, {"effective_from": today + timedelta(days=1)},
            {"effective_to": today - timedelta(days=1)}, {"deleted_at": datetime.now()},
            {"effective_from": today, "effective_to": today}, {},
        ], 1):
            connection.execute(branches.insert().values(**{
                "id": i, "name": f"Branch {i}", "branch_code": f"B{i}", "status": "active", **changes}))
    access = [{"branch_id": i, "code": "BM"} for i in range(1, 6)]
    monkeypatch.setattr(identity_service, "identify", lambda user, branch_id=None: [
        row for row in access if branch_id is None or row["branch_id"] == branch_id])
    for module in (identity_service, application_context):
        monkeypatch.setattr(module, "table", lambda *_: branches)
        monkeypatch.setattr(module, "database", lambda *_: engine)
    assert [row["id"] for row in application_context.accessible_branches(7)] == [5]
    assert identity_service.branch_access(7, 5)["code"] == "BM"
    for branch_id in (1, 2, 3, 4, 6):
        with pytest.raises(HTTPException) as exc:
            identity_service.branch_access(7, branch_id)
        assert exc.value.status_code == 403
