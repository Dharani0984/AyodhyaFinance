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
