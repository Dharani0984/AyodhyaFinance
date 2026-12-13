import pytest

from app.modules.los.services.credit_rules import CAM_TAB_ORDER, validate_cam_tab


def test_cam_tab_registry_has_seven_ordered_sections():
    assert CAM_TAB_ORDER == (
        "applicant", "income", "bureau", "bank_analysis", "eligibility",
        "proposed_terms", "risks",
    )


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
    with pytest.raises(ValueError, match="reason"):
        validate_cam_tab("income", changed, declared=declared)
    changed["adjustment_reason"] = "Verified deductions"
    assert validate_cam_tab("income", changed, declared=declared)


def test_bureau_tab_requires_review_confirmation():
    with pytest.raises(ValueError, match="Bureau tab"):
        validate_cam_tab("bureau", {"reviewed": False})
    assert validate_cam_tab("bureau", {"reviewed": True})


@pytest.mark.parametrize("values", [
    {"average_balance": -1, "salary_credit_months": 0, "bounce_count": 0},
    {"average_balance": 0, "salary_credit_months": 1.5, "bounce_count": 0},
    {"average_balance": 0, "salary_credit_months": 0, "bounce_count": -1},
])
def test_bank_analysis_rejects_negative_or_non_integer_counts(values):
    with pytest.raises(ValueError):
        validate_cam_tab("bank_analysis", values)


def test_bank_analysis_accepts_zero_boundary_and_whole_counts():
    assert validate_cam_tab("bank_analysis", {
        "average_balance": 0, "salary_credit_months": "0", "bounce_count": "0.0"
    })


def test_eligibility_requires_server_saved_policy_result_and_routes_each_failure():
    preview = {"rules": [{"rule_code": "FOIR", "passed": False}]}
    values = {"preview": preview, "deviations": [{"rule_code": "FOIR", "deviation_type": "FOIR",
        "reason_code": "EXCEPTION", "mitigant": "Stable additional income"}]}
    with pytest.raises(ValueError, match="refresh"):
        validate_cam_tab("eligibility", values)
    assert validate_cam_tab("eligibility", values, saved_policy_preview=preview)
    values["deviations"] = []
    with pytest.raises(ValueError, match="approval type, reason and mitigant"):
        validate_cam_tab("eligibility", values, saved_policy_preview=preview)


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


@pytest.mark.parametrize("values", [{}, {"risks": "Risk"}, {"mitigants": "Mitigant"}])
def test_risks_tab_requires_risk_and_mitigant(values):
    with pytest.raises(ValueError, match="Risks tab"):
        validate_cam_tab("risks", values)


def test_risks_tab_accepts_both_required_texts_and_unknown_tabs_fail_closed():
    assert validate_cam_tab("risks", {"risks": "Income variance", "mitigants": "Salary history reviewed"})
    with pytest.raises(ValueError, match="valid Credit Appraisal tab"):
        validate_cam_tab("not_a_tab", {})
