import os
from pathlib import Path

from dotenv import load_dotenv

from alembic import context
from sqlalchemy import Column, MetaData, PrimaryKeyConstraint, String, Table, create_engine, inspect, pool


load_dotenv(Path(__file__).resolve().parents[3] / '.env')

url = os.environ["LOS_DATABASE_URL"]


def ensure_version_table_capacity(connection):
    """Allow this repository's long revision IDs on MySQL/MariaDB.

    Alembic defaults ``version_num`` to VARCHAR(32), while existing LOS
    revision identifiers are longer. Widen only Alembic's metadata table;
    this does not change any application data or migration revision.
    """
    inspector = inspect(connection)
    if not inspector.has_table("alembic_version"):
        metadata = MetaData()
        Table(
            "alembic_version", metadata,
            Column("version_num", String(128), nullable=False, autoincrement=False),
            PrimaryKeyConstraint("version_num", name="alembic_version_pkc"),
        ).create(connection)
        connection.commit()
        return

    if connection.dialect.name in {"mysql", "mariadb"}:
        version_column = next((column for column in inspector.get_columns("alembic_version")
                               if column["name"] == "version_num"), None)
        length = getattr(version_column.get("type"), "length", None) if version_column else None
        if length is not None and length < 128:
            connection.exec_driver_sql(
                "ALTER TABLE alembic_version MODIFY version_num VARCHAR(128) NOT NULL"
            )
            connection.commit()


if context.is_offline_mode():
    context.configure(url=url, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        ensure_version_table_capacity(connection)
        # Reflection of an existing version table autobegins a transaction.
        # Finish that metadata transaction before Alembic takes ownership;
        # otherwise DML and revision updates can be rolled back on close.
        connection.commit()
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
