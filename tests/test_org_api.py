from datetime import date, datetime
import io
import os
import tempfile

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, Integer, JSON, MetaData, String, Table, create_engine, select
from sqlalchemy.pool import StaticPool

from backend.ayodhya.org import create_org_router
from app.shared.events.bus import event_bus
from app.modules.identity_org.events.branch_events import BRANCH_CHANGED, BRANCH_CHANGED_VERSION


def org_client():
    event_bus.clear()
    identity = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    los = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    audit_path = tempfile.mktemp(suffix="-audit.db")
    os.environ["AUDIT_DATABASE_URL"] = f"sqlite:///{audit_path}"
    from app.shared.db import database as db_cache, table as table_cache
    db_cache.cache_clear(); table_cache.cache_clear()
    audit_engine = create_engine(f"sqlite:///{audit_path}")
    audit_meta = MetaData()
    Table("audit_events", audit_meta, Column("id", Integer, primary_key=True), Column("event_id", String, unique=True), Column("actor_id", BigInteger), Column("actor_name", String), Column("actor_role", String), Column("branch_id", BigInteger), Column("occurred_at", DateTime), Column("module", String), Column("entity", String), Column("entity_id", String), Column("action", String), Column("old_value", JSON), Column("new_value", JSON), Column("ip_address", String), Column("request_id", String), Column("reason", String))
    Table("audit_pending_changes", audit_meta, Column("id", Integer, primary_key=True), Column("request_id", String, unique=True), Column("module", String), Column("entity", String), Column("entity_id", String), Column("operation", String), Column("maker_id", BigInteger), Column("maker_name", String), Column("maker_role", String), Column("branch_id", BigInteger), Column("old_value", JSON), Column("new_value", JSON), Column("request_data", JSON), Column("approval_url", String), Column("status", String), Column("checker_id", BigInteger), Column("checker_role", String), Column("reason", String), Column("created_at", DateTime), Column("decided_at", DateTime))
    audit_meta.create_all(audit_engine)
    audit_engine.dispose()
    metadata = MetaData()
    branches = Table("branches", metadata, Column("id", Integer, primary_key=True), Column("branch_code", String, unique=True), Column("name", String), Column("region", String), Column("cluster", String), Column("status", String), Column("effective_from", Date), Column("effective_to", Date), Column("deleted_at", DateTime), Column("created_at", DateTime), Column("updated_at", DateTime))
    users = Table("users", metadata, Column("id", Integer, primary_key=True), Column("employee_code", String, unique=True), Column("full_name", String), Column("email", String, unique=True), Column("mobile", String, unique=True), Column("password_hash", String), Column("status", String), Column("joining_date", Date), Column("exit_date", Date), Column("reporting_to_user_id", Integer))
    roles = Table("roles", metadata, Column("id", Integer, primary_key=True), Column("code", String, unique=True), Column("display_name", String), Column("description", String), Column("status", String))
    assignments = Table("user_branch_roles", metadata, Column("user_id", Integer, primary_key=True), Column("branch_id", Integer, primary_key=True), Column("role_id", Integer, primary_key=True))
    permissions = Table("role_permission", metadata, Column("role_id", Integer, primary_key=True), Column("permission_code", String, primary_key=True), Column("is_allowed", Boolean), Column("updated_by", Integer), Column("updated_at", DateTime))
    imports = Table("org_bulk_imports", metadata, Column("id", Integer, primary_key=True), Column("batch_id", String, unique=True), Column("entity_type", String), Column("rows_payload", JSON), Column("row_errors", JSON), Column("status", String), Column("created_by", Integer), Column("created_at", DateTime), Column("committed_by", Integer), Column("committed_at", DateTime))
    teams = Table("allocation_teams", metadata, Column("id", Integer, primary_key=True), Column("team_code", String),
        Column("name", String), Column("manager_user_id", Integer), Column("scope_type", String),
        Column("scope_id", Integer), Column("status", String), Column("effective_from", Date),
        Column("effective_to", Date), Column("created_by", Integer), Column("updated_by", Integer), Column("updated_at", DateTime))
    metadata.create_all(identity)
    los_meta = MetaData()
    refs = Table("branch_references", los_meta, Column("branch_id", Integer, primary_key=True), Column("branch_code", String, unique=True), Column("name", String), Column("status", String))
    los_meta.create_all(los)
    def on_branch_changed(event):
        with los.begin() as connection:
            current = connection.execute(select(refs).where(refs.c.branch_id == event.branch_id)).mappings().one_or_none()
            values = {"branch_code": event.branch_code, "name": event.name, "status": event.status}
            if current:
                connection.execute(refs.update().where(refs.c.branch_id == event.branch_id).values(**values))
            else:
                connection.execute(refs.insert().values(branch_id=event.branch_id, **values))
    event_bus.subscribe(BRANCH_CHANGED, BRANCH_CHANGED_VERSION, on_branch_changed)
    with identity.begin() as db:
        db.execute(branches.insert().values(id=1, branch_code="BR001", name="Branch 1", region="R1", cluster="C1", status="active", effective_from=date.today(), created_at=datetime.now(), updated_at=datetime.now()))
        db.execute(roles.insert(), [
            {"id": 1, "code": "SUPER_ADMIN", "display_name": "Super Admin", "status": "active"},
            {"id": 2, "code": "BM", "display_name": "Branch Manager", "status": "active"},
            {"id": 3, "code": "SM", "display_name": "Sales Manager", "status": "active"},
        ])
        db.execute(users.insert(), [
            {"id": 1, "employee_code": "ADMIN01", "full_name": "Admin User", "email": "admin@example.test", "mobile": "+910000000000", "password_hash": "x", "status": "active", "joining_date": date.today()},
            {"id": 2, "employee_code": "BM001", "full_name": "Branch Manager", "email": "bm@example.test", "mobile": "+910000000001", "password_hash": "x", "status": "active", "joining_date": date.today()},
        ])
        db.execute(assignments.insert(), [{"user_id": 1, "branch_id": 1, "role_id": 1}, {"user_id": 2, "branch_id": 1, "role_id": 2}])
        db.execute(teams.insert().values(id=1, team_code="CREDIT", name="Credit team", manager_user_id=2,
            scope_type="GLOBAL", status="ACTIVE", effective_from=date.today(), created_by=1))
        db.execute(permissions.insert().values(role_id=1, permission_code="org.bulk.manage", is_allowed=True, updated_at=datetime.now()))

    def identify(user_id, branch_id=None):
        return [{"branch_id": branch_id or 1, "code": "SUPER_ADMIN" if user_id == 1 else "BM"}]
    def table(service, name):
        return {"branches": branches, "users": users, "roles": roles, "user_branch_roles": assignments,
                "role_permission": permissions, "org_bulk_imports": imports, "branch_references": refs, "allocation_teams": teams}[name]
    app = FastAPI()
    def actor(x_test_user: int = Header(default=1)):
        return x_test_user
    app.include_router(create_org_router(lambda service: identity if service == "identity" else los,
        table, actor, identify, lambda value: "salt:" + value))
    return TestClient(app), identity, los, {"branches": branches, "users": users, "roles": roles,
        "assignments": assignments, "permissions": permissions, "refs": refs, "imports": imports, "allocation_teams": teams}


