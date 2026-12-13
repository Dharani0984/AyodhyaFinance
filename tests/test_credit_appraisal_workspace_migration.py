import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


MIGRATION_PATH = Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0037_credit_appraisal_workspace.py"
SPEC = importlib.util.spec_from_file_location("credit_appraisal_workspace_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def test_cam_workspace_migration_preserves_appraisals_and_adds_pdf_and_draft_storage():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
        connection.execute(text("""CREATE TABLE credit_appraisals (
            id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL, version INTEGER NOT NULL,
            original_values JSON NOT NULL, assessed_values JSON NOT NULL, bank_analysis JSON NOT NULL,
            bureau_summary JSON NOT NULL, eligibility JSON NOT NULL, recommendation JSON NOT NULL,
            credit_memo JSON NOT NULL, comments JSON NOT NULL, status TEXT NOT NULL,
            created_by INTEGER NOT NULL, created_at DATETIME NOT NULL)"""))
        connection.execute(text("INSERT INTO application_details VALUES (8)"))
        connection.execute(text("""INSERT INTO credit_appraisals VALUES
            (3, 8, 1, '{}', '{}', '{}', '{}', '{}', '{}', '{}', '[]', 'SUBMITTED', 5, CURRENT_TIMESTAMP)"""))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        columns = {row["name"] for row in inspect(connection).get_columns("credit_appraisals")}
        draft_exists = inspect(connection).has_table("credit_appraisal_drafts")
        appraisal = connection.execute(text("SELECT application_id, version, status FROM credit_appraisals WHERE id=3")).one()

    assert {"memo_pdf", "memo_pdf_sha256"}.issubset(columns)
    assert draft_exists
    assert appraisal == (8, 1, "SUBMITTED")
