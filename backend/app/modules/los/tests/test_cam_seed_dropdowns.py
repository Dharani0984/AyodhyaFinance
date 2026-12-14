from datetime import date, datetime

from sqlalchemy import (Boolean, Column, Date, DateTime, Integer, JSON, MetaData, String,
                        Table, create_engine, select)

from ayodhya.seed import SEED_COUNTS, seed_credit_dropdown_data


def test_credit_dropdown_seed_is_idempotent_and_routes_remain_draft():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    reasons = Table("reason_codes", metadata,
        Column("id", Integer, primary_key=True), Column("code", String), Column("reason_type", String),
        Column("text", String), Column("stage", String), Column("effective_from", Date),
        Column("effective_to", Date), Column("status", String), Column("deleted_at", DateTime),
        Column("needs_review", Boolean), Column("created_by", Integer), Column("updated_by", Integer),
        Column("created_at", DateTime), Column("updated_at", DateTime))
    policies = Table("policy_master", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String), Column("policy_key", String),
        Column("version", Integer), Column("policy_value", JSON), Column("description", String),
        Column("status", String), Column("effective_from", Date), Column("effective_to", Date),
        Column("change_reason", String), Column("created_by", Integer), Column("approved_by", Integer),
        Column("created_at", DateTime), Column("approved_at", DateTime))
    metadata.create_all(engine)
    stamp = datetime(2026, 12, 14, 10)
    SEED_COUNTS.update(created=0, updated=0, skipped=0)

    for _ in range(2):
        with engine.begin() as connection:
            seed_credit_dropdown_data(connection, connection, reasons, policies, stamp)

    with engine.connect() as connection:
        reason_rows = connection.execute(select(reasons)).mappings().all()
        matrix_rows = connection.execute(select(policies)).mappings().all()
    assert len(reason_rows) == 5
    assert {row["status"] for row in matrix_rows} == {"DRAFT_PENDING_APPROVAL"}
    assert len(matrix_rows) == 1
    assert {rule["deviation_type"] for rule in matrix_rows[0]["policy_value"]["rules"]} == {
        "BUREAU", "EMPLOYMENT", "FOIR"}
    assert SEED_COUNTS["created"] == 6
    assert SEED_COUNTS["skipped"] == 6


def test_credit_dropdown_seed_supplements_incomplete_approved_matrix_without_editing_it():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    reasons = Table("reason_codes", metadata,
        Column("id", Integer, primary_key=True), Column("code", String), Column("reason_type", String),
        Column("text", String), Column("stage", String), Column("effective_from", Date),
        Column("effective_to", Date), Column("status", String), Column("deleted_at", DateTime),
        Column("needs_review", Boolean), Column("created_by", Integer), Column("updated_by", Integer),
        Column("created_at", DateTime), Column("updated_at", DateTime))
    policies = Table("policy_master", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String), Column("policy_key", String),
        Column("version", Integer), Column("policy_value", JSON), Column("description", String),
        Column("status", String), Column("effective_from", Date), Column("effective_to", Date),
        Column("change_reason", String), Column("created_by", Integer), Column("approved_by", Integer),
        Column("created_at", DateTime), Column("approved_at", DateTime))
    metadata.create_all(engine)
    approved_matrix = {"rules": [{"deviation_type": "FOIR", "max_amount": 300000,
        "max_count": 3, "role": "CREDIT_MANAGER"}]}
    stamp = datetime(2026, 12, 14, 10)
    with engine.begin() as connection:
        connection.execute(policies.insert().values(product_code="PERSONAL_EMPLOYEE",
            policy_key="credit_deviation_approval_matrix", version=1, policy_value=approved_matrix,
            description="Business approved", status="APPROVED", effective_from=date.today(),
            effective_to=None, change_reason="Approved", created_by=1, approved_by=2,
            created_at=stamp, approved_at=stamp))
        SEED_COUNTS.update(created=0, updated=0, skipped=0)
        seed_credit_dropdown_data(connection, connection, reasons, policies, stamp)
        seed_credit_dropdown_data(connection, connection, reasons, policies, stamp)
        rows = connection.execute(select(policies).order_by(policies.c.version)).mappings().all()
    assert len(rows) == 2
    assert rows[0]["status"] == "APPROVED"
    assert rows[0]["policy_value"] == approved_matrix
    assert rows[1]["status"] == "DRAFT_PENDING_APPROVAL"
    assert {rule["deviation_type"] for rule in rows[1]["policy_value"]["rules"]} == {"BUREAU", "EMPLOYMENT"}
