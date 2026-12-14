import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


MIGRATION_PATH = (Path(__file__).resolve().parents[1] /
    "backend/services/los/alembic/versions/0041_versioned_cam_tab_drafts.py")
SPEC = importlib.util.spec_from_file_location("versioned_cam_tab_drafts", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def _upgrade(connection):
    with Operations.context(MigrationContext.configure(connection)):
        MIGRATION.upgrade()


def test_versioned_cam_draft_migration_copies_existing_tab_values_and_status_once():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
        connection.execute(text("""CREATE TABLE credit_appraisals (
            id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL, version INTEGER NOT NULL)"""))
        connection.execute(text("""CREATE TABLE credit_appraisal_drafts (
            application_id INTEGER PRIMARY KEY, payload JSON NOT NULL, completed_tabs JSON NOT NULL,
            updated_by INTEGER NOT NULL, updated_at DATETIME NOT NULL)"""))
        connection.execute(text("INSERT INTO application_details VALUES (8)"))
        connection.execute(text("INSERT INTO credit_appraisals VALUES (3, 8, 2)"))
        legacy = connection.exec_driver_sql(
            "INSERT INTO credit_appraisal_drafts VALUES (?, ?, ?, ?, ?)",
            (8, '{"applicant":{"analyst_remarks":"old saved notes"},"risks":{"risks":"reviewed risks","mitigants":"stable income"}}',
             '["applicant","risks"]', 7, "2026-12-14 10:00:00"))
        assert legacy.rowcount == 1

        _upgrade(connection)
        _upgrade(connection)
        assert inspect(connection).has_table("credit_appraisal_draft_heads")
        assert inspect(connection).has_table("credit_appraisal_tab_drafts")
        head = connection.execute(text("SELECT current_version, status FROM credit_appraisal_draft_heads WHERE application_id=8")).one()
        rows = connection.execute(text("""SELECT cam_version, tab_code, payload, is_complete
            FROM credit_appraisal_tab_drafts WHERE application_id=8 ORDER BY tab_code""")).all()

    assert head == (3, "DRAFT")
    assert rows == [
        (3, "applicant", '{"analyst_remarks": "old saved notes"}', 1),
        (3, "risks", '{"risks": "reviewed risks", "mitigants": "stable income"}', 1),
    ]
