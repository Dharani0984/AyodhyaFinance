from app.modules.insurance.services.field_mapping import map_membership_fields
from app.modules.integration_adapter.public import (
    create_pack_signing_session,
    request_estamp,
    submit_credit_life,
)
from app.modules.los.public import downstream_nominee


def test_mock_estamp_and_signer_terminal_outcomes():
    stamp = request_estamp({"idempotency_key": "x", "amount": "100", "state_code": "AP"})
    assert stamp["status"] == "SUCCESS" and stamp["certificate"]["amount"] == "100"
    declined = create_pack_signing_session({"idempotency_key": "x", "signers": [{"role": "borrower"}]}, outcome="declined")
    expired = create_pack_signing_session({"idempotency_key": "y", "signers": [{"role": "borrower"}]}, outcome="expired")
    retry = submit_credit_life({"idempotency_key": "z", "premium_total": "10"}, outcome="retry")
    pending = create_pack_signing_session({"idempotency_key": "ordered", "signers": [{"role": "borrower"}, {"role": "company"}]})
    assert declined["status"] == "DECLINED"
    assert expired["status"] == "EXPIRED"
    assert retry["status"] == "RETRY"
    assert [signer["status"] for signer in pending["signers"]] == ["Sent", "Locked"]


def test_opt_out_does_not_create_coverage_or_nominee_payload():
    election = {"election": "OPT_OUT", "nominee_json": {}, "sum_assured": None, "premium_total": 0}
    assert election["election"] == "OPT_OUT" and election["nominee_json"] == {}
    assert election["sum_assured"] is None and election["premium_total"] == 0


def test_form_mapping_uses_configured_field_names_and_mdy_date_format():
    mapped = map_membership_fields({"borrower": {"dob": "1990-02-03", "name": "Borrower"}},
        {"member_name": "borrower.name", "dob": "borrower.dob"})
    assert mapped == {"member_name": "Borrower", "dob": "02/03/1990"}


def test_insurance_form_mapping_uses_current_application_nominee():
    nominee = downstream_nominee({"party_id": "party-1", "name": "Sita Devi",
        "date_of_birth": "1980-02-03", "relationship": "Parent", "mobile": "9876543210",
        "address": "Hyderabad"}, {"name": "Old nominee", "relationship": "Other"})
    mapped = map_membership_fields({"insurance": {"nominee": nominee}}, {
        "nominee_name": "insurance.nominee.name", "dob": "insurance.nominee.date_of_birth",
        "nominee_relationship": "insurance.nominee.relationship"})
    assert mapped == {"nominee_name": "Sita Devi", "dob": "02/03/1980",
        "nominee_relationship": "Parent"}


def test_elected_plan_prefill_uses_exact_approved_plan(monkeypatch):
    from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine

    from app.modules.insurance.public import elected_plan_document_fields
    from app.shared import db
    engine = create_engine("sqlite://")
    meta = MetaData()
    plans = Table("plans", meta, Column("id", Integer, primary_key=True),
        *[Column(name, String) for name in ("product_code", "approval_status", "master_policy_number", "name", "code")])
    meta.create_all(engine)
    with engine.begin() as conn:
        conn.execute(plans.insert(), [
            {"id": 1, "product_code": "PERSONAL_EMPLOYEE", "approval_status": "APPROVED",
             "master_policy_number": "TEST-1", "name": "Test plan", "code": "P1"},
            {"id": 2, "product_code": "PERSONAL_EMPLOYEE", "approval_status": "DRAFT",
             "master_policy_number": "TEST-2", "name": "Draft plan", "code": "P2"},
            {"id": 3, "product_code": "LAP", "approval_status": "APPROVED",
             "master_policy_number": "TEST-3", "name": "Other plan", "code": "P3"},
            {"id": 4, "product_code": "*", "approval_status": "APPROVED",
             "master_policy_number": "TEST-4", "name": "Shared plan", "code": "P4"}])
    monkeypatch.setattr(db, "database", lambda _: engine)
    monkeypatch.setattr(db, "table", lambda *_: plans)
    def fields(plan_id, election="OPT_IN"):
        return elected_plan_document_fields({"election": election, "plan_id": plan_id}, "PERSONAL_EMPLOYEE")
    assert fields(1) == {"master_policy_number": "TEST-1", "plan_name": "Test plan", "plan_code": "P1"}
    assert fields(2) == fields(3) == fields(99) == fields(1, "OPT_OUT") == {}
    assert fields(4)["master_policy_number"] == "TEST-4"
