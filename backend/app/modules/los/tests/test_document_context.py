from decimal import Decimal

from app.modules.los.public import _document_borrower_values, _document_credit_terms


def test_document_credit_terms_treats_missing_or_invalid_amount_as_missing_instead_of_crashing():
    assert _document_credit_terms("", 24, "20") == (None, 24, Decimal("20"))
    assert _document_credit_terms("APPROVED_POLICY_REQUIRED", 24, "20") == (
        None, 24, Decimal("20")
    )
    assert _document_credit_terms("300000", 24, "20") == (
        Decimal("300000"), 24, Decimal("20")
    )


def test_document_identity_normalizes_saved_borrower_aliases_and_requires_verified_kyc():
    borrower = {
        "name": "Applicant Name",
        "pan_number": "ABCDE1234F",
        "address": "10 Example Road, Hyderabad",
    }

    normalized, unverified = _document_borrower_values(borrower, {})
    assert normalized["full_name"] == "Applicant Name"
    assert normalized["pan"] == "ABCDE1234F"
    assert normalized["current_address"] == "10 Example Road, Hyderabad"
    assert unverified == {"full_name": None, "pan": None, "current_address": None}

    verified, identity = _document_borrower_values(borrower, {
        "pan": {"status": "VERIFIED"}, "address": {"status": "VERIFIED"},
    })
    assert identity == {
        "full_name": "Applicant Name",
        "pan": "ABCDE1234F",
        "current_address": "10 Example Road, Hyderabad",
    }
    assert verified["pan"] == identity["pan"]


def test_document_identity_does_not_mark_one_failed_kyc_check_as_verified():
    borrower = {"full_name": "Applicant Name", "pan": "ABCDE1234F", "current_address": "10 Example Road"}

    _normalized, identity = _document_borrower_values(borrower, {
        "pan": {"status": "MISMATCH"}, "address": {"status": "VERIFIED"},
    })

    assert identity == {"full_name": None, "pan": None, "current_address": "10 Example Road"}


def test_document_borrower_contact_aliases_from_saved_data():
    normalized, _ = _document_borrower_values({"mobile_number": "saved-phone", "email_address": "saved@example.invalid"}, {})
    assert normalized["mobile"] == "saved-phone"
    assert normalized["email"] == "saved@example.invalid"


def test_document_company_uses_effective_policy_only():
    from app.modules.los.public import _document_company_values
    assert _document_company_values({}) == {}
    assert _document_company_values({"policies": {"company_profile": {
        "legal_name": " Test Company ", "registered_office": "Test address",
        "cin": "", "unrelated": "not a document field"}}}) == {
            "legal_name": "Test Company", "registered_office": "Test address"}
