from app.modules.los.api.preops import merge_verified_borrower_values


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