def test_source_users_role_permission_and_employee_manager_rule(monkeypatch):
    client, identity, los, tables = org_client()
    result = client.get("/api/org/branches/1/source-users")
    assert result.status_code == 200
    assert [row["employee_code"] for row in result.json()["items"]] == ["BM001"]

    role = client.post("/api/org/roles", json={"code": "LEGAL", "display_name": "Legal", "status": "active"})
    assert role.status_code == 201
    assert role.json()["status"] == "PENDING"
    from app.modules.identity_org.services.approval_service import apply_identity_change
    from app.modules.identity_org.services import approval_service
    from app.modules.audit.repositories.audit_repository import get_pending_change
    from app.shared.maker_checker import apply_pending_change, register_approval_handler
    monkeypatch.setattr(approval_service, "database", lambda _service: identity)
    monkeypatch.setattr(approval_service, "table", lambda _service, name: tables["permissions"] if name == "role_permission" else tables[name])
    register_approval_handler("identity_org", apply_identity_change)
    apply_pending_change(role.json()["id"], 2, True, "Approved by BM")
    with identity.connect() as connection:
        role_id = connection.scalar(select(tables["roles"].c.id).where(tables["roles"].c.code == "LEGAL"))
    matrix = client.put(f"/api/org/roles/{role_id}/permissions", json={"permissions": {"org.employee.read": True}})
    assert matrix.status_code == 200 and matrix.json()["status"] == "PENDING"
    pending = get_pending_change(matrix.json()["id"])
    apply_pending_change(pending["id"], 2, True, "Permission reviewed")

    bad = client.post("/api/org/employees", json={"emp_code":"SM001", "name":"Sales Manager", "mobile":"+919999999999", "email":"sm@example.test", "role":"SM", "branch_id":1, "reporting_to":"NOPE", "status":"active", "joining_date":date.today().isoformat(), "password":"A_secure_password_1"})
    assert bad.status_code == 422
    good = client.post("/api/org/employees", json={"emp_code":"SM001", "name":"Sales Manager", "mobile":"+919999999999", "email":"sm@example.test", "role":"SM", "branch_id":1, "reporting_to":"BM001", "status":"active", "joining_date":date.today().isoformat(), "password":"A_secure_password_1"})
    assert good.status_code == 201
    assert good.json()["reporting_to"] == "BM001"
    identity.dispose(); los.dispose()


