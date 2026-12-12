"""Small helpers for databases used by Alembic migrations."""
import re

from sqlalchemy import Column, MetaData, PrimaryKeyConstraint, String, Table, inspect


def ensure_alembic_version_capacity(connection, version_table, capacity=128):
    """Create or widen Alembic's version table without touching app data."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", version_table):
        raise ValueError("Invalid Alembic version table name")

    inspector = inspect(connection)
    if not inspector.has_table(version_table):
        metadata = MetaData()
        Table(
            version_table, metadata,
            Column("version_num", String(capacity), nullable=False, autoincrement=False),
            PrimaryKeyConstraint("version_num", name=f"{version_table}_pkc"),
        ).create(connection)
        connection.commit()
        return

    if connection.dialect.name in {"mysql", "mariadb"}:
        column = next((item for item in inspector.get_columns(version_table)
                       if item["name"] == "version_num"), None)
        length = getattr(column.get("type"), "length", None) if column else None
        if length is not None and length < capacity:
            connection.exec_driver_sql(
                f"ALTER TABLE {version_table} MODIFY version_num VARCHAR({capacity}) NOT NULL"
            )
            connection.commit()
