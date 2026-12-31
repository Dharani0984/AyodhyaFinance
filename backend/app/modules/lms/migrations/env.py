"""Independent LMS migration context."""
import os
from pathlib import Path

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool

load_dotenv(Path(__file__).resolve().parents[4] / ".env")
url = os.environ["LMS_DATABASE_URL"]

if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, version_table="lms_alembic_version")
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, version_table="lms_alembic_version")
        with context.begin_transaction():
            context.run_migrations()
