from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json

import pytest
from alembic import command
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import (create_engine, MetaData, Table, Column, Integer, String, JSON, select, func, inspect)

from app.modules.lms.api import router
from app.modules.lms.events import boarding
from app.modules.lms.repositories import boarding as repo
from app.modules.lms.services.boarding import verified_snapshot
from app.modules.los.services import lms_boarding_source as source
from app.modules.lms.tests.test_module_boundary import identity_db  # noqa: F401
from app.shared.events.bus import EventBus
from app.shared.events.contracts import LoanReadyForBoardingV1, LOAN_READY_FOR_BOARDING
from app.modules.product_policy.services.policy_engine import calculate_emi_schedule


def candidate(application_id=1, branch_id=1):
    key = f"test-payout-{application_id}"
    schedule = calculate_emi_schedule("10000.00", "30", 12)
    schedule.update(amount="10000.00", tenure_months=12)
    parties = [{"role": "borrower", "name": "Synthetic Borrower"},
               {"role": "co_borrower", "name": "Synthetic Joint", "party_id": "CO_1"},
               {"role": "guarantor", "name": "Synthetic Guarantor", "party_id": "G_1"}]
    mandate = {"status": "ACTIVE", "mode": "MOCK", "umrn": None, "reference": "TEST-MANDATE"}
    base = {"application_id": application_id, "application_number": f"TEST-APP-{application_id}",
            "branch_id": branch_id, "simulated": True, "occurred_at": "2026-12-30T10:00:00",
            "product_code": "PERSONAL_LOAN", "sub_product_code": "STANDARD",
            "parties": parties, "mandate": mandate}
    fees = {"gross_sanctioned_amount": "10000.00", "net_disbursal": "9500.00",
            "total_fees": "500.00", "charges": [{"code": "TEST_FEE", "gst": "50.00", "total": "500.00"}]}
    proposal = {"amount": "9500.00", "idempotency_key": key, "fee_breakup": fees,
                "disbursement_date": "2026-12-30"}
    approval = {"status": "APPROVED", "approval_id": application_id, "maker_id": 10, "checker_id": 20,
                "proposal_hash": hashlib.sha256(json.dumps(proposal, sort_keys=True).encode()).hexdigest()}
    completed = {**base, "event_id": f"{key}:disbursement",
                 "tenure_months": 12, "annual_interest_rate": "30", "repayment_schedule": schedule["schedule"],
                 "gross_sanctioned_amount": "10000.00", "net_disbursal": "9500.00", "fee_lines": fees["charges"],
                 "total_gst": "50.00", "utr": f"MOCK-{application_id}", "disbursement_date": "2026-12-30",
                 "bank_details_reference": "synthetic", "beneficiary_name": "Synthetic Beneficiary"}
    ready = {**base, "event_id": f"{key}:boarding", "loan_number": f"AF26{application_id:05d}",
             "customer_id": application_id, "customer_number": f"TEST-CUST-{application_id}"}
    payout = {"status": "SUCCESS", "mode": "MOCK", "idempotency_key": key, "utr": completed["utr"],
              "document_status": "ISSUED", "post_documents": [{"id": 1}],
              "gross_sanctioned_amount": "10000.00", "net_disbursal": "9500.00", "fee_lines": fees["charges"],
              "disbursement_date": "2026-12-30", "final_schedule": schedule,
              "events": [{"name": "disbursement_completed", "version": 1, "payload": completed, "status": "PUBLISHED"},
                         {"name": "loan_ready_for_boarding", "version": 1, "payload": ready, "status": "PENDING"}]}
    return {"application_id": application_id, "application_number": ready["application_number"],
            "branch_id": branch_id, "customer_id": application_id, "payout": payout,
            "disbursement_approval": approval, "disbursement_request": proposal, "payout_idempotency_key": key,
            "loan_number": ready["loan_number"], "loan_number_status": "ACTIVE", "lan_customer_id": application_id,
            "lan_branch_id": branch_id, "lan_product_code": "PERSONAL_LOAN",
            "sanction": {"amount": "10000.00", "tenure_months": 12, "annual_interest_rate": "30"}}


