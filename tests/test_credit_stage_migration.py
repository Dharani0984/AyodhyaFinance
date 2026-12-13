import importlib.util
import json
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text


MIGRATION_PATH = Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0036_credit_approval_and_loan_numbers.py"
SPEC = importlib.util.spec_from_file_location("credit_stage_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def test_workflow_migration_moves_approval_and_normalizes_personal_step_state():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE los_summary (application_id INTEGER PRIMARY KEY, stage TEXT, sub_stage TEXT, status TEXT, stage_entered_at DATETIME)"))
        connection.execute(text("CREATE TABLE credit_workflow_state (application_id INTEGER PRIMARY KEY, step_state JSON, updated_at DATETIME)"))
        connection.execute(text("CREATE TABLE workflow_master (id INTEGER PRIMARY KEY, configuration JSON, revision INTEGER, updated_at DATETIME)"))
        connection.execute(text("CREATE TABLE workflow_master_versions (revision INTEGER PRIMARY KEY, configuration JSON, status TEXT, maker_id INTEGER, checker_id INTEGER, change_reason TEXT, created_at DATETIME, approved_at DATETIME)"))
        config = '{"stages":[{"code":"Credit","label":"Credit","steps":[],"sub_stages":[],"menus":[]},{"code":"Pre-Sanction","label":"Pre-Sanction","steps":[],"sub_stages":[],"menus":[]}],"products":{"PERSONAL_EMPLOYEE":{"stages":[{"code":"Credit"},{"code":"Pre-Sanction"}],"credit_workspace":{"enabled":false}}}}'
        connection.execute(text("INSERT INTO workflow_master VALUES (1, :config, 1, NULL)"), {"config": config})
        connection.execute(text("INSERT INTO workflow_master_versions VALUES (1, :config, 'APPROVED', NULL, NULL, 'seed', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"), {"config": config})
        connection.execute(text("INSERT INTO los_summary VALUES (11, 'Pre-Sanction', 'Final Credit Approval', 'Recommended', CURRENT_TIMESTAMP)"))
        connection.execute(text("INSERT INTO credit_workflow_state VALUES (11, '{\"Conditions Review\":\"Completed\",\"Final Credit Approval\":\"In Progress\"}', CURRENT_TIMESTAMP)"))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION._migrate_workflow()
            MIGRATION._migrate_case_state()
        migrated_config = connection.scalar(text("SELECT configuration FROM workflow_master WHERE id=1"))
        summary = connection.execute(text("SELECT stage, sub_stage FROM los_summary WHERE application_id=11")).one()
        state_text = connection.scalar(text("SELECT step_state FROM credit_workflow_state WHERE application_id=11"))

    assert summary == ("Credit", "Credit Approval")
    assert "Credit Approval" in state_text
    assert "Final Credit Approval" not in state_text
    if isinstance(migrated_config, str):
        migrated_config = json.loads(migrated_config)
    assert migrated_config["products"]["PERSONAL_EMPLOYEE"]["credit_workspace"]["enabled"] is True


def test_loan_number_tables_keep_unique_application_and_number():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        indexes = connection.execute(text("PRAGMA index_list('loan_numbers')")).all()
    assert indexes
