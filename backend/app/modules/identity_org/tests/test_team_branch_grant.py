from datetime import date

import pytest
from sqlalchemy import Column, Date, DateTime, Integer, MetaData, String, Table, create_engine, select

from app.modules.identity_org.services import approval_service, identity_service


def test_team_grant_extends_existing_role_only_after_independent_approval(monkeypatch):
    meta = MetaData()
    roles = Table("roles", meta, Column("id", Integer, primary_key=True),
                  Column("code", String), Column("status", String))
    links = Table("user_branch_roles", meta, Column("user_id", Integer, primary_key=True),
                  Column("branch_id", Integer, primary_key=True), Column("role_id", Integer, primary_key=True))
    users = Table("users", meta, Column("id", Integer, primary_key=True),
                  Column("status", String), Column("exit_date", Date))
    branches = Table("branches", meta, Column("id", Integer, primary_key=True),
                     Column("region", String), Column("status", String), Column("deleted_at", DateTime),
                     Column("effective_from", Date), Column("effective_to", Date))
    teams = Table("allocation_teams", meta, Column("id", Integer, primary_key=True),
                  Column("scope_type", String), Column("scope_id", Integer), Column("status", String),
                  Column("effective_from", Date), Column("effective_to", Date))
    engine = create_engine("sqlite://")
    meta.create_all(engine)
    monkeypatch.setattr(approval_service, "table", lambda _, name: meta.tables[name])
    monkeypatch.setattr(identity_service, "has_role", lambda uid, allowed: (
        (uid == 1 and "SUPER_ADMIN" in allowed) or (uid == 2 and "ADMIN" in allowed)))
    today = date.today()
    with engine.begin() as conn:
        conn.execute(roles.insert(), [{"id": 9, "code": "CREDIT_ANALYST", "status": "active"},
                                      {"id": 10, "code": "SUPER_ADMIN", "status": "active"}])
        conn.execute(users.insert(), {"id": 8, "status": "active"})
        conn.execute(links.insert(), {"user_id": 8, "role_id": 9, "branch_id": 2})
        conn.execute(branches.insert(), [{"id": 5, "region": "Telangana", "status": "active", "effective_from": today},
                                         {"id": 6, "region": "Andhra Pradesh", "status": "active", "effective_from": today}])
        conn.execute(teams.insert(), {"id": 3, "scope_type": "BRANCH", "scope_id": 5,
                                      "status": "ACTIVE", "effective_from": today})
        values = {"user_id": 8, "team_id": 3, "scope_type": "BRANCH", "status": "ACTIVE", "effective_from": today}
        change = {"maker_id": 1, "request_data": {"grant_branch_role_id": 9}}
        with pytest.raises(PermissionError):
            approval_service.apply_team_branch_grant(conn, change, 1, values, [5])
        with pytest.raises(ValueError, match="active operational role"):
            approval_service.validate_team_branch_grant(conn, 8, 10)
        with pytest.raises(ValueError, match="team scope"):
            approval_service.apply_team_branch_grant(conn, change, 2, values, [6])
        approval_service.apply_team_branch_grant(conn, change, 2, values, [5])
        approval_service.apply_team_branch_grant(conn, change, 2, values, [5])
        assert set(conn.execute(select(links.c.branch_id)).scalars()) == {2, 5}
    engine.dispose()