def test_migration_schema_and_non_destructive_downgrade(lms_db):
    engine, _, config = lms_db
    inspector = inspect(engine)
    assert "lms_loan_accounts" in inspector.get_table_names()
    assert {"loan_number", "application_number", "boarding_event_id", "disbursement_event_id"}.issubset(
        {constraint["column_names"][0] for constraint in inspector.get_unique_constraints("lms_loan_accounts")})
    assert boarding.process_candidate(candidate()) == "BOARDED"
    with pytest.raises(RuntimeError, match="would lose data"):
        command.downgrade(config, "lms_0001_baseline")
    assert repo.get_account([1], 1)["loan_number"] == "AF2600001"


def test_exact_replay_and_snapshot_preserved(lms_db):
    item = candidate()
    assert boarding.process_candidate(item) == "BOARDED"
    assert boarding.process_candidate(item) == "REPLAYED"
    account = repo.get_account([1], 1)
    assert account["gross_principal"] == "10000.00"
    assert account["net_disbursal"] == "9500.00"
    assert account["repayment_schedule"] == item["payout"]["final_schedule"]["schedule"]
    assert len(account["parties"]) == 3
    assert account["simulated"] is True
    assert "bank_details_reference" not in account
    assert repo.summary([1]) == {"live_accounts": 0, "test_accounts": 1, "boarding_issues": 0}
    changed = deepcopy(item)
    for event in changed["payout"]["events"]:
        event["payload"]["occurred_at"] = "2026-12-31T10:00:00"
    assert boarding.process_candidate(changed) == "BLOCKED"
    assert repo.get_account([1], 1) == account
    assert repo.summary([1])["boarding_issues"] == 1


def test_concurrent_duplicate_insert_and_lan_conflict(lms_db):
    snapshot = verified_snapshot(candidate())
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(lambda _: repo.insert_snapshot(snapshot), range(4)))
    assert outcomes.count("BOARDED") == 1
    assert outcomes.count("REPLAYED") == 3
    other = candidate(2)
    other["loan_number"] = snapshot["loan_number"]
    other["payout"]["events"][1]["payload"]["loan_number"] = snapshot["loan_number"]
    assert boarding.process_candidate(other) == "BLOCKED"
    assert repo.list_accounts([1])["total"] == 1


@pytest.mark.parametrize("mutation,reason", [
    (lambda s: s["payout"].update(post_documents=[]), "post-disbursement documents"),
    (lambda s: s["disbursement_approval"].update(checker_id=10), "Independent disbursement approval"),
    (lambda s: s["disbursement_request"].update(amount="1"), "request changed"),
    (lambda s: s.update(loan_number_status="VOID"), "void"),
    (lambda s: s.update(lan_customer_id=999), "Customer identity"),
    (lambda s: s.update(lan_branch_id=3), "another branch"),
    (lambda s: s["payout"].update(utr="DIFFERENT"), "transaction reference"),
    (lambda s: s["payout"]["events"].pop(), "event is missing"),
    (lambda s: s["payout"]["events"][0]["payload"].update(net_disbursal="10"), "gross and net"),
    (lambda s: s["payout"]["events"][0]["payload"].update(repayment_schedule=[]), "schedule differs"),
    (lambda s: s["payout"]["events"][1]["payload"].update(customer_number=None), "Customer number"),
    (lambda s: s["payout"]["events"][1]["payload"].update(simulated=False), "test classification"),
    (lambda s: s["sanction"].update(annual_interest_rate="40"), "sanction terms"),
    (lambda s: s["payout"].update(mode="LIVE"), "Live payout verification"),
])
def test_missing_or_contradictory_evidence_blocks(lms_db, mutation, reason):
    item = candidate()
    mutation(item)
    assert boarding.process_candidate(item) == "BLOCKED"
    assert repo.list_accounts([1])["total"] == 0
    assert reason.lower() in repo.list_issues([1])["items"][0]["reason"].lower()
    assert boarding.process_candidate(candidate()) == "BOARDED"
    assert repo.list_issues([1])["total"] == 0


