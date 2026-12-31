import subprocess
from unittest.mock import MagicMock

import pytest

from scripts import local_los as runner


def test_migration_stops_at_first_failure(monkeypatch):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd[-3])
        if len(calls) == 2:
            raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        runner.migrate({})
    assert calls == runner.CONFIGS[:2]


@pytest.mark.parametrize("collision", [True, False])
def test_cleanup_owns_only_successful_creates(monkeypatch, collision):
    db = MagicMock()
    cursor = db.__enter__.return_value.cursor.return_value.__enter__.return_value
    commands = []

    def execute(sql):
        commands.append(sql)
        if collision and len(commands) == 2:
            raise RuntimeError("collision")

    cursor.execute.side_effect = execute
    monkeypatch.setattr(runner.pymysql, "connect", lambda **kwargs: db)
    env = {"MYSQL_PASSWORD": "temporary", "MYSQL_PREFIX": "shared"}
    with pytest.raises(RuntimeError, match="collision" if collision else "seed failed"):
        with runner.databases(env, True):
            assert env["LOS_DATABASE_URL"] == env["MASTERS_DATABASE_URL"]
            raise RuntimeError("seed failed")
    names = [cmd.split("`")[1] for cmd in commands if cmd.startswith("CREATE")]
    assert all(n.startswith("ayodhya_e2e_") for n in names)
    owned = names[:1] if collision else names
    assert [cmd for cmd in commands if cmd.startswith("DROP")] == [
        f"DROP DATABASE `{name}`" for name in reversed(owned)]


def test_local_runner_rejects_remote_host():
    with pytest.raises(ValueError, match="loopback"):
        runner.settings({"MYSQL_HOST": "remote.invalid"}, "ayodhya")


def test_e2e_isolates_provider_credentials_and_document_storage(tmp_path, monkeypatch):
    from dotenv import load_dotenv

    source = {
        "PATH": "test-path", "MYSQL_HOST": "127.0.0.1", "MYSQL_PASSWORD": "local-test-db",
        "ENVIRONMENT": "development", "SIGNDESK_ENVIRONMENT": "UAT",
        "SIGNDESK_UAT_MODE": "SIGNDESK", "SIGNDESK_UAT_ESIGN_REST_API_KEY": "synthetic-provider-key",
        "EASEBUZZ_MODE": "UAT", "EASEBUZZ_KEY": "synthetic-easebuzz-key",
        "INTEGRATION_PAYOUT_MODE": "LIVE", "INTEGRATION_PAN_API_KEY": "synthetic-pan-key",
        "LOS_S3_BUCKET": "synthetic-existing-bucket", "LOS_S3_SECRET_KEY": "synthetic-s3-key",
        "AWS_ACCESS_KEY_ID": "synthetic-aws-key",
        "DOCUMENT_STORAGE_PATH": "/existing/storage",
        "LOS_PRIVATE_DOCUMENT_ROOT": "/existing/private",
        "MASTER_ENCRYPTION_KEY": "existing-key",
        "LOS_DATABASE_URL": "mysql://existing-db",
        "RESET_DEMO_PASSWORDS": "1",
    }
    env = runner.isolated_e2e_environment(source, tmp_path)
    assert env["ENVIRONMENT"] == "test"
    assert env["SIGNDESK_ENVIRONMENT"] == "LOCAL"
    assert env["SIGNDESK_LOCAL_MODE"] == "MOCK"
    assert env["SIGNDESK_UAT_MODE"] == env["SIGNDESK_PRODUCTION_MODE"] == "DISABLED"
    assert env["EASEBUZZ_MODE"] == env["INTEGRATION_PAYOUT_MODE"] == "MOCK"
    assert env["INTEGRATION_AADHAAR_MODE"] == env["INTEGRATION_BANK_ACCOUNT_MODE"] == "MOCK"
    assert env["LOS_S3_BUCKET"] == ""
    assert env["DOCUMENT_STORAGE_PATH"] == str(tmp_path / "legacy")
    assert env["LOS_PRIVATE_DOCUMENT_ROOT"] == str(tmp_path / "private")
    assert env["MASTER_ENCRYPTION_KEY"] != source["MASTER_ENCRYPTION_KEY"]
    assert env["MYSQL_PASSWORD"] == source["MYSQL_PASSWORD"]
    assert not set(env).intersection({"SIGNDESK_UAT_ESIGN_REST_API_KEY", "EASEBUZZ_KEY",
        "INTEGRATION_PAN_API_KEY", "LOS_S3_SECRET_KEY", "AWS_ACCESS_KEY_ID",
        "LOS_DATABASE_URL", "RESET_DEMO_PASSWORDS"})
    assert source["SIGNDESK_ENVIRONMENT"] == "UAT" and source["DOCUMENT_STORAGE_PATH"] == "/existing/storage"
    runner.settings(env, "ayodhya_e2e_test")
    assert "/ayodhya_e2e_test_los" in env["LOS_DATABASE_URL"]
    assert env["MASTERS_DATABASE_URL"] == env["LOS_DATABASE_URL"]
    # Every migration/backend subprocess imports modules that call load_dotenv.
    # A stripped provider key must not silently return from the real file.
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", env["PYTHON_DOTENV_DISABLED"])
    monkeypatch.delenv("SIGNDESK_UAT_ESIGN_REST_API_KEY", raising=False)
    dotenv = tmp_path / ".env"
    dotenv.write_text("SIGNDESK_UAT_ESIGN_REST_API_KEY=must-not-load\n", encoding="utf-8")
    assert not load_dotenv(dotenv)
    import os
    assert "SIGNDESK_UAT_ESIGN_REST_API_KEY" not in os.environ


