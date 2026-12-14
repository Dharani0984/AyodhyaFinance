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
