from decimal import Decimal
from sqlalchemy import Column, DateTime, Integer, JSON, MetaData, String, Table

from app.modules.los.services.credit_rules import (
    approval_action_result, credit_approval_chain, credit_approver_is_independent, credit_delegation_is_active,
    authority_for_amount, calculate_foir, can_access_assigned_credit_case, can_access_credit_queue, choose_analyst,
    credit_analyst_role_codes, credit_case_deviation_data, credit_queue_state_query,
    credit_approval_inbox_query, deviation_authority,
    elapsed_tat_hours,
    maximum_eligible_amount, workflow_credit_settings, super_admin_decision_denied,
)


def test_super_admin_read_only_requires_separate_matching_decision_role():
    assert super_admin_decision_denied({"SUPER_ADMIN"},{"CREDIT_MANAGER"})
    assert not super_admin_decision_denied({"SUPER_ADMIN","CREDIT_MANAGER"},{"CREDIT_MANAGER"})


def test_hierarchical_approval_required_level_uses_amount_and_deviations():
    matrix={"bands":[
        {"role":"CREDIT_MANAGER","max_amount":300000},
        {"role":"REGIONAL_CREDIT","max_amount":1000000},
        {"role":"CHIEF_CREDIT_OFFICER","max_amount":None},
    ]}
    assert credit_approval_chain(matrix,300000)["roles"]==["CREDIT_MANAGER"]
    assert credit_approval_chain(matrix,300001)["required_role"]=="REGIONAL_CREDIT"
    assert credit_approval_chain(matrix,1000000)["required_role"]=="REGIONAL_CREDIT"
    assert credit_approval_chain(matrix,1000001)["required_role"]=="CHIEF_CREDIT_OFFICER"
    assert credit_approval_chain(matrix,250000,["CHIEF_CREDIT_OFFICER"])["required_role"]=="CHIEF_CREDIT_OFFICER"
    assert credit_approval_chain(matrix,900000,["CREDIT_MANAGER"])["required_role"]=="REGIONAL_CREDIT"


def test_approval_forwarding_and_exact_limit_finality():
    assert approval_action_result("CREDIT_MANAGER","CREDIT_MANAGER","APPROVE")=={
        "final":True,"next_role":None,"status":"APPROVED"}
    assert approval_action_result("CREDIT_MANAGER","REGIONAL_CREDIT","APPROVE")=={
        "final":False,"next_role":"REGIONAL_CREDIT","status":"FORWARDED"}
    assert approval_action_result("REGIONAL_CREDIT","CHIEF_CREDIT_OFFICER","ESCALATE")=={
        "final":False,"next_role":"CHIEF_CREDIT_OFFICER","status":"ESCALATED"}
    assert approval_action_result("REGIONAL_CREDIT","CHIEF_CREDIT_OFFICER","SEND_BACK","PREVIOUS")=={
        "final":False,"next_role":"PREVIOUS","status":"SENT_BACK"}
    assert approval_action_result("CREDIT_MANAGER","CREDIT_MANAGER","REJECT")=={
        "final":True,"next_role":None,"status":"REJECTED"}


def test_credit_approval_checker_must_differ_from_cam_and_recommendation_makers():
    assert credit_approver_is_independent(12, 10, 11)
    assert not credit_approver_is_independent(10, 10, 11)
    assert not credit_approver_is_independent(11, 10, 11)


def test_credit_approval_delegation_is_user_role_and_date_bound():
    from datetime import datetime
    delegation={"delegate_id":22,"role_code":"REGIONAL_CREDIT",
        "effective_from":datetime(2026,12,1),"effective_to":datetime(2026,12,31),"revoked_at":None}
    assert credit_delegation_is_active(delegation,22,"REGIONAL_CREDIT",datetime(2026,12,13))
    assert not credit_delegation_is_active(delegation,23,"REGIONAL_CREDIT",datetime(2026,12,13))
    assert not credit_delegation_is_active(delegation,22,"CHIEF_CREDIT_OFFICER",datetime(2026,12,13))
    assert not credit_delegation_is_active(delegation,22,"REGIONAL_CREDIT",datetime(2027,1,1))
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table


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


def test_credit_case_without_deviation_policy_returns_saved_deviations_without_500():
    saved = [{"id": 7, "application_id": 6, "rule_code": "FOIR", "status": "PENDING"}]
    case_rows, deviation_types = credit_case_deviation_data(saved, None)
    assert case_rows == saved
    assert deviation_types == []


