import importlib.util
from datetime import datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import mysql

PATH = Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0047_document_mapping_revisions.py"
SPEC = importlib.util.spec_from_file_location("document_mapping_revisions", PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)

TABLE = "product_document_mapping_revisions"
INDEX = "ix_product_document_mapping_status"
DDL = f"""CREATE TABLE {TABLE} (
    id INTEGER NOT NULL PRIMARY KEY,
    product_code VARCHAR(40) NOT NULL,
    sub_product_code VARCHAR(40) NOT NULL,
    revision INTEGER NOT NULL,
    source_product_version_id BIGINT NOT NULL REFERENCES product_versions (id),
    status VARCHAR(32) NOT NULL,
    items JSON NOT NULL,
    previous_items JSON NOT NULL,
    maker_id BIGINT NOT NULL,
    checker_id BIGINT,
    change_reason VARCHAR(500) NOT NULL,
    decision_reason VARCHAR(500),
    created_at DATETIME NOT NULL,
    decided_at DATETIME,
    effective_from DATE,
    CONSTRAINT uq_product_document_mapping_revision UNIQUE (product_code, sub_product_code, revision)
)"""


def _upgrade(connection):
    with Operations.context(MigrationContext.configure(connection)):
        MIGRATION.upgrade()


def _create_base(connection):
    connection.exec_driver_sql("PRAGMA foreign_keys=ON")
    connection.exec_driver_sql("CREATE TABLE product_versions (id BIGINT PRIMARY KEY)")
    connection.exec_driver_sql("INSERT INTO product_versions (id) VALUES (1)")


def _seed_mapping(connection, version_id=1):
    table = sa.Table(TABLE, sa.MetaData(), autoload_with=connection)
    connection.execute(table.insert().values(
        id=91, product_code="PERSONAL_EMPLOYEE", sub_product_code="STANDARD",
        revision=1, source_product_version_id=version_id, status="APPROVED",
        items=[{"document_code": "PAN"}], previous_items=[], maker_id=7,
        checker_id=8, change_reason="Existing record", created_at=datetime(2026, 1, 1),
    ))
    return table


def _assert_schema(connection):
    inspector = sa.inspect(connection)
    assert inspector.get_pk_constraint(TABLE)["constrained_columns"] == ["id"]
    assert any(key["referred_table"] == "product_versions"
               and key["constrained_columns"] == ["source_product_version_id"]
               and key["referred_columns"] == ["id"]
               for key in inspector.get_foreign_keys(TABLE))
    assert any(key["column_names"] == ["product_code", "sub_product_code", "revision"]
               for key in inspector.get_unique_constraints(TABLE))
    assert [index["column_names"] for index in inspector.get_indexes(TABLE)
            if index["name"] == INDEX] == [["product_code", "sub_product_code", "status"]]


@pytest.mark.parametrize("existing", ["none", "table_only", "table_and_index"])
def test_upgrade_recovers_without_changing_existing_rows(existing):
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        _create_base(connection)
        if existing != "none":
            connection.exec_driver_sql(DDL)
            table = _seed_mapping(connection)
            before = connection.execute(sa.select(table)).mappings().one()
            if existing == "table_and_index":
                connection.exec_driver_sql(f"CREATE INDEX {INDEX} ON {TABLE} (product_code, sub_product_code, status)")
        _upgrade(connection)
        _upgrade(connection)
        _assert_schema(connection)
        if existing != "none":
            assert connection.execute(sa.select(table)).mappings().one() == before


@pytest.mark.parametrize("ddl,wrong_index,error", [
    (DDL.replace("    effective_from DATE,\n", ""), False, "missing column effective_from"),
    (DDL.replace("items JSON NOT NULL", "items TEXT NOT NULL", 1), False, "incompatible type for items"),
    (DDL.replace("maker_id BIGINT NOT NULL", "maker_id BIGINT"), False, "incompatible nullability for maker_id"),
    (DDL.replace(" REFERENCES product_versions (id)", ""), False, "missing foreign key"),
    (DDL.replace(",\n    CONSTRAINT uq_product_document_mapping_revision UNIQUE (product_code, sub_product_code, revision)", ""), False, "missing unique"),
    (DDL, True, "incompatible index"),
])
def test_incompatible_existing_schema_fails_before_mutating_table(ddl, wrong_index, error):
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        _create_base(connection)
        connection.exec_driver_sql(ddl)
        if wrong_index:
            connection.exec_driver_sql(f"CREATE INDEX {INDEX} ON {TABLE} (status)")
        connection.exec_driver_sql(f"""INSERT INTO {TABLE}
            (id, product_code, sub_product_code, revision, source_product_version_id, status,
             items, previous_items, maker_id, change_reason, created_at)
            VALUES (91, 'PERSONAL_EMPLOYEE', 'STANDARD', 1, 1, 'APPROVED',
                    '[]', '[]', 7, 'Existing record', '2026-01-01')""")
        before = connection.exec_driver_sql("SELECT sql FROM sqlite_master ORDER BY name").all()
        original = connection.exec_driver_sql(f"SELECT * FROM {TABLE}").all()
        with pytest.raises(RuntimeError, match=error):
            _upgrade(connection)
        assert connection.exec_driver_sql("SELECT sql FROM sqlite_master ORDER BY name").all() == before
        assert connection.exec_driver_sql(f"SELECT * FROM {TABLE}").all() == original


