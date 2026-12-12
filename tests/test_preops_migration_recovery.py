import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


MIGRATION_PATH = (Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0033_preops_workspaces.py")
SPEC = importlib.util.spec_from_file_location("preops_workspaces_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def _run_upgrade(connection):
    context = MigrationContext.configure(connection)
    with Operations.context(context):
        MIGRATION.upgrade()


def _create_base_tables(connection):
    connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
    connection.execute(text("CREATE TABLE application_queries (id INTEGER PRIMARY KEY, status VARCHAR(20))"))


def test_preops_migration_creates_tables_and_columns_on_fresh_schema():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        _create_base_tables(connection)
        _run_upgrade(connection)
        state_columns = {column["name"] for column in inspect(connection).get_columns("preops_case_state")}
        query_columns = {column["name"] for column in inspect(connection).get_columns("application_queries")}

    assert {"kyc_consent", "kyc_results", "screening", "completed_steps", "updated_by", "updated_at"} <= state_columns
    assert {"linked_field", "linked_document_id", "reason_code", "due_at", "tat_paused_at", "tat_pause_seconds"} <= query_columns


def test_preops_migration_resumes_after_partial_mysql_ddl_without_dropping_rows():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        _create_base_tables(connection)
        connection.execute(text("""CREATE TABLE preops_case_state (
            application_id BIGINT PRIMARY KEY, kyc_consent JSON NOT NULL,
            kyc_results JSON NOT NULL, screening JSON NOT NULL,
            completed_steps JSON NOT NULL, updated_by BIGINT NOT NULL, updated_at DATETIME NOT NULL
        )"""))
        connection.execute(text("INSERT INTO application_details (id) VALUES (73)"))
        connection.execute(text("INSERT INTO preops_case_state VALUES (73, '{}', '{}', '{}', '[]', 7, '2026-12-12 12:00:00')"))
        connection.execute(text("ALTER TABLE application_queries ADD COLUMN linked_field VARCHAR(120)"))
        _run_upgrade(connection)
        preserved = connection.scalar(text("SELECT application_id FROM preops_case_state WHERE application_id=73"))
        query_columns = {column["name"] for column in inspect(connection).get_columns("application_queries")}

    assert preserved == 73
    assert {"linked_field", "linked_document_id", "reason_code", "due_at", "tat_paused_at", "tat_pause_seconds"} <= query_columns