def test_credit_case_unwraps_policy_matrix_without_replacing_saved_deviations():
    saved = [{"id": 7, "application_id": 6, "rule_code": "FOIR", "status": "PENDING"}]
    matrix = {"value": {"rules": [{"deviation_type": "FOIR", "role": "CREDIT_MANAGER"},
                                  {"deviation_type": "*", "role": "REGIONAL_CREDIT"}]}}
    case_rows, deviation_types = credit_case_deviation_data(saved, matrix)
    assert case_rows == saved
    assert deviation_types == ["FOIR"]


def test_credit_queue_state_filter_is_built_on_select_not_execute_result():
    state = Table("credit_workflow_state", MetaData(),
        Column("application_id", Integer), Column("assigned_analyst_id", Integer),
        Column("priority", String), Column("tat_due_at", DateTime), Column("tat_breached", Integer))
    statement = credit_queue_state_query(state, [6, 7])
    assert statement.whereclause is not None
    assert str(statement)  # compiling the SQL expression must succeed
    empty_statement = credit_queue_state_query(state, [])
    assert empty_statement.whereclause is not None


def test_credit_enablement_is_read_from_approved_workflow_product_config():
    workflow = {"products": {"PERSONAL_EMPLOYEE": {
        "credit_workspace": {"enabled": True, "authority_matrix_policy_key": "approved_matrix"}
    }}}
    assert workflow_credit_settings(workflow, "PERSONAL_EMPLOYEE")["enabled"] is True
    assert workflow_credit_settings(workflow, "personal_employee")["enabled"] is True
    # A similarly named flag in product-policy data is deliberately irrelevant.
    assert workflow_credit_settings({"configuration": {"credit_workspace": {"enabled": True}}},
                                    "PERSONAL_EMPLOYEE").get("enabled") is None


def test_credit_queue_accepts_configured_manager_and_analyst_roles_only():
    assert can_access_credit_queue({"CREDIT_MANAGER"})
    assert can_access_credit_queue({"CREDIT_ANALYST"})
    assert can_access_credit_queue({"SUPER_ADMIN"})
    assert not can_access_credit_queue({"SM"})


def test_credit_analyst_can_read_only_their_assigned_case():
    assert can_access_assigned_credit_case({"CREDIT_ANALYST"}, 17, 17)
    assert not can_access_assigned_credit_case({"CREDIT_ANALYST"}, 17, 18)
    assert not can_access_assigned_credit_case({"CREDIT_ANALYST"}, 17, None)
    assert can_access_assigned_credit_case({"CREDIT_MANAGER"}, 19, 17)


def test_credit_analyst_role_config_keeps_current_and_legacy_roles():
    assert credit_analyst_role_codes(["SENIOR_CREDIT"]) == [
        "CREDIT", "CREDIT_ANALYST", "SENIOR_CREDIT"
    ]
    assert credit_analyst_role_codes("Credit_Analyst") == ["CREDIT", "CREDIT_ANALYST"]


def test_credit_queue_age_handles_missing_stage_timestamp_and_timezone_values():
    reference = datetime(2026, 12, 13, 12, 0)
    created = datetime(2026, 12, 13, 9, 0)
    assert elapsed_tat_hours(None, created, reference) == 3.0
    assert elapsed_tat_hours(None, None, reference) == 0.0
    assert elapsed_tat_hours(datetime(2026, 12, 13, 11, 0, tzinfo=timezone.utc),
                             None, reference) == 1.0


def test_approval_inbox_select_uses_unique_result_names():
    metadata = MetaData()
    chain = Table("credit_approval_chain", metadata,
        Column("id", Integer), Column("application_id", Integer), Column("chain_version", Integer),
        Column("level_order", Integer), Column("role_code", String), Column("status", String),
        Column("assigned_to", Integer), Column("started_at", DateTime), Column("decided_by", Integer),
        Column("decided_at", DateTime), Column("decision", String), Column("remarks", String), Column("details", JSON))
    applications = Table("application_details", metadata, Column("id", Integer),
        Column("application_number", String), Column("branch_id", Integer))
    summary = Table("los_summary", metadata, Column("application_id", Integer), Column("status", String),
        Column("stage", String), Column("sub_stage", String))
    requirements = Table("loan_requirement", metadata, Column("application_id", Integer),
        Column("product_version_id", Integer), Column("requested_amount", Integer), Column("tenure_months", Integer))
    products = Table("product_versions", metadata, Column("id", Integer), Column("product_code", String))
    state = Table("credit_workflow_state", metadata, Column("application_id", Integer), Column("tat_due_at", DateTime))

    query = credit_approval_inbox_query(chain, applications, summary, requirements, products, state)
    result_names = [column.key for column in query.selected_columns]
    assert len(result_names) == len(set(result_names))
    assert "status" in result_names
    assert "case_status" in result_names
    assert "application_number" in result_names
    assert "tat_due_at" in result_names
