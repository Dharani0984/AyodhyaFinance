from app.shared.rule_registry import (evaluate_preops_readiness, incomplete_seeded_preops_completions,
    preops_step_completion_state)


def test_seeded_preops_completion_requires_registered_readiness_rules():
    marked_complete = ["Document Scrutiny", "KYC Verification"]
    missing_kyc = evaluate_preops_readiness("KYC Verification", {
        "consent_recorded": False,
        "kyc_results": {},
    })

    assert preops_step_completion_state("Document Scrutiny", marked_complete,
        {"ready": True, "error": None}) == "Completed"
    assert missing_kyc["ready"] is False
    assert preops_step_completion_state("KYC Verification", marked_complete, missing_kyc) == "Needs Redo"


def test_kyc_step_is_complete_only_when_consent_and_all_four_checks_pass():
    verified = {key: {"status": "VERIFIED"} for key in ("pan", "aadhaar", "address", "bank_account")}
    ready = evaluate_preops_readiness("KYC Verification", {"consent_recorded": True, "kyc_results": verified})
    no_consent = evaluate_preops_readiness("KYC Verification", {"consent_recorded": False, "kyc_results": verified})

    assert ready["ready"] is True
    assert preops_step_completion_state("KYC Verification", ["KYC Verification"], ready) == "Completed"
    assert no_consent["ready"] is False
    assert preops_step_completion_state("KYC Verification", ["KYC Verification"], no_consent) == "Needs Redo"


def test_seed_consistency_scan_finds_each_completed_step_without_ready_rules():
    completed = ["Document Scrutiny", "KYC Verification"]
    readiness = {
        "Document Scrutiny": {"ready": True, "error": None},
        "KYC Verification": evaluate_preops_readiness("KYC Verification", {
            "consent_recorded": False, "kyc_results": {},
        }),
    }

    assert incomplete_seeded_preops_completions(completed, readiness) == ["KYC Verification"]


def test_document_scrutiny_matches_category_codes_without_case_sensitivity():
    readiness = evaluate_preops_readiness("Document Scrutiny", {
        "required_documents": ["AADHAAR"],
        "accepted_documents": ["aadhaar"],
    })

    assert readiness["ready"] is True
    assert readiness["items"][0]["done"] is True


def test_document_scrutiny_accepts_legacy_product_category_aliases():
    readiness = evaluate_preops_readiness("Document Scrutiny", {
        "required_documents": ["aadhaar_kyc", "borrower_photo", "salary_slips_3m", "bank_statements_6m"],
        "accepted_documents": ["aadhaar", "photograph", "salary_slips", "bank_statement"],
    })

    assert readiness["ready"] is True
