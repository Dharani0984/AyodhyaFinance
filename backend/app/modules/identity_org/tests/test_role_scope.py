from datetime import date

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
)

from app.modules.identity_org.api import org
from app.modules.identity_org.services import (
    application_context,
    approval_service,
    identity_service,
    module_access,
)


@pytest.fixture
def scoped_identity(tmp_path, monkeypatch):
    db = create_engine(f"sqlite:///{tmp_path / 'roles.db'}")
    meta = MetaData()
    users = Table("users", meta, Column("id", Integer, primary_key=True), Column("status", String),
                  Column("exit_date", Date), Column("employee_code", String), Column("full_name", String))
    roles = Table("roles", meta, Column("id", Integer, primary_key=True), Column("code", String),
                  Column("display_name", String), Column("status", String), Column("access_scope", String))
    links = Table("user_branch_roles", meta, Column("user_id", Integer),
                  Column("branch_id", Integer), Column("role_id", Integer))
    branches = Table("branches", meta, Column("id", Integer, primary_key=True), Column("name", String),
                     Column("branch_code", String), Column("region", String), Column("cluster", String),
                     Column("status", String), Column("deleted_at", DateTime),
                     Column("effective_from", Date), Column("effective_to", Date))
    meta.create_all(db)
    with db.begin() as conn:
        conn.execute(users.insert(), [{"id": i, "status": "active", "full_name": f"Employee {i}",
                                       "employee_code": f"T{i}"} for i in range(1, 10)])
        conn.execute(roles.insert(), [
            {"id": i, "code": code, "status": status, "display_name": code, "access_scope": scope}
            for i, code, status, scope in [
                (1, "CREDIT_MANAGER", "active", "ALL_BRANCHES"), (2, "SM", "active", "BRANCH"),
                (3, "LMS_OPERATIONS", "active", "ALL_BRANCHES"), (4, "REGIONAL_CREDIT", "active", "REGION"),
                (5, "CREDIT_ANALYST", "active", "CLUSTER"), (6, "LMS_AUDITOR", "inactive", "ALL_BRANCHES"),
                (7, "SUPER_ADMIN", "active", "BRANCH"), (8, "ADMIN", "active", "BRANCH"),
            ]])
        conn.execute(branches.insert(), [
            {"id": i, "name": f"Branch {i}", "branch_code": str(i), "region": region, "cluster": cluster,
             "status": status} for i, region, cluster, status in [
                (1, "Telangana", "A", "active"), (2, "Telangana", "A", "active"),
                (3, "Telangana", "B", "active"), (4, "Andhra", "A", "active"),
                (5, "Telangana", "A", "inactive"),
            ]])
        conn.execute(links.insert(), [
            {"user_id": u, "role_id": r, "branch_id": b} for u, r, b in [
                (1, 1, 1), (1, 1, 2), (2, 2, 1), (3, 3, 1), (4, 4, 1),
                (5, 5, 1), (6, 6, 1), (7, 1, 5), (8, 7, 1), (9, 8, 1),
            ]])
    for module in (identity_service, application_context, approval_service):
        monkeypatch.setattr(module, "database", lambda _: db)
        monkeypatch.setattr(module, "table", lambda _, name: meta.tables[name])
    return db, meta


@pytest.mark.parametrize("employee,expected", [
    (1, {1, 2, 3, 4}), (2, {1}), (3, {1, 2, 3, 4}), (4, {1, 2, 3}),
    (5, {1, 2}), (6, set()), (7, set()),
])
def test_effective_access(scoped_identity, employee, expected):
    assert {b["id"] for b in application_context.accessible_branches(employee)} == expected


def test_credit_approvers_are_unique_and_role_specific(scoped_identity):
    assert identity_service.branch_access(1, 4, {"CREDIT_MANAGER"})["code"] == "CREDIT_MANAGER"
    candidates = application_context.branch_employees_by_roles(1, 4, {"CREDIT_MANAGER"})
    assert [row["id"] for row in candidates] == [1]
    assert candidates[0]["branch_id"] == 4
    assert identity_service.effective_staff_access()[(1, 4)] == {"CREDIT_MANAGER"}
    with pytest.raises(HTTPException):
        identity_service.branch_access(1, 4, {"REGIONAL_CREDIT"})
    with pytest.raises(HTTPException):
        identity_service.branch_access(2, 4)
    with pytest.raises(HTTPException):
        identity_service.branch_access(1, 5)


