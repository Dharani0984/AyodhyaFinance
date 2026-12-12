from app.modules.los.api.preops import configured_kyc_provider, merge_manual_kyc_result


def test_manual_confirmation_preserves_provider_evidence_and_audit_fields():
    previous = {"status": "MISMATCH", "verification_mode": "MOCK_PROVIDER",
                "name_match_score": 72, "reference": "PAN-REF-123", "provider": "mock"}
    saved = merge_manual_kyc_result(previous, "VERIFIED", "Reviewed original PAN", 42, "2026-12-12T10:00:00")
    assert saved["status"] == "VERIFIED"
    assert saved["name_match_score"] == 72
    assert saved["reference"] == "PAN-REF-123"
    assert saved["officer_confirmation"] == {"status":"VERIFIED", "remarks":"Reviewed original PAN",
                                               "verified_by":42, "verified_at":"2026-12-12T10:00:00"}


def test_manual_confirmation_is_recorded_independently_for_each_kyc_check():
    case_state = {"pan": {"status": "VERIFIED"}}
    case_state["aadhaar"] = merge_manual_kyc_result({}, "MISMATCH", "Name differs", 42, "2026-12-12T10:00:00")
    assert case_state["pan"]["status"] == "VERIFIED"
    assert case_state["aadhaar"]["status"] == "MISMATCH"
    assert case_state["aadhaar"]["officer_confirmation"]["remarks"] == "Name differs"


def test_kyc_provider_can_be_disabled_per_product_without_disabling_manual_check():
    assert configured_kyc_provider({"kyc_providers":{"pan":"none"}}, "pan") == "none"
    assert configured_kyc_provider({}, "pan") == "mock"
