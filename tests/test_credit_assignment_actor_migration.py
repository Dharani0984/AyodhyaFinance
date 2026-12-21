import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Integer, JSON, MetaData, String, Table, create_engine, inspect, text


MIGRATION_PATH = Path(__file__).resolve().parents[1] / (
    "backend/services/los/alembic/versions/0042_nullable_auto_credit_assignment_actor.py")
SPEC = importlib.util.spec_from_file_location("nullable_auto_credit_assignment_actor", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def test_migration_allows_audited_automatic_credit_assignments_without_fake_human_actor():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    cases = Table("application_details", metadata, Column("id", BigInteger, primary_key=True))
    assignments = Table("credit_assignments", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", BigInteger, ForeignKey("application_details.id"), nullable=False),
        Column("analyst_id", BigInteger, nullable=False), Column("assigned_by", BigInteger, nullable=False),
        Column("allocation_type", String(16), nullable=False),
        Column("reason", String(500)), Column("workload_snapshot", JSON, nullable=False),
        Column("assigned_at", DateTime, nullable=False))
    Index("ix_credit_assignments_analyst", assignments.c.analyst_id)
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(cases.insert().values(id=6))
        connection.execute(text("""INSERT INTO credit_assignments
            (id, application_id, analyst_id, assigned_by, allocation_type, reason, workload_snapshot, assigned_at)
            VALUES (10, 6, 35, 99, 'MANUAL', 'Preserve this', '{}', CURRENT_TIMESTAMP)"""))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
            MIGRATION.upgrade()
        assigned_by = next(column for column in inspect(connection).get_columns("credit_assignments")
            if column["name"] == "assigned_by")
        connection.execute(text("""INSERT INTO credit_assignments
            (application_id, analyst_id, assigned_by, allocation_type, reason, workload_snapshot, assigned_at)
            VALUES (6, 35, NULL, 'AUTO', 'Global stage-entry allocation', '{}', CURRENT_TIMESTAMP)"""))
        rows = connection.execute(text("SELECT assigned_by, allocation_type FROM credit_assignments ORDER BY id")).all()
        assert assigned_by["nullable"] is True
        assert rows == [(99, "MANUAL"), (None, "AUTO")]
        with Operations.context(MigrationContext.configure(connection)):
            with pytest.raises(RuntimeError, match="automatic rows exist"):
                MIGRATION.downgrade()
        assert connection.scalar(text("SELECT count(*) FROM credit_assignments")) == 2
        connection.execute(text("DELETE FROM credit_assignments WHERE allocation_type='AUTO'"))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.downgrade()
            MIGRATION.downgrade()
        info = inspect(connection)
        assert next(c for c in info.get_columns("credit_assignments") if c["name"] == "assigned_by")["nullable"] is False
        assert info.get_foreign_keys("credit_assignments")[0]["referred_table"] == "application_details"
        assert info.get_indexes("credit_assignments")[0]["name"] == "ix_credit_assignments_analyst"
        assert connection.execute(text("SELECT id, assigned_by, reason FROM credit_assignments")).one() == (10, 99, "Preserve this")
