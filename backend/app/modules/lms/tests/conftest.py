from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, MetaData

from app.modules.lms.repositories import boarding


@pytest.fixture
def lms_db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'lms.db'}"
    monkeypatch.setenv("LMS_DATABASE_URL", url)
    monkeypatch.setenv("ENVIRONMENT", "test")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "lms_0001_baseline")
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    engine = create_engine(url)
    metadata = MetaData()
    metadata.reflect(engine)
    monkeypatch.setattr(boarding, "database", lambda _: engine)
    monkeypatch.setattr(boarding, "table", lambda _, name: metadata.tables[name])
    yield engine, metadata, config
    engine.dispose()
