import importlib
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def test_execution_mapping_upgrade_is_additive_and_recoverable():
    migration = importlib.import_module("app.modules.documents.migrations.versions.0003_execution_mappings")
    assert len(migration.revision) <= 32
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE documents_pack_versions (id INTEGER PRIMARY KEY, status TEXT)"))
        conn.execute(text("INSERT INTO documents_pack_versions VALUES (7, 'SIGNED')"))
        migration.op = Operations(MigrationContext.configure(conn))
        migration.upgrade()
        conn.execute(text("INSERT INTO documents_execution_mappings (product_code, execution_stage, language, version, template_ids, approval_status, maker_id, change_reason, created_at) VALUES ('PERSONAL_EMPLOYEE','POST_OPS','EN',1,'[1]','APPROVED',1,'mapping','2026-12-21')"))
        migration.upgrade()
        assert conn.execute(text("SELECT status FROM documents_pack_versions")).scalar_one() == "SIGNED"
        assert conn.execute(text("SELECT template_ids FROM documents_execution_mappings")).scalar_one() == "[1]"
        assert inspect(conn).get_unique_constraints("documents_execution_mappings")