def test_main_e2e_passes_isolated_configuration_to_every_child(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from pathlib import Path

    monkeypatch.setattr(runner, "load_dotenv", lambda *args: None)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("MYSQL_PASSWORD", "local-test-db")
    monkeypatch.setenv("SIGNDESK_UAT_MODE", "SIGNDESK")
    monkeypatch.setenv("SIGNDESK_ENVIRONMENT", "UAT")
    monkeypatch.setenv("LOS_S3_BUCKET", "synthetic-existing-bucket")
    monkeypatch.setenv("DOCUMENT_STORAGE_PATH", str(tmp_path / "existing"))
    phases = []
    @contextmanager
    def fake_databases(env, temporary):
        assert temporary
        runner.settings(env, "ayodhya_e2e_test")
        yield
    def check_env(env, command):
        assert env["ENVIRONMENT"] == "test" and env["LOS_E2E"] == "1"
        assert env["PYTHON_DOTENV_DISABLED"] == "1"
        assert env["SIGNDESK_ENVIRONMENT"] == "LOCAL" and env["SIGNDESK_UAT_MODE"] == "DISABLED"
        assert env["EASEBUZZ_MODE"] == env["INTEGRATION_PAYOUT_MODE"] == "MOCK"
        assert env["LOS_S3_BUCKET"] == ""
        assert "/ayodhya_e2e_test_los" in env["LOS_DATABASE_URL"]
        assert Path(env["DOCUMENT_STORAGE_PATH"]).parent == Path(env["LOS_PRIVATE_DOCUMENT_ROOT"]).parent
        assert env["DOCUMENT_STORAGE_PATH"] != str(tmp_path / "existing")
        phases.append(command)
    monkeypatch.setattr(runner, "databases", fake_databases)
    monkeypatch.setattr(runner, "migrate", lambda env: check_env(env, "migrate"))
    monkeypatch.setattr(runner.subprocess, "run", lambda cmd, **kw: check_env(kw["env"], cmd[-1]))
    runner.main("e2e")
    assert phases == ["migrate", "ayodhya.seed", "ayodhya.seed", "ayodhya.application_fixture", "test:e2e"]
    import os
    assert os.environ["SIGNDESK_ENVIRONMENT"] == "UAT"
    assert os.environ["LOS_S3_BUCKET"] == "synthetic-existing-bucket"
