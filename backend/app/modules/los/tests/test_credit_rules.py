from decimal import Decimal

from app.modules.los.services.credit_rules import (
    authority_for_amount, calculate_foir, choose_analyst, deviation_authority,
    maximum_eligible_amount, workflow_credit_settings,
)


def test_credit_analyst_manual_and_round_robin_respect_policy_amount_caps():
    candidates = [
        {"id": 3, "role_code": "CREDIT", "workload": 1},
        {"id": 4, "role_code": "CREDIT", "workload": 4},
        {"id": 5, "role_code": "SENIOR_CREDIT", "workload": 0},
    ]
    policy = {"scope": "BRANCH", "role_amount_limits": {"CREDIT": 200000},
              "amount_limits": {"5": 600000}}
    assert choose_analyst(candidates, 250000, policy, "MANUAL", 3) is None
    assert choose_analyst(candidates, 250000, policy, "MANUAL", 5)["id"] == 5
    assert choose_analyst(candidates, 150000, policy, "ROUND_ROBIN")["id"] == 5


def test_income_foir_and_eligible_amount_use_policy_thresholds():
    assert calculate_foir(Decimal("50000"), Decimal("20000")) == Decimal("40.00")
    amount = maximum_eligible_amount(50000, 10000, 50, 20, 24, 10000, 500000)
    assert amount > Decimal("0")
    assert amount <= Decimal("500000")
    assert maximum_eligible_amount(50000, 30000, 50, 20, 24, 10000, 500000) == Decimal("0.00")


def test_deviation_and_authority_matrix_routes_by_type_amount_and_count():
    matrix = {"rules": [
        {"deviation_type": "FOIR", "max_amount": 200000, "max_count": 1, "role": "CREDIT"},
        {"deviation_type": "*", "max_amount": 500000, "max_count": 3, "role": "REGIONAL_CREDIT"},
    ]}
    assert deviation_authority(matrix, "FOIR", 150000, 1)["role"] == "CREDIT"
    assert deviation_authority(matrix, "FOIR", 300000, 2)["role"] == "REGIONAL_CREDIT"
    assert deviation_authority(matrix, "FOIR", 600000, 4) is None
    approval = {"bands": [{"max_amount": 200000, "role": "PRESANCTION"},
                          {"max_amount": 500000, "role": "CHIEF_CREDIT_OFFICER"}]}
    assert authority_for_amount(approval, 200000)["role"] == "PRESANCTION"
    assert authority_for_amount(approval, 300000)["role"] == "CHIEF_CREDIT_OFFICER"
    assert authority_for_amount(approval, 600000) is None


def test_credit_enablement_is_read_from_approved_workflow_product_config():
    workflow = {"products": {"PERSONAL_EMPLOYEE": {
        "credit_workspace": {"enabled": True, "authority_matrix_policy_key": "approved_matrix"}
    }}}
    assert workflow_credit_settings(workflow, "PERSONAL_EMPLOYEE")["enabled"] is True
    assert workflow_credit_settings(workflow, "personal_employee")["enabled"] is True
    # A similarly named flag in product-policy data is deliberately irrelevant.
    assert workflow_credit_settings({"configuration": {"credit_workspace": {"enabled": True}}},
                                    "PERSONAL_EMPLOYEE").get("enabled") is None
