import os
from pathlib import Path

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool

from app.shared.alembic_helpers import ensure_alembic_version_capacity

load_dotenv(Path(__file__).resolve().parents[4] / ".env")
url = os.getenv("MASTERS_DATABASE_URL") or os.environ["LOS_DATABASE_URL"]


if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, version_table="masters_alembic_version")
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        ensure_alembic_version_capacity(connection, "masters_alembic_version")
        context.configure(connection=connection, version_table="masters_alembic_version")
        with context.begin_transaction():
            context.run_migrations()
