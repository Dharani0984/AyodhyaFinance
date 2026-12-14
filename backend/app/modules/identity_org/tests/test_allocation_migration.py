import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from app.shared.db import IDENTITY_TABLES

PATH = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0006_global_allocation_teams.py"
spec = importlib.util.spec_from_file_location("allocation_identity_migration", PATH)
MIGRATION = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MIGRATION)


def test_identity_allocation_tables_use_identity_prefix_and_reference_existing_users():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE identity_users (id INTEGER PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(connection)):
            MIGRATION.upgrade()
        inspector = inspect(connection)
        assert {"identity_allocation_teams", "identity_team_members", "identity_stage_team_map"} <= set(inspector.get_table_names())
        team_fks = inspector.get_foreign_keys("identity_team_members")
        assert any(item["referred_table"] == "identity_allocation_teams" for item in team_fks)
        member_fks = inspector.get_foreign_keys("identity_team_members")
        assert any(item["referred_table"] == "identity_users" for item in member_fks)


def test_allocation_table_lookup_uses_the_migrated_identity_prefixes():
    assert IDENTITY_TABLES["allocation_teams"] == "identity_allocation_teams"
    assert IDENTITY_TABLES["team_members"] == "identity_team_members"
    assert IDENTITY_TABLES["stage_team_map"] == "identity_stage_team_map"
