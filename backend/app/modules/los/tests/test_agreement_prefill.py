import pytest

from app.modules.los.services.agreement_prefill import agreement_prefill


def prefill(**overrides):
    values = {"borrower": {"full_name": "Synthetic Borrower"}, "parties_payload": {"parties": []},
                  "co_borrower": {}, "guarantor": {}, "product_configuration": {}, "fee": {}, "fee_locked": False,
                  "insurance": {}}
    return agreement_prefill(**(values | overrides))


def test_parties_explicitly_absent_do_not_require_guarantor_or_co_borrower_names():
    result = prefill()
    assert result["borrower_and_co_borrower_names"] == "Synthetic Borrower"
    assert result["co_borrower_names"] == result["guarantor_names"] == "Not applicable"


def test_multiple_parties_use_saved_names_and_do_not_drop_same_name():
    result = prefill(parties_payload={"parties": [
        {"party_id": "C1", "party_type": "CO_APPLICANT", "full_name": "Synthetic Co"},
        {"party_id": "C2", "party_type": "CO_APPLICANT", "full_name": "Synthetic Co"},
        {"party_id": "G1", "party_type": "GUARANTOR", "full_name": "Synthetic Guarantor"},
    ]})
    assert result["borrower_and_co_borrower_names"] == "Synthetic Borrower; Synthetic Co; Synthetic Co"
    assert result["guarantor_names"] == "Synthetic Guarantor"


@pytest.mark.parametrize("overrides", [
    {"parties_payload": {}},
    {"parties_payload": {"parties": [{"party_type": "CO_APPLICANT", "full_name": ""}]}},
    {"parties_payload": {"parties": []}, "co_borrower": {"full_name": "Conflicting legacy"}},
    {"product_configuration": {"co_borrower_required": True}},
])
def test_missing_incomplete_conflicting_or_required_party_stays_unresolved(overrides):
    result = prefill(**overrides)
    assert result["co_borrower_names"] is None
    assert result["borrower_and_co_borrower_names"] is None


def test_legacy_named_party_remains_available():
    assert prefill(parties_payload={}, co_borrower={"name": "Legacy Co"})[
        "borrower_and_co_borrower_names"] == "Synthetic Borrower; Legacy Co"


def test_company_signer_comes_from_case_product_configuration():
    result = prefill(product_configuration={"company_authorized_signatory": {
        "name": "Synthetic Officer", "designation": "Authorised Signatory"}})
    assert result["company_signatory_name"] == "Synthetic Officer"
    assert result["company_signatory_designation"] == "Authorised Signatory"


@pytest.mark.parametrize("locked,rows,expected", [
    (True, [{"charge_code": "PROCESSING_FEE", "base": "100", "gst": "18", "total": "118"}], "118.00"),
    (False, [{"charge_code": "PROCESSING_FEE", "base": "100", "gst": "18", "total": "118"}], None),
    (True, [{"charge_code": "PROCESSING_FEE", "base": "100", "gst": "18", "total": "119"}], None),
    (True, [], None),
    (True, [{"charge_code": "PROCESSING_FEE", "base": 0, "gst": 0, "total": 0}], "0.00"),
    (True, [{"charge_code": "PROCESSING_FEE", "base": "nan", "gst": 0, "total": 0}], None),
    (True, [{"charge_code": "PROCESSING_FEE", "base": 0, "gst": 0, "total": 0}] * 2, None),
])
def test_processing_fee_only_from_consistent_locked_snapshot(locked, rows, expected):
    assert prefill(fee={"charges": rows}, fee_locked=locked)["processing_fee_including_gst"] == expected


def test_declined_insurance_explicitly_not_applicable():
    result = prefill(insurance={"election": "OPT_OUT", "election_status": "DECLINED", "premium_total": "0"})
    assert result["credit_life_cover"] == "Not opted"
    assert result["insurance_premium_display"] == "0.00"
    assert result["insurance_payment_basis"] == "Not applicable"


def test_elected_policy_premium_does_not_assume_payment_method_or_coverage_issued():
    result = prefill(insurance={"election": "OPT_IN", "election_status": "ELECTED",
                               "master_policy_number": "TEST", "premium_total": "200"})
    assert result["credit_life_cover"] == "Opted"
    assert result["insurance_premium_display"] == "200.00"
    assert "insurance_payment_basis" not in result
    assert "total_amount_repayable" not in result


