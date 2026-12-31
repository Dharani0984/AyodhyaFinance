import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, MetaData, Table, Column, Integer, String, Date, DateTime

from app.modules.identity_org.services import identity_service, application_context, module_access
from app.modules.lms.api import router


def test_module_scopes_are_independent_and_do_not_expand_manager_title():
    grants = module_access.resolve_module_access([
        {"code": "BM", "branch_id": 1},
        {"code": "LMS_REGION_MANAGER", "branch_id": 2},
        {"code": "LMS_COLLECTION_EXECUTIVE", "branch_id": 4},
    ], [{"id": 1}, {"id": 2}, {"id": 3}])
    assert grants["LOS"]["branch_ids"] == [1]
    assert grants["LMS"]["branch_ids"] == [2]
    assert grants["LMS"]["role_codes"] == ["LMS_COLLECTION_EXECUTIVE", "LMS_REGION_MANAGER"]
    assert module_access.resolve_module_access([{"code": "SUPER_ADMIN", "branch_id": 1}],
                                              [{"id": 1}, {"id": 2}])["LMS"]["branch_ids"] == [1, 2]
    assert module_access.resolve_module_access([], []) == {}
    assert set(module_access.resolve_module_access([{"code": "ACCOUNTS", "branch_id": 1}], [{"id": 1}])) == {"LOS"}


@pytest.mark.parametrize("path,expected", [
    ("/api/session", False), ("/api/login", False), ("/api/logout", False),
    ("/api/view-as/exit", False), ("/api/lms/workspace", False),
    ("/api/lms_fake/workspace", True), ("/api/branches/1/cases", True),
    ("/api/documents/packs/1", True), ("/api/los/application/leads", True),
    ("/api/org/roles", True), ("/api/integration/mock-control", True),
])
def test_default_los_namespace_gate(path, expected):
    assert module_access.los_request(path) == expected


@pytest.fixture
def identity_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'identity.db'}")
    metadata = MetaData()
    users = Table("users", metadata, Column("id", Integer, primary_key=True), Column("status", String),
                  Column("exit_date", Date), Column("employee_code", String))
    roles = Table("roles", metadata, Column("id", Integer, primary_key=True), Column("code", String), Column("status", String))
    assignments = Table("user_branch_roles", metadata, Column("user_id", Integer),
                        Column("role_id", Integer), Column("branch_id", Integer))
    branches = Table("branches", metadata, Column("id", Integer, primary_key=True), Column("name", String),
                     Column("branch_code", String), Column("status", String), Column("deleted_at", DateTime),
                     Column("effective_from", Date), Column("effective_to", Date))
    metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(users.insert(), [{"id": i, "status": "active", "employee_code": f"T{i}"} for i in (1, 2, 3, 4)])
        conn.execute(roles.insert(), [{"id": 1, "code": "BM", "status": "active"},
                                     {"id": 2, "code": "LMS_COLLECTION_EXECUTIVE", "status": "active"},
                                     {"id": 3, "code": "LMS_AUDITOR", "status": "inactive"}])
        conn.execute(branches.insert(), [{"id": i, "name": f"Branch {i}", "branch_code": str(i), "status": status}
                     for i, status in ((1, "active"), (2, "active"), (3, "inactive"))])
        conn.execute(assignments.insert(), [{"user_id": u, "role_id": r, "branch_id": b}
                     for u, r, b in ((1, 2, 1), (1, 2, 3), (2, 1, 1), (3, 1, 1), (3, 2, 2), (4, 3, 1))])
    for obj in (identity_service, application_context):
        monkeypatch.setattr(obj, "database", lambda _: engine)
        monkeypatch.setattr(obj, "table", lambda _, name: metadata.tables[name])
    return engine


def test_lms_api_distinguishes_los_only_and_mixed_branch(identity_db, lms_db):
    who = [1]
    app = FastAPI()
    app.include_router(router.create_router(lambda: who[0]))
    client = TestClient(app)
    result = client.get("/api/lms/workspace")
    assert result.status_code == 200
    assert [row["id"] for row in result.json()["branches"]] == [1]
    assert result.json()["loan_boarding_available"] is True
    assert result.json()["summary"] == {"live_accounts": 0, "test_accounts": 0, "boarding_issues": 0}
    assert client.get("/api/lms/workspace?branch_id=3").status_code == 403
    who[0] = 2
    assert client.get("/api/lms/workspace").status_code == 403
    who[0] = 3
    assert client.get("/api/lms/workspace?branch_id=1").status_code == 403
    assert client.get("/api/lms/workspace?branch_id=2").status_code == 200
    who[0] = 4
    assert client.get("/api/lms/workspace").status_code == 403


def test_existing_los_branch_helper_filters_lms_roles(identity_db):
    token = module_access.request_module.set("LOS")
    try:
        assert identity_service.role_codes(3) == {"BM"}
        assert [row["id"] for row in application_context.accessible_branches(3)] == [1]
        with pytest.raises(HTTPException):
            identity_service.branch_access(3, 2)
        assert module_access.require_module(3, "LMS", 2)["branch_ids"] == [2]
    finally:
        module_access.request_module.reset(token)
    assert identity_service.role_codes(3) == {"BM", "LMS_COLLECTION_EXECUTIVE"}


def test_real_cookie_guard_blocks_lms_session_from_los_routes(identity_db, lms_db, monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "synthetic-test-session-secret-only-12345678")
    app = FastAPI()
    app.middleware("http")(module_access.guard_los_request)
    app.include_router(router.create_router(identity_service.current_actor))

    @app.get("/api/{path:path}")
    def legacy(path: str):
        return {"path": path}

    client = TestClient(app)
    client.cookies.set("ay_session", identity_service.issue_session_token(1))
    for path in ("/api/project-checklist", "/api/branches/1/cases",
                 "/api/los/application/leads?branch_id=1", "/api/org/roles"):
        response = client.get(path)
        assert response.status_code == 403, (path, response.text)
        assert "LOS module" in response.json()["detail"]
    assert client.get("/api/lms/workspace").status_code == 200
    client.cookies.set("ay_session", identity_service.issue_session_token(2))
    assert client.get("/api/lms/workspace").status_code == 403
    client.cookies.clear()
    assert client.get("/api/lms/workspace").status_code == 401
