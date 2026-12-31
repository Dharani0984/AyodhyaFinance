from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import BigInteger, Column, DateTime, Integer, JSON, MetaData, String, Table, create_engine, select

from app.modules.audit.repositories import audit_repository as repo


def _store(monkeypatch):
    engine = create_engine("sqlite://")
    metadata = MetaData()
    Table("audit_pending_changes", metadata,
        Column("id", Integer, primary_key=True), Column("request_id", String, unique=True),
        Column("module", String), Column("entity", String), Column("entity_id", String), Column("operation", String),
        Column("maker_id", BigInteger), Column("maker_name", String), Column("maker_role", String),
        Column("branch_id", BigInteger), Column("old_value", JSON), Column("new_value", JSON),
        Column("request_data", JSON), Column("approval_url", String), Column("status", String),
        Column("checker_id", BigInteger), Column("checker_role", String), Column("reason", String),
        Column("created_at", DateTime), Column("decided_at", DateTime))
    metadata.create_all(engine)
    monkeypatch.setattr(repo, "database", lambda _service: engine)
    monkeypatch.setattr(repo, "table", lambda _service, _name: Table("audit_pending_changes", MetaData(), autoload_with=engine))
    return engine


def test_maker_cannot_check_own_change(monkeypatch):
    engine = _store(monkeypatch)
    created = repo.create_pending_change("identity_org", "role", None, "CREATE", 10, "Maker", "ADMIN", None,
        None, {"code": "OPS"}, {"code": "OPS"}, "/roles", "new role")
    with pytest.raises(PermissionError, match="different employees"):
        repo.decide_pending_change(created["id"], 10, "ADMIN", True, None)
    with engine.connect() as connection:
        assert connection.scalar(select(Table("audit_pending_changes", MetaData(), autoload_with=engine).c.status)) == "PENDING"


def test_distinct_checker_can_approve_once(monkeypatch):
    _store(monkeypatch)
    created = repo.create_pending_change("identity_org", "role", None, "CREATE", 10, "Maker", "ADMIN", None,
        None, {"code": "OPS"}, {"code": "OPS"}, "/roles", "new role")
    decided = repo.decide_pending_change(created["id"], 11, "ADMIN", True, "Reviewed")
    assert decided["status"] == "APPROVED"
    with pytest.raises(ValueError, match="already been decided"):
        repo.decide_pending_change(created["id"], 12, "ADMIN", False, "duplicate")

def test_allocation_change_serializes_nested_database_snapshot(monkeypatch):
    _store(monkeypatch)
    day = date(2026, 12, 17)
    before = {"effective_from": day, "last_assignment_at": datetime(2026, 12, 17, 10, 30),
              "capacity_cap": 20, "weight": Decimal("1.25"), "effective_to": None}
    new = {"effective_from": day, "capacity_cap": 25}
    created = repo.create_pending_change("identity_org", "allocation_master", 3, "UPSERT", 10,
        "Maker", "ADMIN", None, before, new,
        {"resource": "team_member", "id": 3, "values": new}, "/allocation-masters/team_member", "Change capacity")
    saved = repo.get_pending_change(created["id"])
    assert saved["old_value"] == {"effective_from": "2026-12-17", "last_assignment_at": "2026-12-17T10:30:00",
                                  "capacity_cap": 20, "weight": 1.25, "effective_to": None}
    assert saved["new_value"]["effective_from"] == "2026-12-17"
    assert saved["request_data"]["values"] == {"effective_from": "2026-12-17", "capacity_cap": 25}
    assert saved["status"] == "PENDING"
    assert before["effective_from"] == day
    with pytest.raises(PermissionError):
        repo.decide_pending_change(created["id"], 10, "ADMIN", True, None)
    assert repo.decide_pending_change(created["id"], 11, "ADMIN", True, "Reviewed")["status"] == "APPROVED"


def test_pending_scope_lookup_filters_exact_role_and_action(monkeypatch):
    _store(monkeypatch)
    for role_id, url in ((1, "/api/org/roles/1/access-scope"), (1, "/api/org/roles/1"),
                         (2, "/api/org/roles/2/access-scope")):
        repo.create_pending_change("identity_org", "role", role_id, "UPDATE", 10, "Maker", "SUPER_ADMIN",
            None, {"access_scope": "BRANCH"}, {"access_scope": "ALL_BRANCHES"}, {}, url, "Scope update")
    items, total = repo.list_pending_changes({"module": "identity_org", "entity": "role", "entity_id": "1",
                                               "approval_url": "/api/org/roles/1/access-scope"}, 1, 50)
    assert total == 1
    assert items[0]["new_value"]["access_scope"] == "ALL_BRANCHES"
    assert items[0]["reason"] == "Scope update"
    repo.decide_pending_change(items[0]["id"], 11, "ADMIN", True, "Reviewed")
    assert repo.list_pending_changes({"module": "identity_org", "entity": "role", "entity_id": "1",
                                       "approval_url": "/api/org/roles/1/access-scope"}, 1, 50) == ([], 0)


def test_pending_scope_filter_api_preserves_authorization(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.modules.audit.api import router

    allowed = [False]
    monkeypatch.setattr(router, "has_role", lambda *_: allowed[0])
    seen = []
    monkeypatch.setattr(router, "list_pending_changes", lambda filters, page, size: (
        seen.append((filters, page, size)) or [], 0))
    app = FastAPI()
    app.include_router(router.create_router(lambda: 10))
    client = TestClient(app)
    params = {"module": "identity_org", "entity": "role", "entity_id": "1",
              "approval_url": "/api/org/roles/1/access-scope"}
    assert client.get("/api/audit/pending-changes", params=params).status_code == 403
    assert seen == []
    allowed[0] = True
    response = client.get("/api/audit/pending-changes", params=params)
    assert response.status_code == 200
    assert seen == [(params, 1, 50)]
