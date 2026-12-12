from sqlalchemy import create_engine, inspect, text

from app.shared.alembic_helpers import ensure_alembic_version_capacity


def test_alembic_version_table_is_created_with_room_for_long_revisions():
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        ensure_alembic_version_capacity(connection, "masters_alembic_version")
        column = next(item for item in inspect(connection).get_columns("masters_alembic_version")
                      if item["name"] == "version_num")
        assert column["type"].length == 128


def test_existing_alembic_revision_is_preserved():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE masters_alembic_version (version_num VARCHAR(32) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO masters_alembic_version VALUES ('masters_0002_workflow_templates')"))
    with engine.connect() as connection:
        ensure_alembic_version_capacity(connection, "masters_alembic_version")
        revision = connection.scalar(text("SELECT version_num FROM masters_alembic_version"))
        assert revision == "masters_0002_workflow_templates"
