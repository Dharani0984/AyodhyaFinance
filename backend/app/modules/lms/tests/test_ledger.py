from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, func, select
from sqlalchemy.exc import IntegrityError

from app.modules.lms.api.router import create_router
from app.modules.lms.events import boarding
from app.modules.lms.repositories import boarding as repo
from app.modules.lms.services.boarding import BoardingBlocked, verified_snapshot
from app.modules.lms.services.ledger import anniversary, CALENDAR_RULE
from app.modules.lms.tests.test_boarding import candidate
from app.modules.lms.tests.test_module_boundary import identity_db  # noqa: F401


@pytest.mark.parametrize("start,period,expected", [
    ("2026-01-31", 1, "2026-02-28"), ("2026-01-31", 2, "2026-03-31"),
    ("2028-01-31", 1, "2028-02-29"), ("2028-02-29", 12, "2029-02-28"),
    ("2026-12-30", 1, "2027-01-30"), ("2026-12-31", 13, "2028-01-31"),
    ("2026-04-15", 1, "2026-05-15"), ("2026-08-31", 1, "2026-09-30"),
])
def test_calendar_anniversary(start, period, expected):
    assert anniversary(date.fromisoformat(start), period).isoformat() == expected


def test_opening_is_atomic_and_replay_has_one_entry(lms_db):
    assert boarding.process_candidate(candidate()) == "BOARDED"
    assert boarding.process_candidate(candidate()) == "REPLAYED"
    ledger = repo.get_ledger([1], 1)
    assert ledger["opening_principal"] == "10000.00"
    assert ledger["net_disbursal"] == "9500.00"
    assert ledger["deducted_fees"] == "500.00"
    assert ledger["calendar_rule"] == CALENDAR_RULE
    assert ledger["calendar_status"] == "CALCULATED"
    assert ledger["instalments"][0]["due_date"] == "2027-01-30"
    assert ledger["instalments"][1]["due_date"] == "2027-02-28"
    assert ledger["instalments"][2]["due_date"] == "2027-03-30"
    assert ledger["current_outstanding"] is None and ledger["days_past_due"] is None
    assert len(ledger["entries"]) == 1
    assert ledger["entries"][0]["balance_after_entry"] == "10000.00"
    assert ledger["collections_enabled"] is False
    assert Decimal(ledger["scheduled_principal"]) + Decimal(ledger["principal_rounding_difference"]) == Decimal("10000.00")
    assert repo.get_account([1], 1)["repayment_schedule"] == candidate()["payout"]["final_schedule"]["schedule"]
    with lms_db[0].connect() as conn:
        assert conn.scalar(select(func.count()).select_from(repo.openings())) == 1


def test_failed_opening_insert_rolls_back_account(lms_db):
    engine, _, _ = lms_db
    snapshot = verified_snapshot(candidate())
    # Force a unique source event conflict without an associated account;
    # SQLite fixture does not enforce FKs by default. Verify transaction rollback.
    with engine.begin() as conn:
        conn.execute(repo.openings().insert().values(application_id=999, effective_date=snapshot["disbursement_date"],
                     principal_debit=1, source_hash=snapshot["source_hash"], source_event_id=snapshot["disbursement_event_id"],
                     recorded_at=repo.now(), calendar_rule=CALENDAR_RULE))
    with pytest.raises(BoardingBlocked, match="conflicts"):
        repo.insert_snapshot(snapshot)
    assert repo.get_account([1], 1) is None


@pytest.mark.parametrize("field,value", [("principal_debit", 9000), ("calendar_rule", "UNKNOWN"), ("source_hash", "MISMATCH")])
def test_conflicting_opening_never_repaired_by_replay(lms_db, field, value):
    boarding.process_candidate(candidate())
    with lms_db[0].begin() as conn:
        conn.execute(repo.openings().update().values(**{field: value}))
    with pytest.raises(BoardingBlocked, match="inconsistent"):
        repo.get_ledger([1], 1)
    assert boarding.process_candidate(candidate()) == "BLOCKED"
    assert repo.get_account([1], 1)["gross_principal"] == "10000.00"


@pytest.mark.parametrize("style,expected", [("full", "CONTRACTUAL"), ("partial", "DATES_REQUIRED"), ("invalid", "DATES_REQUIRED")])
def test_explicit_dates_not_overridden(lms_db, style, expected):
    snapshot = verified_snapshot(candidate())
    rows = deepcopy(snapshot["repayment_schedule"])
    for row in rows if style == "full" else rows[:1]:
        row["due_date"] = anniversary(date(2026, 12, 31), row["period"]).isoformat() if style != "invalid" else "bad-date"
    snapshot["repayment_schedule"] = rows
    assert repo.insert_snapshot(snapshot) == "BOARDED"
    ledger = repo.get_ledger([1], 1)
    assert ledger["calendar_status"] == expected
    assert ledger["instalments"][0]["due_date"] == ("2027-01-31" if style == "full" else None)


def test_upgrade_existing_phase2_backfills_without_changing_account(tmp_path, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "test")
    url = f"sqlite:///{tmp_path / 'phase2.db'}"
    monkeypatch.setenv("LMS_DATABASE_URL", url)
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(cfg, "lms_0002_loan_boarding")
    engine = create_engine(url)
    meta = MetaData()
    meta.reflect(engine)
    accounts = meta.tables["lms_loan_accounts"]
    with engine.begin() as conn:
        conn.execute(accounts.insert().values(**verified_snapshot(candidate()), boarded_at=repo.now()))
        old = dict(conn.execute(select(accounts)).mappings().one())
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")
    meta.reflect(engine)
    openings = meta.tables["lms_principal_openings"]
    with engine.begin() as conn:
        assert dict(conn.execute(select(accounts)).mappings().one()) == old
        row = conn.execute(select(openings)).mappings().one()
        assert row["principal_debit"] == old["gross_principal"]
        assert row["source_hash"] == old["source_hash"]
        assert row["calendar_rule"] == CALENDAR_RULE
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(openings.insert().values(**dict(row)))
    with pytest.raises(RuntimeError, match="would lose data"):
        command.downgrade(cfg, "lms_0002_loan_boarding")
    engine.dispose()


def test_ledger_api_scope_and_production_isolation(identity_db, lms_db, monkeypatch):
    boarding.process_candidate(candidate(1, 1))
    boarding.process_candidate(candidate(2, 2))
    who = [1]
    app = FastAPI()
    app.include_router(create_router(lambda: who[0]))
    client = TestClient(app)
    path = "/api/lms/accounts/1/ledger"
    assert client.get(path).status_code == 200
    assert client.get("/api/lms/accounts/2/ledger").status_code == 404
    assert client.post(path, json={}).status_code == 405
    who[0] = 2
    assert client.get(path).status_code == 403
    who[0] = 3
    assert client.get(path).status_code == 404
    assert client.get("/api/lms/accounts/2/ledger").status_code == 200
    who[0] = 1
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert client.get(path).status_code == 404
    monkeypatch.setenv("ENVIRONMENT", "test")
    with lms_db[0].begin() as conn:
        conn.execute(repo.openings().delete().where(repo.openings().c.application_id == 1))
    assert client.get(path).status_code == 409
