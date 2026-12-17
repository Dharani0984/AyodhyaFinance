from datetime import date, timedelta

import pytest
from sqlalchemy import Column, Date, DateTime, Integer, MetaData, String, Table, create_engine

from app.modules.identity_org.services import branch_transfer
from app.modules.los import public as los


@pytest.fixture
def identity(monkeypatch):
    meta = MetaData()
    users = Table("users", meta, Column("id", Integer, primary_key=True), Column("status", String),
                  Column("exit_date", Date), Column("reporting_to_user_id", Integer))
    roles = Table("roles", meta, Column("id", Integer, primary_key=True), Column("code", String), Column("status", String))
    branches = Table("branches", meta, Column("id", Integer, primary_key=True), Column("status", String),
                     Column("deleted_at", DateTime), Column("effective_from", Date), Column("effective_to", Date))
    assignments = Table("user_branch_roles", meta, Column("user_id", Integer, primary_key=True),
                        Column("branch_id", Integer, primary_key=True), Column("role_id", Integer, primary_key=True))
    for name, owner in (("team_members", "user_id"), ("allocation_teams", "manager_user_id")):
        Table(name, meta, Column("id", Integer, primary_key=True), Column(owner, Integer),
              Column("scope_type", String), Column("scope_id", Integer), Column("status", String), Column("effective_to", Date))
    engine = create_engine("sqlite://")
    meta.create_all(engine)
    with engine.begin() as conn:
        conn.execute(users.insert(), [{"id": 1, "status": "active"}, {"id": 2, "status": "active"}])
        conn.execute(roles.insert(), [{"id": 1, "code": "BM", "status": "active"},
                                     {"id": 2, "code": "SM", "status": "active"}])
        conn.execute(branches.insert(), [{"id": 1, "status": "active", "effective_to": None}, {"id": 2, "status": "active", "effective_to": None},
                                         {"id": 3, "status": "active", "effective_to": date.today()-timedelta(days=1)}])
        conn.execute(assignments.insert(), [{"user_id": 1, "branch_id": 1, "role_id": 2},
                                           {"user_id": 2, "branch_id": 2, "role_id": 1}])
    monkeypatch.setattr(branch_transfer, "table", lambda _, name: meta.tables[name])
    monkeypatch.setattr(los, "open_branch_employee_cases", lambda *_: [])
    yield engine
    engine.dispose()


def payload(**changes):
    return {"employee_id": 1, "role_id": 2, "from_branch_id": 1, "to_branch_id": 2,
            "reporting_to_user_id": 2, **changes}


def test_transfer_requires_real_destination_and_reporting_manager(identity):
    with identity.begin() as conn:
        old, new, manager = branch_transfer.validate_transfer(conn, payload())
        assert old == {"user_id": 1, "role_id": 2, "branch_id": 1}
        assert new == {**old, "branch_id": 2}
        assert manager == 2
        with pytest.raises(ValueError, match="Branch Manager"):
            branch_transfer.validate_transfer(conn, payload(reporting_to_user_id=1))
        with pytest.raises(ValueError, match="active and effective"):
            branch_transfer.validate_transfer(conn, payload(to_branch_id=3))


def test_transfer_blocks_open_cases_instead_of_moving_loan_branch(identity, monkeypatch):
    monkeypatch.setattr(los, "open_branch_employee_cases", lambda employee, branch: ["APP-ORIGINAL"])
    with identity.begin() as conn, pytest.raises(ValueError, match="APP-ORIGINAL"):
        branch_transfer.validate_transfer(conn, payload())


def test_transfer_rejects_stale_source_role(identity):
    with identity.begin() as conn, pytest.raises(ValueError, match="original branch role"):
        branch_transfer.validate_transfer(conn, payload(from_branch_id=3))