def test_missing_insurance_or_unapproved_plan_does_not_default():
    assert "insurance_premium_display" not in prefill()
    assert "insurance_premium_display" not in prefill(insurance={
        "election": "OPT_IN", "election_status": "ELECTED", "premium_total": "200"})
    assert "credit_life_cover" not in prefill(insurance={"election": "OPT_OUT"})


def test_execution_and_legal_policy_fields_are_never_invented():
    result = prefill()
    for key in ("borrower_identity", "co_borrower_intro", "execution_date", "execution_place",
                "emi_due_date_rule", "interest_basis", "cooling_off_days", "penal_annual_rate",
                "grievance_email", "jurisdiction_seat", "irr_display", "total_amount_repayable"):
        assert key not in result

@pytest.mark.parametrize("election,status,premium,expected", [
    ("OPT_OUT", "PENDING_CUSTOMER_ESIGN", "0", "Not opted"),
    ("OPT_IN", "PENDING_CUSTOMER_ESIGN", "200", "Opted"),
    ("OPT_OUT", "DECLINED", "100", None),
    ("OPT_OUT", "DECLINED", None, None),
    ("OPT_IN", "DECLINED", "200", None),
])
def test_print_recorded_choice_before_signature_without_inventing_consent(election, status, premium, expected):
    result = prefill(insurance={"election": election, "election_status": status,
                               "premium_total": premium, "master_policy_number": "TEST"})
    assert result.get("credit_life_cover") == expected


def test_generated_fields_resolve_but_unconfirmed_legal_terms_remain_blocked():
    from app.modules.documents.services.document_service import missing_template_data
    from app.modules.documents.services.pack_diagnostics import build_pack_diagnostics
    template = {"doc_code": "SYNTHETIC", "html_body":
                "{{agreement.borrower_and_co_borrower_names}} {{agreement.execution_date}}"}
    values = {"agreement": prefill()}
    assert missing_template_data(template, values) == ["agreement.execution_date"]
    report = build_pack_diagnostics(1, {"template_values": values}, [template])
    rows = {row["field"]: row for row in report["pack_data_builder_placeholders"]}
    assert rows["agreement.borrower_and_co_borrower_names"]["exists"]
    assert rows["agreement.borrower_and_co_borrower_names"]["table"] == "los.application_sections"
    assert not rows["agreement.execution_date"]["exists"]


@pytest.mark.parametrize("amount,expected", [
    ("200000", "Two Lakh"),
    ("10000000.50", "One Crore and Fifty Paise"),
    ("1234567.89", "Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Eighty Nine Paise"),
    ("0.50", "Zero and Fifty Paise"),
    ("0", None), ("-100", None), ("1.001", None), ("NaN", None), ("", None),
])
def test_amount_in_words_exact_indian_currency(amount, expected):
    from app.modules.los.services.agreement_prefill import amount_in_words
    assert amount_in_words(amount) == expected


@pytest.mark.parametrize("value,expected", [
    ("2027-01-02", "02-01-2027"),
    ("2027-01-01T20:00:00", "02-01-2027"),
    ("2027-01-01T20:00:00Z", "02-01-2027"),
    ("2027-01-02T01:30:00+05:30", "02-01-2027"),
    ("invalid", None), (None, None),
])
def test_saved_date_ist_only(value, expected):
    from app.modules.los.services.agreement_prefill import document_date
    assert document_date(value) == expected


def test_schedule_interest_requires_reconciled_complete_rows():
    from app.modules.los.services.agreement_prefill import scheduled_interest
    rows = [{"payment": "110", "principal": "100", "interest": "10"},
            {"payment": "105", "principal": "100", "interest": "5"}]
    assert scheduled_interest({"schedule": rows, "total_repayment": "215"}, "200") == "15.00"
    assert scheduled_interest({"schedule": rows, "total_repayment": "212"}, "200") is None
    assert scheduled_interest({"schedule": rows, "total_repayment": "215"}, "201") is None
    assert scheduled_interest({"schedule": [{"payment": "10", "principal": "10"}], "total_repayment": "10"}, "10") is None
    assert scheduled_interest({"schedule": [{"payment": "10", "principal": "10", "interest": "9"}], "total_repayment": "10"}, "10") is None


def test_fee_base_and_gst_share_the_validated_total():
    fee = {"charges": [{"charge_code": "PROCESSING_FEE", "base": "100", "gst": "18", "total": "118"}]}
    result = prefill(fee=fee, fee_locked=True)
    assert result["processing_fee_base"] == "100.00"
    assert result["processing_fee_gst"] == "18.00"
    assert prefill(fee=fee, fee_locked=False)["processing_fee_base"] is None