def test_lms_scope_does_not_leak_into_los(scoped_identity):
    assert module_access.require_module(3, "LMS", 4)["role_codes"] == ["LMS_OPERATIONS"]
    with pytest.raises(HTTPException):
        module_access.require_module(3, "LOS", 4)
    with pytest.raises(HTTPException):
        module_access.require_module(1, "LMS", 4)
    token = module_access.request_module.set("LOS")
    try:
        assert identity_service.identify(3, 4) == []
    finally:
        module_access.request_module.reset(token)


def test_revoke_and_new_branch(scoped_identity):
    db, meta = scoped_identity
    with db.begin() as conn:
        conn.execute(meta.tables["branches"].insert().values(id=6, name="New branch", branch_code="6", status="active"))
    assert identity_service.branch_access(1, 6, {"CREDIT_MANAGER"})
    with db.begin() as conn:
        conn.execute(meta.tables["user_branch_roles"].delete().where(meta.tables["user_branch_roles"].c.user_id == 1))
    assert identity_service.identify(1, 6) == []


def test_scope_change_requires_approval_and_cannot_self_approve(scoped_identity, monkeypatch):
    db, meta = scoped_identity
    who = [8]
    captured = []
    monkeypatch.setattr(org, "request_change", lambda **kwargs: captured.append(kwargs) or {"status": "PENDING"})
    app = FastAPI()
    app.include_router(org.create_org_router(lambda _: db, lambda _, name: meta.tables[name],
                                              lambda: who[0], identity_service.identify, lambda x: x))
    client = TestClient(app)
    response = client.put("/api/org/roles/1/access-scope", json={"access_scope": "BRANCH", "reason": "Reduce scope"})
    assert response.status_code == 200, response.text
    assert captured[0]["request_data"]["previous_scope"] == "ALL_BRANCHES"
    assert identity_service.branch_access(1, 4, {"CREDIT_MANAGER"})
    change = captured[0]
    with pytest.raises(PermissionError):
        approval_service.apply_identity_change(change, 8, "Self approve")
    approval_service.apply_identity_change(change, 9, "Approved")
    with pytest.raises(HTTPException):
        identity_service.branch_access(1, 4)
    with pytest.raises(ValueError):
        approval_service.apply_identity_change(change, 9, "Stale approval")
    assert client.put("/api/org/roles/2/access-scope", json={
        "access_scope": "ALL_BRANCHES", "reason": "Invalid sales scope"}).status_code == 422


def test_expired_employee_excluded_from_approver_lookup(scoped_identity):
    db, meta = scoped_identity
    with db.begin() as conn:
        conn.execute(meta.tables["users"].update().where(meta.tables["users"].c.id == 1)
                     .values(exit_date=date(2020, 1, 1)))
    assert application_context.branch_employees_by_roles(8, 4, {"CREDIT_MANAGER"}) == []


def test_migration_preserves_existing_roles_and_rejects_lossy_downgrade(scoped_identity):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text
    migration = import_module("app.modules.identity_org.migrations.versions.0008_role_access_scope")
    db, _ = scoped_identity
    with db.begin() as conn:
        conn.execute(text("CREATE TABLE identity_roles (id INTEGER PRIMARY KEY, code VARCHAR(48))"))
        conn.execute(text("INSERT INTO identity_roles VALUES (1, 'CREDIT_MANAGER')"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            assert conn.execute(text("SELECT id, code, access_scope FROM identity_roles")).one() == (
                1, "CREDIT_MANAGER", "BRANCH")
            conn.execute(text("UPDATE identity_roles SET access_scope='ALL_BRANCHES'"))
            with pytest.raises(RuntimeError):
                migration.downgrade()
            conn.execute(text("UPDATE identity_roles SET access_scope='BRANCH'"))
            migration.downgrade()
            assert conn.execute(text("SELECT id, code FROM identity_roles")).one() == (1, "CREDIT_MANAGER")
