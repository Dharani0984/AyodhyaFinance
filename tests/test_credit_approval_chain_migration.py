import importlib.util
import json
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text

PATH=Path(__file__).resolve().parents[1]/'backend/services/los/alembic/versions/0038_hierarchical_credit_approval.py'
SPEC=importlib.util.spec_from_file_location('credit_approval_chain_migration',PATH)
MIGRATION=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def test_migration_creates_chain_and_draft_authority_matrix_without_activating_it():
    engine=create_engine('sqlite://')
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE policy_master (id INTEGER PRIMARY KEY AUTOINCREMENT, product_code VARCHAR(40), policy_key VARCHAR(80), version INTEGER, policy_value JSON, description VARCHAR(255), status VARCHAR(32), effective_from DATE, effective_to DATE, change_reason VARCHAR(500), created_by BIGINT, approved_by BIGINT, created_at DATETIME, approved_at DATETIME)'))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        inspector=__import__('sqlalchemy').inspect(connection)
        assert inspector.has_table('credit_approval_chain')
        assert inspector.has_table('credit_approval_delegations')
        row=connection.execute(text('SELECT policy_value, status FROM policy_master WHERE policy_key=:key'),{'key':'credit_approval_authority_matrix'}).one()
        value=json.loads(row.policy_value) if isinstance(row.policy_value,str) else row.policy_value
        assert row.status=='DRAFT_PENDING_APPROVAL'
        assert value['bands']==[
            {'role':'CREDIT_MANAGER','max_amount':300000},
            {'role':'REGIONAL_CREDIT','max_amount':1000000},
            {'role':'CHIEF_CREDIT_OFFICER','max_amount':None}]
