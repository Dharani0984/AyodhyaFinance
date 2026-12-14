import pytest
from decimal import Decimal

from app.modules.los.services.credit_rules import CAM_RULE_BY_TAB, CAM_TAB_ORDER, cam_decimal, evaluate_cam_readiness, validate_cam_tab


def test_cam_tab_registry_has_seven_ordered_sections():
    assert CAM_TAB_ORDER == (
        "applicant", "income", "bureau", "bank_analysis", "eligibility",
        "proposed_terms", "risks",
    )


@pytest.mark.parametrize("value", [None, "", "not-a-number", "NaN", "Infinity", -1])
def test_cam_calculation_rejects_invalid_or_negative_amounts_before_calculator(value):
    with pytest.raises(ValueError):
        cam_decimal(value, "Amount")


def test_cam_calculation_accepts_zero_and_valid_decimal_amounts():
    assert cam_decimal("0", "Amount") == 0
    assert cam_decimal("0.01", "Amount") == Decimal("0.01")


def test_cam_registry_rules_are_mapped_and_exercised():
    assert set(CAM_RULE_BY_TAB) == set(CAM_TAB_ORDER)
    assert all(rule["field"] and rule["test_id"] == "test_cam_registry_rules_are_mapped_and_exercised"
               for rule in CAM_RULE_BY_TAB.values())
    readiness = evaluate_cam_readiness({}, [])
    assert readiness["ready"] is False
    assert readiness["required"] == 7
    assert all(row["status"] == "Missing" for row in readiness["items"])


@pytest.mark.parametrize("values", [{}, {"analyst_remarks": " "}, {"analyst_remarks": "x"}])
def test_applicant_tab_requires_analyst_remarks(values):
    with pytest.raises(ValueError, match="Applicant tab"):
        validate_cam_tab("applicant", values)


def test_applicant_tab_accepts_remarks():
    assert validate_cam_tab("applicant", {"analyst_remarks": "Reviewed applicant details"})


@pytest.mark.parametrize("assessed", [
    {"monthly_salary": None, "declared_obligations": 0},
    {"monthly_salary": 50000, "declared_obligations": -1},
    {"monthly_salary": "invalid", "declared_obligations": 0},
])
def test_income_tab_rejects_missing_invalid_or_negative_assessed_amounts(assessed):
    with pytest.raises(ValueError):
        validate_cam_tab("income", {"assessed_values": assessed}, declared={})


def test_income_tab_requires_reason_for_changed_declared_values_and_accepts_boundary_zero():
    declared = {"monthly_salary": "50000", "other_income": 0, "declared_obligations": "0",
                "employment_type": "Salaried", "months_with_current_employer": 12}
    unchanged = {"assessed_values": {"monthly_salary": "50000", "other_income": "0",
        "declared_obligations": "0", "employment_type": "Salaried",
        "months_with_current_employer": 12}}
    assert validate_cam_tab("income", unchanged, declared=declared)
    changed = {"assessed_values": {**unchanged["assessed_values"], "monthly_salary": "49000"}}
    with pytest.raises(ValueError, match="[Rr]eason"):
        validate_cam_tab("income", changed, declared=declared)
    changed["adjustment_reason"] = "Verified deductions"
    assert validate_cam_tab("income", changed, declared=declared)


def test_bureau_tab_requires_review_confirmation():
    with pytest.raises(ValueError, match="Bureau tab"):
        validate_cam_tab("bureau", {"reviewed": False})
    assert validate_cam_tab("bureau", {"reviewed": True})


@pytest.mark.parametrize("values", [
    {"source":"MANUAL", "reviewed":True, "score":299, "active_loan_count":0, "overdue_amount":0, "report_date":"2026-12-12", "active_loan_details":"No loans"},
    {"source":"MANUAL", "reviewed":True, "score":901, "active_loan_count":0, "overdue_amount":0, "report_date":"2026-12-12", "active_loan_details":"No loans"},
    {"source":"MANUAL", "reviewed":True, "score":700, "active_loan_count":51, "overdue_amount":0, "report_date":"2026-12-12", "active_loan_details":"Loan details"},
    {"source":"MANUAL", "reviewed":True, "score":700, "active_loan_count":0, "overdue_amount":-1, "report_date":"2026-12-12", "active_loan_details":"No loans"},
    {"source":"MANUAL", "reviewed":True, "score":700, "active_loan_count":0, "overdue_amount":0, "report_date":"2999-01-01", "active_loan_details":"No loans"},
])
def test_manual_bureau_rejects_out_of_range_values(values):
    with pytest.raises(ValueError):
        validate_cam_tab("bureau", values)