def test_branch_soft_delete_and_excel_dry_run_commit():
    client, identity, los, tables = org_client()
    create = client.post("/api/org/branches", json={"branch_code":"BR002", "name":"Branch 2", "region":"R2", "cluster":"C2", "effective_from":date.today().isoformat()})
    assert create.status_code == 201
    branch_id = create.json()["id"]
    with los.connect() as conn:
        assert conn.execute(select(tables["refs"].c.branch_code).where(tables["refs"].c.branch_id==branch_id)).scalar_one()=="BR002"
    assert client.delete(f"/api/org/branches/{branch_id}").status_code == 200
    assert client.get(f"/api/org/branches/{branch_id}/source-users").status_code == 404

    workbook=Workbook(); sheet=workbook.active; sheet.append(["branch_code","name","region","cluster","effective_from","effective_to"])
    sheet.append(["BR003","Branch 3","R3","C3",date.today(),None]); output=io.BytesIO();workbook.save(output)
    dry=client.post("/api/org/bulk/branch/dry-run",files={"file":("branches.xlsx",output.getvalue(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert dry.status_code==200 and dry.json()["can_commit"] is True
    commit=client.post("/api/org/bulk/branch/commit",json={"batch_id":dry.json()["batch_id"]})
    assert commit.status_code==200 and commit.json()["committed_rows"]==1
    assert client.post("/api/org/bulk/branch/commit",json={"batch_id":dry.json()["batch_id"]}).status_code==409
    identity.dispose(); los.dispose()


def test_branch_bulk_row_errors_are_reported_without_commit():
    client, identity, los, tables = org_client()
    workbook=Workbook(); sheet=workbook.active; sheet.append(["branch_code","name","region","cluster","effective_from","effective_to"])
    sheet.append(["BR001","Duplicate branch","R1","C1",date.today(),None])
    output=io.BytesIO();workbook.save(output)
    dry=client.post("/api/org/bulk/branch/dry-run",files={"file":("bad.xlsx",output.getvalue(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert dry.status_code==200
    assert dry.json()["invalid_rows"]==1
    assert "branch_code already exists" in dry.json()["errors"][0]["errors"]
    commit=client.post("/api/org/bulk/branch/commit",json={"batch_id":dry.json()["batch_id"]})
    assert commit.status_code==409
    identity.dispose(); los.dispose()


def test_admin_team_name_edit_preserves_access_routing_and_history(monkeypatch):
    from app.modules.audit.public import subscribe_audit_consumer
    from app.modules.identity_org.services import approval_service
    client, identity, los, tables = org_client()
    subscribe_audit_consumer()
    target = tables["allocation_teams"]
    url = "/api/org/allocation-masters/team/1/name"
    history = "/api/org/allocation-masters/team/1/history"
    body = {"name": "Credit operations", "expected_name": "Credit team", "change_reason": "Clarify display name"}
    assert client.put(url, json=body, headers={"X-Test-User": "2"}).status_code == 403
    assert client.get(history, headers={"X-Test-User": "2"}).status_code == 403
    assert client.put(url, json={**body, "manager_user_id": 1}).status_code == 422
    assert client.put(url, json={**body, "name": "   "}).status_code == 422
    saved = client.put(url, json=body)
    assert saved.status_code == 200, saved.text
    assert client.put(url, json=body).status_code == 409
    with identity.connect() as conn:
        row = conn.execute(select(target)).mappings().one()
        assert row["name"] == "Credit operations"
        assert (row["team_code"], row["manager_user_id"], row["scope_type"]) == ("CREDIT", 2, "GLOBAL")
    events = client.get(history).json()["items"]
    assert len(events) == 1
    assert events[0]["old_value"] == {"name": "Credit team"}
    assert events[0]["new_value"] == {"name": "Credit operations"}
    assert events[0]["reason"] == body["change_reason"]
    assert client.get("/api/org/allocation-masters/team/2/history").json()["items"] == []
    # A previously queued routing-only request must not undo the rename.
    monkeypatch.setattr(approval_service, "database", lambda service: identity)
    monkeypatch.setattr(approval_service, "table", lambda service, name: tables[name])
    pending = {"entity": "allocation_master", "maker_id": 2, "old_value": {"name": "Credit team"},
               "request_data": {"resource": "team", "id": 1, "values": {"name": "Credit team", "manager_user_id": 1}}}
    approval_service.apply_identity_change(pending, 1, "Approved routing change")
    with identity.connect() as conn:
        row = conn.execute(select(target)).mappings().one()
        assert row["name"] == "Credit operations" and row["manager_user_id"] == 1
    import pytest
    pending["request_data"]["values"]["name"] = "Stale rename"
    with pytest.raises(ValueError, match="Team name changed"):
        approval_service.apply_identity_change(pending, 1, "Approve stale rename")
    identity.dispose()
    los.dispose()