@pytest.mark.parametrize("status", ["PENDING", "TIMEOUT", "FAILURE", "REJECTED", None])
def test_not_success_never_creates_account(lms_db, status):
    item = candidate()
    item["payout"]["status"] = status
    assert boarding.process_candidate(item) == "SKIPPED"
    assert repo.list_accounts([1])["total"] == 0


def test_production_neither_processes_nor_displays_test_accounts(lms_db, monkeypatch):
    assert boarding.process_candidate(candidate()) == "BOARDED"
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert boarding.process_candidate(candidate(2)) == "SKIPPED"
    assert repo.get_account([1], 1) is None
    assert repo.list_accounts([1])["total"] == 0
    assert repo.summary([1])["test_accounts"] == 0


def test_actual_los_source_bus_and_recovery(lms_db, tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'los.db'}")
    meta = MetaData()
    cases = Table("application_details", meta, Column("id", Integer, primary_key=True),
                  Column("application_number", String), Column("branch_id", Integer), Column("customer_id", Integer))
    state = Table("post_sanction_workflow_state", meta, Column("application_id", Integer, primary_key=True),
                  Column("payout", JSON), Column("disbursement_approval", JSON), Column("disbursement_request", JSON),
                  Column("payout_idempotency_key", String), Column("sanction", JSON))
    summary = Table("los_summary", meta, Column("application_id", Integer, primary_key=True),
                    Column("stage", String), Column("status", String))
    numbers = Table("loan_numbers", meta, Column("application_id", Integer, primary_key=True),
                    Column("loan_number", String), Column("status", String), Column("customer_id", Integer),
                    Column("branch_id", Integer), Column("product_code", String))
    meta.create_all(engine)
    monkeypatch.setattr(source, "database", lambda _: engine)
    monkeypatch.setattr(source, "table", lambda _, name: meta.tables[name])
    monkeypatch.setattr(boarding, "_cursor", 0)
    with engine.begin() as conn:
        for i in (1, 2, 3):
            row = candidate(i)
            conn.execute(cases.insert().values(id=i, application_number=row["application_number"],
                         branch_id=1, customer_id=i))
            conn.execute(state.insert().values(**{key: row[key] for key in state.c.keys()}))
            conn.execute(summary.insert().values(application_id=i, stage="Disbursal", status="Completed" if i != 3 else "Ready for Payout"))
            conn.execute(numbers.insert().values(application_id=i, loan_number=row["loan_number"], status="ACTIVE",
                         customer_id=i, branch_id=1, product_code=row["lan_product_code"]))
    bus = EventBus()
    monkeypatch.setattr(boarding, "event_bus", bus)
    boarding.subscribe_boarding_consumer()
    event = LoanReadyForBoardingV1.model_validate(candidate()["payout"]["events"][1]["payload"])
    bus.publish(LOAN_READY_FOR_BOARDING, 1, event)
    assert repo.list_accounts([1])["total"] == 1
    # Historical PUBLISHED and lost deliveries are discovered from committed LOS rows.
    assert boarding.reconcile_boarding_batch(1) == {"REPLAYED": 1}
    assert boarding.reconcile_boarding_batch(1) == {"BOARDED": 1}
    assert boarding.reconcile_boarding_batch(1) == {}
    assert repo.list_accounts([1])["total"] == 2
    assert repo.get_account([1], 3) is None
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(state)) == 3
    forged = event.model_copy(update={"loan_number": "FORGED"})
    bus.publish(LOAN_READY_FOR_BOARDING, 1, forged)
    assert repo.get_account([1], 1)["loan_number"] == "AF2600001"