def test_real_alembic_upgrade_resumes_0047_and_applies_current_head(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'los.db'}"
    monkeypatch.setenv("LOS_DATABASE_URL", url)
    config = Config("backend/services/los/alembic.ini")
    command.upgrade(config, MIGRATION.down_revision)
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        connection.exec_driver_sql(DDL)
        version_id = connection.scalar(sa.text("SELECT min(id) FROM product_versions"))
        table = _seed_mapping(connection, version_id)
        original = connection.execute(sa.select(table)).mappings().one()
        master = sa.Table("workflow_master", sa.MetaData(), autoload_with=connection)
        versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=connection)
        row = connection.execute(sa.select(master).where(master.c.id == 1)).mappings().one()
        old_config = row["configuration"]
        flow = old_config["products"]["PERSONAL_EMPLOYEE"]
        sanction = next(stage for stage in flow["stages"] if stage["label"] == "Sanction")
        acceptance = next(step for step in sanction["steps"] if step["label"] == "Customer Acceptance")
        acceptance["owner_role"] = "OPS"
        connection.execute(master.update().where(master.c.id == 1).values(configuration=old_config))
        old_revision = row["revision"]
        old_history = connection.scalar(sa.select(sa.func.count()).select_from(versions))
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with engine.connect() as connection:
        _assert_schema(connection)
        assert connection.execute(sa.select(table)).mappings().one() == original
        assert connection.scalar(sa.text("SELECT version_num FROM alembic_version")) == "0051_simple_documents_master"
        assert "master_config" in {column["name"] for column in sa.inspect(connection).get_columns("document_checklist_versions")}
        assert "tat_pause_windows" in {column["name"] for column in sa.inspect(connection).get_columns("application_queries")}
        for name in ("application_documents", "application_stage_documents"):
            assert "party_reference" in {column["name"] for column in sa.inspect(connection).get_columns(name)}
        row = connection.execute(sa.select(master).where(master.c.id == 1)).mappings().one()
        sanction = next(stage for stage in row["configuration"]["products"]["PERSONAL_EMPLOYEE"]["stages"]
                        if stage["label"] == "Sanction")
        assert next(step for step in sanction["steps"] if step["label"] == "Customer Acceptance")["owner_role"] == "SANCTION"
        assert row["revision"] > old_revision
        assert connection.scalar(sa.select(sa.func.count()).select_from(versions)) == old_history + 1


@pytest.mark.parametrize("autoincrement,unique_key_length,expected_error", [
    (True, None, None),
    (False, None, "AUTO_INCREMENT"),
    (True, {"product_code": 10}, "missing unique"),
])
def test_mysql_reflected_schema_validation(monkeypatch, autoincrement, unique_key_length, expected_error):
    """Exercise native MySQL reflection type classes and index metadata."""
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        _create_base(connection)
        connection.exec_driver_sql(DDL)
        inspector = sa.inspect(connection)
        columns = inspector.get_columns(TABLE)
        for column in columns:
            type_ = column["type"]
            if column["name"] == "id":
                column.update(type=mysql.BIGINT(), autoincrement=autoincrement)
            elif isinstance(type_, sa.BigInteger):
                column["type"] = mysql.BIGINT()
            elif isinstance(type_, sa.Integer):
                column["type"] = mysql.INTEGER()
            elif isinstance(type_, sa.String):
                column["type"] = mysql.VARCHAR(type_.length)
            elif isinstance(type_, sa.JSON):
                column["type"] = mysql.JSON()
            elif isinstance(type_, sa.DateTime):
                column["type"] = mysql.DATETIME()
            elif isinstance(type_, sa.Date):
                column["type"] = mysql.DATE()
        unique_index = {"name": "uq_product_document_mapping_revision", "unique": True,
                        "column_names": MIGRATION.REVISION_COLUMNS,
                        "dialect_options": {"mysql_length": unique_key_length}}
        monkeypatch.setattr(inspector, "get_columns", lambda name: columns)
        monkeypatch.setattr(inspector, "get_unique_constraints", lambda name: [])
        monkeypatch.setattr(inspector, "get_indexes", lambda name: [unique_index])
        if expected_error:
            with pytest.raises(RuntimeError, match=expected_error):
                MIGRATION._validate_existing_table(inspector, mysql.dialect())
        else:
            assert not MIGRATION._validate_existing_table(inspector, mysql.dialect())
