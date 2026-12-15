from app.modules.los.api.preops import merge_verified_borrower_values
from app.modules.los.public import _document_borrower_values
from app.modules.los.services.borrower_identity import current_borrower_address, normalize_birth_date


def test_verified_identity_fields_are_saved_for_document_generation():
    borrower = merge_verified_borrower_values({}, "pan", {
        "pan": "ABCDE1234F", "full_name": "Demo Borrower", "date_of_birth": "1992-08-15",
    })
    borrower = merge_verified_borrower_values(borrower, "address", {"current_address": "10 Sample Road"})

    assert borrower["full_name"] == "Demo Borrower"
    assert borrower["pan"] == "ABCDE1234F"
    assert borrower["current_address"] == "10 Sample Road"
    assert borrower["kyc_verified"]["date_of_birth"] == "1992-08-15"


def test_aadhaar_value_is_always_reduced_to_last_four_digits():
    borrower = merge_verified_borrower_values({}, "aadhaar", {"aadhaar_last_four": "123456789012"})

    assert borrower["kyc_verified"]["aadhaar_last_four"] == "XXXX9012"
    assert "123456789012" not in str(borrower)


def test_seeded_residential_address_flows_through_preops_kyc_into_document_pack_values():
    # APP-CAM-DEMO-001 historically stores its address under residential_address.
    borrower = {"full_name": "Demo CAM Applicant", "residential_address": "Branch 1, Demo Residence"}
    document_address = current_borrower_address(borrower)
    assert document_address == "Branch 1, Demo Residence"

    verified_borrower = merge_verified_borrower_values(
        borrower, "pan", {"pan": "ABCDE1234F", "full_name": "Demo CAM Applicant",
                           "date_of_birth": "1992-08-15"},
    )
    verified_borrower = merge_verified_borrower_values(
        verified_borrower, "address", {"current_address": document_address},
    )
    _normalized, kyc_values = _document_borrower_values(verified_borrower, {
        "pan": {"status": "VERIFIED"}, "address": {"status": "VERIFIED"},
    })

    assert kyc_values == {
        "full_name": "Demo CAM Applicant",
        "pan": "ABCDE1234F",
        "current_address": "Branch 1, Demo Residence",
    }


def test_kyc_birth_date_formats_compare_as_the_same_calendar_date():
    assert normalize_birth_date("1992-08-15") == "1992-08-15"
    assert normalize_birth_date("15-08-1992") == "1992-08-15"
    assert normalize_birth_date("15/08/1992") == "1992-08-15"
    assert normalize_birth_date("not a date") is None
