"""Exercise the real allocation coordinator and Identity selection on isolated DBs."""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import Boolean, Column, Date, DateTime, Integer, JSON, MetaData, String, Table, create_engine, select

from app.modules.identity_org.services import identity_service
from app.modules.los.api.allocation import reject_different_workflow_owner
from app.modules.los.services import allocation_service


def create_schema(engine, tables):
    metadata = MetaData()
    for name, columns in tables.items():
        Table(name, metadata, Column('id', Integer, primary_key=True), *(
            Column(key, typ) for key, typ in columns.items()
        ))
    metadata.create_all(engine)
    return metadata.tables


def test_qc_is_independent_and_pinned_owner_returns_for_disbursal(tmp_path, monkeypatch):
    identity = create_engine(f"sqlite:///{tmp_path / 'identity.db'}")
    los = create_engine(f"sqlite:///{tmp_path / 'los.db'}")
    identity_tables = create_schema(identity, {
        "branches": dict(region=String, status=String, deleted_at=DateTime, effective_from=Date, effective_to=Date),
        "users": dict(employee_code=String, full_name=String, email=String, status=String, exit_date=Date),
        "roles": dict(code=String, status=String),
        "user_branch_roles": dict(user_id=Integer, role_id=Integer, branch_id=Integer),
        "allocation_teams": dict(team_code=String, name=String, manager_user_id=Integer, scope_type=String,
                                 scope_id=Integer, status=String, effective_from=Date, effective_to=Date),
        "team_members": dict(team_id=Integer, user_id=Integer, status=String, effective_from=Date, effective_to=Date,
                             availability=String, leave_from=Date, leave_to=Date, last_assignment_at=DateTime,
                             scope_type=String, scope_id=Integer, capacity_cap=Integer, level=String),
        "stage_team_map": dict(team_id=Integer, stage_code=String, status=String, effective_from=Date, effective_to=Date,
                               conflict_rules=JSON, auto_assign=Boolean, weight=Integer),
    })
    los_tables = create_schema(los, {
        "los_summary": dict(application_id=Integer, stage=String, stage_entered_at=DateTime, assignee_user_id=Integer),
        "post_sanction_workflow_state": dict(application_id=Integer, sanction=JSON),
        "allocation_stage_events": dict(event_key=String, application_id=Integer, stage_code=String, source_stage=String,
                                        created_at=DateTime, processed_at=DateTime, result=String, details=JSON),
        "allocation_assignments": dict(application_id=Integer, stage_code=String, team_id=Integer, assigned_user_id=Integer,
                                       assigned_at=DateTime, released_at=DateTime, status=String, assignment_kind=String,
                                       previous_owner_id=Integer, source_event_id=Integer, remarks=String),
        "allocation_alerts": dict(application_id=Integer, stage_code=String, team_id=Integer, recipient_user_id=Integer,
                                  alert_type=String, message=String, created_at=DateTime),
        "credit_approval_chain": dict(application_id=Integer, decided_by=Integer, status=String),
        "credit_appraisals": dict(application_id=Integer, created_by=Integer),
        "credit_decisions": dict(application_id=Integer, maker_id=Integer, decision_type=String),
    })
    engines = {"los": los, "identity": identity}
    tables = {"los": los_tables, "identity": identity_tables}
    for module in (allocation_service, identity_service):
        monkeypatch.setattr(module, "database", engines.__getitem__)
        monkeypatch.setattr(module, "table", lambda db, name: tables[db][name])

    today = date.today()
    with identity.begin() as connection:
        def add(name, **values):
            connection.execute(identity_tables[name].insert().values(**values))
        add("branches", id=1, region="R1", status="active")
        for user_id in (5, 8, 10, 11):
            add("users", id=user_id, employee_code=f"TEST{user_id}", full_name=f"Officer {user_id}", status="active")
        for role_id, code in enumerate(("SANCTION", "POSTOPS", "DISBURSEMENT", "QC"), 1):
            add("roles", id=role_id, code=code, status="active")
        for user_id, role_ids in ((5, (1, 2, 3, 4)), (8, (2, 3)), (10, (4,)), (11, (4,))):
            for role_id in role_ids:
                add("user_branch_roles", user_id=user_id, role_id=role_id, branch_id=1)
        for team_id, manager in ((1, 5), (2, 10)):
            add("allocation_teams", id=team_id, manager_user_id=manager, scope_type="BRANCH",
                scope_id=1, status="ACTIVE", effective_from=today)
        for team_id, user_id, level in ((1, 5, "Workflow"), (1, 8, "Workflow"), (2, 5, "QC"), (2, 10, "QC"), (2, 11, "QC")):
            add("team_members", team_id=team_id, user_id=user_id, scope_type="BRANCH", scope_id=1, level=level,
                effective_from=today, status="ACTIVE", availability="ACTIVE", capacity_cap=5)
        for stage, team_id, level in (("Post-Ops", 1, "Workflow"), ("QC", 2, "QC"), ("Disbursal", 1, "Workflow")):
            add("stage_team_map", stage_code=stage, team_id=team_id, conflict_rules={"eligible_levels": [level]},
                auto_assign=True, weight=1, status="ACTIVE", effective_from=today)

    summary = los_tables["los_summary"]
    start = datetime(2026, 1, 6, 9)
    with los.begin() as connection:
        connection.execute(summary.insert().values(application_id=13, stage="Sanction", assignee_user_id=5, stage_entered_at=start))
        connection.execute(los_tables["post_sanction_workflow_state"].insert().values(
            application_id=13, sanction={"workflow_owner_id": 5}))

    def enter(stage, previous, minute):
        entered_at = start + timedelta(minutes=minute)
        with los.begin() as connection:
            connection.execute(summary.update().values(stage=stage, assignee_user_id=None, stage_entered_at=entered_at))
        result = allocation_service.allocate_stage_entry(13, stage, previous, 1, entered_at=entered_at)
        with los.connect() as connection:
            assert connection.scalar(select(summary.c.assignee_user_id)) == result["assigned_user_id"]
        return result

    assert enter("Post-Ops", "Sanction", 1)["assigned_user_id"] == 5
    assert enter("QC", "Post-Ops", 2)["assigned_user_id"] == 10
    assert enter("Post-Ops", "QC", 3)["assigned_user_id"] == 5  # QC rework
    assert enter("QC", "Post-Ops", 4)["assigned_user_id"] == 10  # returns to the independent QC owner
    assert enter("Disbursal", "QC", 5)["assigned_user_id"] == 5

    # With no effective branch role for the recorded owner, never silently send
    # the case to the otherwise eligible colleague.
    role_links = identity_tables["user_branch_roles"]
    with identity.begin() as connection:
        connection.execute(role_links.delete().where(role_links.c.user_id == 5, role_links.c.role_id == 3))
    blocked = enter("Disbursal", "Disbursal", 6)
    assert blocked["status"] == "UNASSIGNED" and blocked["assigned_user_id"] is None

    with pytest.raises(HTTPException) as refused:
        reject_different_workflow_owner(5, 8)
    assert refused.value.status_code == 409
    reject_different_workflow_owner(5, 5)
    reject_different_workflow_owner(None, 10)