def test_manual_bureau_accepts_boundaries():
    assert validate_cam_tab("bureau", {"source":"MANUAL", "reviewed":True, "score":300,
        "active_loan_count":0, "overdue_amount":0, "report_date":"2026-12-12", "active_loan_details":"No loans"})
    assert validate_cam_tab("bureau", {"source":"MANUAL", "reviewed":True, "score":900,
        "active_loan_count":50, "overdue_amount":0, "report_date":"2026-12-12", "active_loan_details":"Loan list reviewed"})


@pytest.mark.parametrize("values", [
    {"average_balance": -1, "salary_credit_count": 0, "salary_credit_average": 0, "bounce_count": 0, "emi_debits": 0},
    {"average_balance": 0, "salary_credit_count": 1.5, "salary_credit_average": 0, "bounce_count": 0, "emi_debits": 0},
    {"average_balance": 0, "salary_credit_count": 0, "salary_credit_average": 0, "bounce_count": -1, "emi_debits": 0},
    {"average_balance": 0, "salary_credit_count": 0, "salary_credit_average": 0, "bounce_count": 0, "emi_debits": -1},
])
def test_bank_analysis_rejects_negative_or_non_integer_counts(values):
    with pytest.raises(ValueError):
        validate_cam_tab("bank_analysis", values)


def test_bank_analysis_accepts_zero_boundary_and_whole_counts():
    assert validate_cam_tab("bank_analysis", {
        "average_balance": 0, "salary_credit_count": "0", "salary_credit_average": 0,
        "bounce_count": "0.0", "emi_debits": 0
    })


def test_eligibility_requires_server_saved_policy_result_and_routes_each_failure():
    preview = {"rules": [{"rule_code": "FOIR", "passed": False}]}
    values = {"preview": preview, "deviations": [{"rule_code": "FOIR", "deviation_type": "FOIR",
        "reason_code": "EXCEPTION", "mitigant": "Stable additional income"}]}
    with pytest.raises(ValueError, match="[Rr]efresh"):
        validate_cam_tab("eligibility", values)
    with pytest.raises(ValueError, match="Choose an approval type"):
        validate_cam_tab("eligibility", {"preview": preview, "deviations": []}, saved_policy_preview=preview)
    assert validate_cam_tab("eligibility", values, saved_policy_preview=preview)


def test_cam_readiness_returns_field_level_issue_for_failed_rule_deviation():
    preview = {"rules": [{"rule_code": "FOIR", "passed": False}]}
    readiness = evaluate_cam_readiness({"eligibility": {"preview": preview, "deviations": []}},
        ["eligibility"], declared={})
    assert readiness["ready"] is False
    issue = next(row for row in readiness["missing_fields"] if row["tab_code"] == "eligibility")
    assert issue["tab"] == "Eligibility"
    assert issue["field_label"] == "Deviation approval type"
    assert issue["rule_code"] == "FOIR"


@pytest.mark.parametrize("values", [
    {"terms": {"amount": 100, "annual_rate_pct": 1, "tenure_months": 1}},
    {"terms": {"amount": 0, "annual_rate_pct": 1, "tenure_months": 1}, "quote": {"emi": 1, "fees": {}}},
    {"terms": {"amount": 100, "annual_rate_pct": 1, "tenure_months": 1}, "quote": {"emi": 1}},
])
def test_proposed_terms_requires_positive_terms_and_calculated_fee_quote(values):
    with pytest.raises(ValueError):
        validate_cam_tab("proposed_terms", values)


def test_proposed_terms_accepts_positive_calculated_quote():
    assert validate_cam_tab("proposed_terms", {
        "terms": {"amount": 100, "annual_rate_pct": 1, "tenure_months": 1},
        "quote": {"emi": "85", "fees": {"net_disbursal": 90}},
    })


@pytest.mark.parametrize("values", [{}, {"risks": "Risk description is adequate", "mitigants": ""}, {"mitigants": "Mitigant description is adequate"}])
def test_risks_tab_requires_risk_and_mitigant(values):
    with pytest.raises(ValueError, match="Risks and mitigants"):
        validate_cam_tab("risks", values)


def test_risks_tab_accepts_both_required_texts_and_unknown_tabs_fail_closed():
    assert validate_cam_tab("risks", {"risks": "Income variance identified", "mitigants": "Salary history reviewed"})
    with pytest.raises(ValueError, match="valid Credit Appraisal tab"):
        validate_cam_tab("not_a_tab", {})


def test_strengths_are_optional_and_have_a_sensible_size_limit():
    assert validate_cam_tab("risks", {"risks": "Income variance identified",
        "mitigants": "Salary history reviewed", "strengths": ""})
    with pytest.raises(ValueError, match="2,000 characters"):
        validate_cam_tab("risks", {"risks": "Income variance identified",
            "mitigants": "Salary history reviewed", "strengths": "x" * 2001})
