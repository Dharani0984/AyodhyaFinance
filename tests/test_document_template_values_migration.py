import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "backend/app/modules/documents/migrations/versions/0002_application_template_values.py"
)


def test_document_template_values_migration_recovers_after_nontransactional_ddl():
    spec = importlib.util.spec_from_file_location("document_template_values_migration", MIGRATION_PATH)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    assert len(migration.revision) <= 32

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        migration.op = Operations(MigrationContext.configure(connection))
        migration.upgrade()
        # Re-running covers a failed MySQL migration where DDL completed but
        # Alembic could not persist the revision number.
        migration.upgrade()

        inspector = inspect(connection)
        assert inspector.has_table("documents_application_template_values")
        assert "ix_documents_app_template_values_application" in {
            item["name"] for item in inspector.get_indexes("documents_application_template_values")
        }

