from datetime import date, datetime

from sqlalchemy import Column, Date, DateTime, Integer, JSON, MetaData, String, Table, create_engine, func, select

from app.modules.product_policy import public


def test_policy_snapshot_reconcile_copies_missing_rows_and_preserves_approval(monkeypatch):
    metadata = MetaData()
    source = Table("policy_master", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String),
        Column("policy_key", String), Column("version", Integer), Column("policy_value", JSON),
        Column("description", String), Column("status", String), Column("effective_from", Date),
        Column("effective_to", Date), Column("change_reason", String), Column("created_by", Integer),
        Column("approved_by", Integer), Column("created_at", DateTime), Column("approved_at", DateTime))
    target = Table("product_policy_policies", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String),
        Column("policy_key", String), Column("version", Integer), Column("policy_value", JSON),
        Column("description", String), Column("status", String), Column("effective_from", Date),
        Column("effective_to", Date), Column("created_by", Integer), Column("approved_by", Integer),
        Column("approved_at", DateTime))
    owner_db, reader_db = create_engine("sqlite://"), create_engine("sqlite://")
    source.metadata.create_all(owner_db)
    target.metadata.create_all(reader_db)
    stamp = datetime(2026, 12, 14, 10, 0)
    rows = [
        {"id": 155, "product_code": "PERSONAL_EMPLOYEE", "policy_key": "credit_rate_bands",
         "version": 1, "policy_value": {"bands": [{"min_amount": 10000, "max_amount": 500000,
             "min_score": 300, "max_score": 900, "annual_rate_pct": 24}]},
         "description": "Credit rate bands", "status": "APPROVED", "effective_from": date(2026, 12, 1),
         "effective_to": None, "change_reason": "approved", "created_by": 2, "approved_by": 3,
         "created_at": stamp, "approved_at": stamp},
        {"id": 156, "product_code": "PERSONAL_EMPLOYEE", "policy_key": "test_draft_policy",
         "version": 1, "policy_value": {"value": 1}, "description": "Test draft",
         "status": "DRAFT_PENDING_APPROVAL", "effective_from": date(2026, 12, 1),
         "effective_to": None, "change_reason": "draft", "created_by": 2, "approved_by": None,
         "created_at": stamp, "approved_at": None},
    ]
    with owner_db.begin() as connection:
        connection.execute(source.insert(), rows)
    with reader_db.begin() as connection:
        connection.execute(target.insert().values(
            id=155, product_code="PERSONAL_EMPLOYEE", policy_key="credit_rate_bands", version=1,
            policy_value={}, description="stale", status="DRAFT_PENDING_APPROVAL",
            effective_from=date(2026, 12, 1), created_by=2))

    monkeypatch.setattr(public, "database", lambda service: owner_db if service == "los" else reader_db)
    monkeypatch.setattr(public, "table", lambda service, name: source if service == "los" else target)

    result = public.reconcile_policy_snapshots()
    assert result == {"source_rows": 2, "inserted": 1, "updated": 1}
    with reader_db.connect() as connection:
        copied = connection.execute(select(target).order_by(target.c.id)).mappings().all()
    assert len(copied) == 2
    rate_policy = next(row for row in copied if row["policy_key"] == "credit_rate_bands")
    draft_policy = next(row for row in copied if row["policy_key"] == "test_draft_policy")
    assert rate_policy["status"] == "APPROVED"
    assert rate_policy["approved_by"] == 3
    assert rate_policy["policy_value"]["bands"][0]["annual_rate_pct"] == 24
    assert draft_policy["status"] == "DRAFT_PENDING_APPROVAL"

    # Re-running startup repair is safe and does not create extra versions.
    assert public.reconcile_policy_snapshots() == {"source_rows": 2, "inserted": 0, "updated": 2}
    with reader_db.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(target)) == 2
