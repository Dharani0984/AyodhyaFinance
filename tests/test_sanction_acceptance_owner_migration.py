import importlib.util
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa

from app.modules.los.services.post_sanction_rules import sanction_workflow_owner_fix

PATH = Path(__file__).resolve().parents[1] / "backend/services/los/alembic/versions/0048_sanction_acceptance_owner.py"
SPEC = importlib.util.spec_from_file_location("sanction_acceptance_owner", PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def legacy_flow():
    return {"post_sanction_workflow": {"enabled": True}, "stages": [
        {"label": "Sanction", "steps": [
            {"label": "Sanction Decision", "owner_role": "SANCTION"},
            {"label": "Sanction Order + KFS", "owner_role": "SANCTION"},
            {"label": "Customer Acceptance", "owner_role": "OPS", "mandatory": True},
        ]},
        {"label": "Post-Ops", "steps": [{"label": "Agreement Generation", "owner_role": "POSTOPS"}]},
    ]}


def test_runtime_repair_preserves_other_steps_and_original_configuration():
    original = legacy_flow()
    expected = deepcopy(original)
    expected["stages"][0]["steps"][2]["owner_role"] = "SANCTION"
    assert sanction_workflow_owner_fix(original) == expected
    assert original == legacy_flow()
    assert sanction_workflow_owner_fix(expected) == expected
    custom = legacy_flow()
    custom["stages"][0]["steps"][2]["owner_role"] = "SANCTION_CHECKER"
    assert sanction_workflow_owner_fix(custom) == custom
    disabled = legacy_flow()
    disabled["post_sanction_workflow"]["enabled"] = False
    assert sanction_workflow_owner_fix(disabled) == disabled


def test_migration_repairs_active_master_without_changing_prior_versions_or_cases():
    engine = sa.create_engine("sqlite://")
    meta = sa.MetaData()
    master = sa.Table("workflow_master", meta, sa.Column("id", sa.Integer, primary_key=True),
                      sa.Column("configuration", sa.JSON), sa.Column("revision", sa.Integer),
                      sa.Column("updated_at", sa.DateTime))
    versions = sa.Table("workflow_master_versions", meta, sa.Column("revision", sa.Integer, primary_key=True),
                        sa.Column("configuration", sa.JSON), sa.Column("status", sa.String),
                        sa.Column("maker_id", sa.Integer), sa.Column("checker_id", sa.Integer),
                        sa.Column("change_reason", sa.String), sa.Column("created_at", sa.DateTime),
                        sa.Column("approved_at", sa.DateTime))
    meta.create_all(engine)
    config = {"products": {"PERSONAL_EMPLOYEE": legacy_flow(), "OTHER": {"stages": []}}}
    stamp = datetime(2026, 1, 1)
    with engine.begin() as connection:
        connection.execute(master.insert().values(id=1, configuration=config, revision=7, updated_at=stamp))
        connection.execute(versions.insert().values(revision=7, configuration=config, status="APPROVED"))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
            MIGRATION.upgrade()
        row = connection.execute(sa.select(master)).mappings().one()
        assert row["revision"] == 8
        assert row["configuration"]["products"]["PERSONAL_EMPLOYEE"] == sanction_workflow_owner_fix(legacy_flow())
        assert row["configuration"]["products"]["OTHER"] == config["products"]["OTHER"]
        history = connection.execute(sa.select(versions).order_by(versions.c.revision)).mappings().all()
        assert len(history) == 2 and history[0]["configuration"] == config
        assert history[1]["status"] == "APPROVED"
        assert history[1]["configuration"] == row["configuration"]
