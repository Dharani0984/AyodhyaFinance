import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


PATH = Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0039_event_driven_loan_numbers.py"
SPEC = importlib.util.spec_from_file_location("loan_number_migration", PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def _upgrade(connection):
    with Operations.context(MigrationContext.configure(connection)):
        MIGRATION.upgrade()


def test_loan_number_migration_adds_event_identity_and_prevents_edits_or_deletes():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""CREATE TABLE loan_numbers (
            id INTEGER PRIMARY KEY, loan_number VARCHAR(32) NOT NULL UNIQUE,
            application_id BIGINT NOT NULL UNIQUE, branch_id BIGINT NOT NULL,
            product_code VARCHAR(40) NOT NULL, year_2 VARCHAR(2) NOT NULL,
            sequence_no BIGINT NOT NULL, status VARCHAR(12) NOT NULL,
            generated_at DATETIME NOT NULL, approved_by BIGINT NOT NULL,
            voided_at DATETIME, void_reason VARCHAR(500),
            UNIQUE(branch_id, product_code, year_2, sequence_no))"""))
        connection.execute(text("CREATE TABLE loan_number_counters (series_key VARCHAR(80) PRIMARY KEY, year_2 VARCHAR(2) NOT NULL, next_sequence BIGINT NOT NULL)"))
        connection.execute(text("INSERT INTO loan_numbers VALUES (1, 'AF2600001', 7, 1, 'P1', '26', 1, 'ACTIVE', CURRENT_TIMESTAMP, 99, NULL, NULL)"))
        _upgrade(connection)
        columns = {column["name"] for column in inspect(connection).get_columns("loan_numbers")}
        assert connection.scalar(text("SELECT next_sequence FROM loan_number_counters WHERE series_key='GLOBAL:year:26'")) == 2
        assert "generated_event_id" in columns
        connection.execute(text("CREATE TABLE application_details (id INTEGER PRIMARY KEY, customer_id BIGINT)"))
        connection.execute(text("INSERT INTO application_details VALUES (7, 123)"))
        spec = importlib.util.spec_from_file_location("customer_link_migration", PATH.with_name("0052_loan_customer_identity.py"))
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
        assert connection.execute(text("SELECT loan_number, customer_id FROM loan_numbers")).one() == ("AF2600001", 123)
        with pytest.raises(Exception):
            connection.execute(text("UPDATE loan_numbers SET customer_id=777 WHERE id=1"))
        connection.execute(text("UPDATE loan_numbers SET status='VOID', void_reason='Case cancelled', voided_at=CURRENT_TIMESTAMP WHERE id=1"))
        with pytest.raises(Exception):
            connection.execute(text("UPDATE loan_numbers SET loan_number='EDITED' WHERE id=1"))
        with pytest.raises(Exception):
            connection.execute(text("UPDATE loan_numbers SET status='ACTIVE' WHERE id=1"))
        with pytest.raises(Exception):
            connection.execute(text("DELETE FROM loan_numbers WHERE id=1"))

