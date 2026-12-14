import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import BigInteger, Column, DateTime, Integer, JSON, MetaData, String, Table, create_engine, inspect, text


MIGRATION_PATH = Path(__file__).resolve().parents[1] / (
    "backend/services/los/alembic/versions/0042_nullable_auto_credit_assignment_actor.py")
SPEC = importlib.util.spec_from_file_location("nullable_auto_credit_assignment_actor", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def test_migration_allows_audited_automatic_credit_assignments_without_fake_human_actor():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    assignments = Table("credit_assignments", metadata,
        Column("id", Integer, primary_key=True), Column("application_id", BigInteger, nullable=False),
        Column("analyst_id", BigInteger, nullable=False), Column("assigned_by", BigInteger, nullable=False),
        Column("allocation_type", String(16), nullable=False),
        Column("reason", String(500)), Column("workload_snapshot", JSON, nullable=False),
        Column("assigned_at", DateTime, nullable=False))
    metadata.create_all(engine)

    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        assigned_by = next(column for column in inspect(connection).get_columns("credit_assignments")
            if column["name"] == "assigned_by")
        connection.execute(text("""INSERT INTO credit_assignments
            (application_id, analyst_id, assigned_by, allocation_type, reason, workload_snapshot, assigned_at)
            VALUES (6, 35, NULL, 'AUTO', 'Global stage-entry allocation', '{}', CURRENT_TIMESTAMP)"""))
        row = connection.execute(text("SELECT assigned_by, allocation_type FROM credit_assignments")).one()

    assert assigned_by["nullable"] is True
    assert row == (None, "AUTO")
