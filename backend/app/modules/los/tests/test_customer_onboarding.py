from datetime import date

from app.modules.los.services.customer_onboarding import validate_profile, clean_draft, borrower_projection


def valid_data():
    return dict(prefix="Mr", first_name="Synthetic", last_name="Applicant", father_name="Father",
                mother_name="Mother", gender="Male", marital_status="Married", spouse_name="Spouse",
                residential_status="Resident", occupation_type="Salaried", sub_occupation_type="Private employee",
                income_category="Salary", email="sample@example.invalid", pan="ABCDE1234F",
                current_house="1", current_street="Example Street", current_landmark="Example Landmark",
                current_place="Hyderabad", current_pincode="500001", current_district="Hyderabad",
                current_proof="AADHAAR", same_address=True, monthly_income="40000", residence_months="60")


LEAD = dict(mobile="9000000001", date_of_birth=date(1990, 1, 1), pan="ABCDE1234F")


def lookup(pin):
    return {"city": "Hyderabad", "state": "Telangana"} if pin == "500001" else None


def test_submission_validates_and_derives_values_server_side():
    values, errors = validate_profile({**valid_data(), "age": 99, "yearly_income": "1", "current_state": "Fake"}, LEAD, lookup, date(2026, 12, 17))
    assert errors == {}
    assert values["age"] == 36
    assert values["yearly_income"] == "480000.00"
    assert values["current_state"] == "Telangana"
    assert values["permanent_state"] == "Telangana"
    projected = borrower_projection(values)
    assert projected["current_address"] == projected["permanent_address"]
    assert projected["years_at_residence"] == "5"


def test_invalid_profile_lists_field_errors_and_no_verified_flag():
    values, errors = validate_profile({**valid_data(), "spouse_name": "", "current_pincode": "999999",
        "pan": "ZZZZZ9999Z", "sub_occupation_type": "Trader", "monthly_income": "NaN", "verified": True}, LEAD, lookup)
    assert {"spouse_name", "current_pincode", "pan", "sub_occupation_type", "monthly_income"} <= errors.keys()
    assert "verified" not in values
    assert "aadhaar" not in clean_draft({"aadhaar": "123456789012"})


def test_permanent_address_is_required_when_not_same():
    _, errors = validate_profile({**valid_data(), "same_address": False}, LEAD, lookup)
    assert "permanent_house" in errors
    assert "permanent_pincode" in errors


def test_malformed_profile_returns_required_errors():
    _, errors = validate_profile(["not", "an", "object"], LEAD, lookup)
    assert "first_name" in errors
    assert "current_pincode" in errors
