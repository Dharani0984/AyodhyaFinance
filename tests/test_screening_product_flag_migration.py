import importlib.util
import json
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text


MIGRATION_PATH = Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0034_screening_product_flag.py"
SPEC = importlib.util.spec_from_file_location("screening_product_flag_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def _run_upgrade(connection):
    with Operations.context(MigrationContext.configure(connection)):
        MIGRATION.upgrade()


def test_migration_defaults_existing_products_to_enabled_and_preserves_explicit_choice():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE workflow_master (id INTEGER PRIMARY KEY, configuration JSON, revision INTEGER, updated_at DATETIME)"))
        connection.execute(text("CREATE TABLE workflow_master_versions (revision INTEGER PRIMARY KEY, configuration JSON, status TEXT, maker_id INTEGER, checker_id INTEGER, change_reason TEXT, created_at DATETIME, approved_at DATETIME)"))
        connection.execute(text("INSERT INTO workflow_master VALUES (1, '{\"products\": {\"P1\": {\"stages\": []}, \"P2\": {\"negative_list_enabled\": false}}}', 4, NULL)"))
        connection.execute(text("INSERT INTO workflow_master_versions VALUES (4, '{}', 'APPROVED', NULL, NULL, 'seed', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
        _run_upgrade(connection)
        config_text, revision = connection.execute(text("SELECT configuration, revision FROM workflow_master WHERE id=1")).one()
        # Raw SQL text queries return SQLite JSON columns as strings; production
        # access uses SQLAlchemy's JSON type, which returns a decoded object.
        config = json.loads(config_text) if isinstance(config_text, str) else config_text
        version_count = connection.scalar(text("SELECT count(*) FROM workflow_master_versions"))

    assert config["products"]["P1"]["negative_list_enabled"] is True
    assert config["products"]["P2"]["negative_list_enabled"] is False
    assert revision == 5
    assert version_count == 2