def test_read_endpoints_branch_scope_search_and_no_writes(identity_db, lms_db):
    boarding.process_candidate(candidate(1, 1))
    boarding.process_candidate(candidate(2, 2))
    blocked = candidate(3, 2)
    blocked["payout"]["post_documents"] = []
    boarding.process_candidate(blocked)
    who = [1]
    app = FastAPI()
    app.include_router(router.create_router(lambda: who[0]))
    client = TestClient(app)
    assert client.get("/api/lms/accounts").json()["total"] == 1
    assert client.get("/api/lms/accounts?mode=TEST").json()["total"] == 1
    assert client.get("/api/lms/accounts?mode=LIVE").json()["total"] == 0
    assert client.get("/api/lms/accounts?mode=ANY").status_code == 422
    assert client.get("/api/lms/accounts?search=AF2600001").json()["total"] == 1
    assert client.get("/api/lms/accounts?search=AF2600002").json()["total"] == 0
    assert client.get("/api/lms/accounts?branch_id=2").status_code == 403
    assert client.get("/api/lms/accounts/2").status_code == 404
    assert client.get("/api/lms/boarding-issues").json()["total"] == 0
    assert client.post("/api/lms/accounts", json={}).status_code == 405
    who[0] = 2
    assert client.get("/api/lms/accounts").status_code == 403
    who[0] = 3
    assert client.get("/api/lms/accounts/2").status_code == 200
    assert client.get("/api/lms/accounts/1").status_code == 404
    assert client.get("/api/lms/boarding-issues").json()["total"] == 1
    assert client.get("/api/lms/accounts?page_size=101").status_code == 422


def test_payout_parties_all_co_applicants_and_guarantors():
    result = source.payout_parties({"signers": [{"role": "borrower", "name": "Applicant"},
        {"role": "guarantor", "name": "Old projection"}],
        "co_applicants": [{"full_name": "Joint 1", "party_id": "C1"}, {"full_name": "Joint 2", "party_id": "C2"}],
        "guarantors": [{"full_name": "Guarantee 1", "party_id": "G1"}, {"full_name": "Guarantee 2", "party_id": "G2"}]})
    assert [row["name"] for row in result] == ["Applicant", "Joint 1", "Joint 2", "Guarantee 1", "Guarantee 2"]


def test_exact_los_payout_producer_contract_boards(lms_db):
    item = candidate()
    item["disbursement_request"].update(beneficiary_name="Synthetic Borrower", account_reference="synthetic-reference")
    item["disbursement_approval"]["proposal_hash"] = hashlib.sha256(
        json.dumps(item["disbursement_request"], sort_keys=True).encode()).hexdigest()
    payout = item["payout"]
    payload = source.build_payout_event_intent(
        {"id": 1, "application_number": item["application_number"], "branch_id": 1, "customer_id": 1,
         "product_code": "PERSONAL_LOAN", "sub_product_code": "STANDARD", "product": {"product_name": "Personal Loan"}},
        {"sanction": item["sanction"], "enach": {"status": "ACTIVE", "mode": "MOCK", "umrn": "discard-test-umrn"}},
        item["disbursement_request"], payout, payout["final_schedule"],
        {"loan_number": item["loan_number"], "template_values": {"application": {"customer_number": "TEST-CUST-1"}},
         "signers": [{"role": "borrower", "name": "Synthetic borrower"}],
         "guarantors": [{"party_id": "G1", "full_name": "Synthetic guarantor"}]},
        stamp="2026-12-30T10:00:00")
    payout["events"] = payload
    assert boarding.process_candidate(item) == "BOARDED"
    account = repo.get_account([1], 1)
    assert len(account["parties"]) == 2
    assert account["mandate"] == {"status": "ACTIVE", "mode": "MOCK", "fallback": None}
    with lms_db[0].connect() as conn:
        mandate = conn.scalar(select(lms_db[1].tables["lms_loan_accounts"].c.mandate))
        assert mandate["umrn"] is None


def test_workspace_schema_unavailable_is_plain_message(identity_db, monkeypatch):
    def unavailable(_):
        raise RuntimeError("internal connection details")
    monkeypatch.setattr(repo, "summary", unavailable)
    app = FastAPI()
    app.include_router(router.create_router(lambda: 1))
    response = TestClient(app).get("/api/lms/workspace")
    assert response.status_code == 503
    assert "apply LMS migrations" in response.json()["detail"]
    assert "internal connection" not in response.text
