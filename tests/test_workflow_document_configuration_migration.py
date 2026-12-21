import importlib
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

def test_configuration_migration_is_idempotent():
    engine = create_engine("sqlite://")
    migration = importlib.import_module("app.modules.documents.migrations.versions.0004_workflow_configuration")
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            migration.upgrade()
        table = migration.NAME
        assert inspect(conn).has_table(table)
        assert any(c["column_names"] == ["product_code", "sub_product_code", "language", "version"]
                   for c in inspect(conn).get_unique_constraints(table))
