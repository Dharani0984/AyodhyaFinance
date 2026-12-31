"""Local MySQL bootstrap and isolated Playwright lifecycle."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote
from uuid import uuid4

from cryptography.fernet import Fernet
from dotenv import load_dotenv
import pymysql

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("identity", "customer", "los")
MODULES = ("audit", "masters", "notification", "product_policy", "documents", "insurance", "integration_adapter")
SCHEMAS = SERVICES + tuple(m for m in MODULES if m not in ("masters", "notification"))
CONFIGS = [f"backend/services/{s}/alembic.ini" for s in SERVICES] + [
    f"backend/app/modules/{m}/alembic.ini" for m in MODULES]


def migrate(env):
    if set(CONFIGS) != {p.relative_to(ROOT).as_posix() for p in (ROOT / "backend").rglob("alembic.ini")}:
        raise RuntimeError("Update the ordered migration list before running migrations.")
    for config in CONFIGS:
        print("Upgrading", config, flush=True)
        subprocess.run([sys.executable, "-m", "alembic", "-c", config, "upgrade", "head"],
                       cwd=ROOT, env=env, check=True)


def settings(env, prefix):
    if not re.fullmatch(r"[a-zA-Z0-9_]{1,40}", prefix):
        raise ValueError("Use a short database prefix with letters, digits or underscores.")
    host = env.get("MYSQL_HOST") or "127.0.0.1"
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError("Local tooling requires loopback MySQL.")
    user = env.get("MYSQL_USER") or "root"
    password = env.get("MYSQL_ROOT_PASSWORD") or env.get("MYSQL_PASSWORD")
    if not password:
        raise ValueError("Set MYSQL_ROOT_PASSWORD or MYSQL_PASSWORD.")
    port = int(env.get("MYSQL_PORT") or 3306)
    auth = f"{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}"
    for module in SCHEMAS:
        env[module.upper() + "_DATABASE_URL"] = f"mysql+pymysql://{auth}/{prefix}_{module}"
    env["MASTERS_DATABASE_URL"] = env["NOTIFICATION_DATABASE_URL"] = env["LOS_DATABASE_URL"]
    return dict(host=host, port=port, user=user, password=password.encode("utf8"), connect_timeout=5)


@contextmanager
def databases(env, temporary):
    prefix = "ayodhya_e2e_" + uuid4().hex[:16] if temporary else env.get("MYSQL_PREFIX", "ayodhya")
    params = settings(env, prefix)
    created = []
    with pymysql.connect(**params, autocommit=True) as db, db.cursor() as cursor:
        try:
            for name in SCHEMAS:
                schema = prefix + "_" + name
                clause = "" if temporary else "IF NOT EXISTS "
                cursor.execute(f"CREATE DATABASE {clause}`{schema}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
                if temporary:
                    created.append(schema)
            yield
        finally:
            failed = []
            for schema in reversed(created):
                try:
                    cursor.execute(f"DROP DATABASE `{schema}`")
                except pymysql.Error:
                    failed.append(schema)
            if failed:
                raise RuntimeError("Check temporary schemas: " + ", ".join(failed))


# Isolated E2E must never inherit a real provider or remote document store.
# Child modules load backend/.env during import; disable that second load
# after the parent has obtained the local database connection settings.
def isolated_e2e_environment(source, temp):
    env = {key: value for key, value in source.items()
           if not key.upper().startswith(("SIGNDESK_", "EASEBUZZ_", "INTEGRATION_", "LOS_S3_", "AWS_"))
           and not key.upper().endswith("_DATABASE_URL")}
    env.update(
        ENVIRONMENT="test",
        PYTHON_DOTENV_DISABLED="1",
        SESSION_SECRET=secrets.token_urlsafe(40),
        SESSION_COOKIE_SECURE="0",
        DEMO_EMPLOYEE_PASSWORD=secrets.token_urlsafe(20),
        MASTER_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        INTEGRATION_ADAPTER_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        DOCUMENT_STORAGE_PATH=str(Path(temp) / "legacy"),
        LOS_PRIVATE_DOCUMENT_ROOT=str(Path(temp) / "private"),
        LOS_S3_BUCKET="",
        AWS_EC2_METADATA_DISABLED="true",
        SIGNDESK_ENVIRONMENT="LOCAL",
        SIGNDESK_LOCAL_MODE="MOCK",
        SIGNDESK_UAT_MODE="DISABLED",
        SIGNDESK_PRODUCTION_MODE="DISABLED",
        EASEBUZZ_MODE="MOCK",
        PLAYWRIGHT_SKIP_BACKEND="0",
        LOS_E2E="1",
        PATH=str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", ""),
    )
    for provider in ("AADHAAR", "PAN", "BANK_ACCOUNT", "CREDIT_BUREAU",
                     "BANK_STATEMENT", "CERSAI", "PAYOUT"):
        env[f"INTEGRATION_{provider}_MODE"] = "MOCK"
    env.pop("RESET_DEMO_PASSWORDS", None)
    return env


def main(action):
    load_dotenv(ROOT / "backend/.env")
    env = os.environ.copy()
    if env.get("ENVIRONMENT", "development").lower() not in ("test", "testing", "development", "dev"):
        raise ValueError("Only local development and test are supported.")
    env["PYTHONPATH"] = str(ROOT / "backend") + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONUTF8"] = "1"
    env.pop("RESET_DEMO_PASSWORDS", None)
    if action == "migrate":
        settings(env, env.get("MYSQL_PREFIX", "ayodhya"))
        return migrate(env)
    if action not in ("setup", "e2e"):
        raise ValueError("Choose setup, migrate or e2e.")
    test = action == "e2e"
    with tempfile.TemporaryDirectory() as temp:
        if test:
            env = isolated_e2e_environment(env, temp)
        with databases(env, test):
            migrate(env)
            if test:
                for _ in range(2):
                    subprocess.run([sys.executable, "-m", "ayodhya.seed"], cwd=ROOT, env=env, check=True)
                subprocess.run([sys.executable, "-m", "ayodhya.application_fixture"], cwd=ROOT, env=env, check=True)
                subprocess.run([shutil.which("npm") or "npm", "run", "test:e2e"], cwd=ROOT / "frontend",
                               env=env, check=True)


if __name__ == "__main__":
    main(sys.argv[1])
