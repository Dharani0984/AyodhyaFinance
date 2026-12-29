import json
from pathlib import Path

from app.modules.integration_adapter.public import (
    create_esign_request,
    register_enach_mandate,
    submit_payout,
    verify_bank_account,
)


def test_esign_mock_outcomes():
    for outcome in ("success", "declined", "expired", "retry"):
        result = create_esign_request({"idempotency_key": f"esign:{outcome}", "document_sha256": "abc"}, outcome=outcome)
        assert result["status"] == outcome.upper()
    assert create_esign_request({"idempotency_key": "esign:success"})["signed_document"].startswith(b"MOCK-SIGNED:")


def test_enach_mock_outcomes():
    for outcome in ("success", "failed", "pending"):
        result = register_enach_mandate({"idempotency_key": f"nach:{outcome}"}, outcome=outcome)
        assert result["status"] == outcome.upper()


def test_penny_drop_and_payout_idempotency():
    matched = verify_bank_account({"beneficiary_name": "Dharani Kumar", "account_reference": "AC-123"})
    assert matched["status"] == "SUCCESS" and matched["name_match_score"] == "100.00"
    for outcome in ("failure", "pending", "timeout"):
        assert submit_payout({"amount": "100"}, f"payout:{outcome}", outcome=outcome)["status"] == outcome.upper()
    key = "payout:idempotent-test"
    first = submit_payout({"amount": "250"}, key, outcome="success")
    replay = submit_payout({"amount": "250"}, key, outcome="success")
    assert first["utr"] == replay["utr"]
    assert replay["replayed"] is True


def test_mock_adapter_rejects_unknown_outcomes():
    try:
        create_esign_request({"idempotency_key": "invalid"}, outcome="unknown")
    except ValueError as error:
        assert "Unsupported" in str(error)
    else:
        raise AssertionError("Unsupported MOCK outcomes must be rejected")


def test_enach_pending_from_sanitized_autocollect_request_sample():
    sample = json.loads((Path(__file__).parent / "fixtures/easebuzz_autocollect_sample.json").read_text())
    transaction = sample["access_key_request"]
    assert transaction["transaction_id"] == sample["mandate_retrieve_request"]["transaction_id"]
    reference = register_enach_mandate({"idempotency_key": transaction["transaction_id"],
        "approved_emi": transaction["amount"],
        "account_reference": "TEST-" + sample["register_mandate_request"]["account_number"][-4:]}, outcome="pending")
    assert reference["status"] == "PENDING"
    assert reference["mode"] == "MOCK"
    assert "pay_hash_url" not in reference and "umrn" not in reference
