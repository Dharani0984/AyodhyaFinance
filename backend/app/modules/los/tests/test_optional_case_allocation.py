import pytest

from app.modules.los.services.case_allocation_policy import case_allocation_required
from app.modules.los.services.case_data_rework import can_request_change, edit_access


@pytest.mark.parametrize("environment,setting,required", [
    ("development", "false", False),
    ("local", "false", False),
    ("test", "false", False),
    ("uat", "false", True),
    ("production", "false", True),
    ("", "false", True),
    ("development", "true", True),
    ("development", "invalid", True),
    ("development", None, True),
])
def test_local_switch_fails_closed(monkeypatch, environment, setting, required):
    monkeypatch.setenv("ENVIRONMENT", environment)
    if setting is None:
        monkeypatch.delenv("LOS_REQUIRE_CASE_ALLOCATION", raising=False)
    else:
        monkeypatch.setenv("LOS_REQUIRE_CASE_ALLOCATION", setting)
    assert case_allocation_required() is required


@pytest.mark.parametrize("assigned", [None, 99, 5])
def test_role_only_data_edits_preserve_stage_and_role(monkeypatch, assigned):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("LOS_REQUIRE_CASE_ALLOCATION", "false")
    record = {"stage": "Post-Ops", "status": "In Progress", "assignee_user_id": assigned}
    assert edit_access("borrower", record, {"POSTOPS"}, 5)[0]
    assert not edit_access("borrower", record, {"CREDIT"}, 5)[0]
    assert can_request_change(record, {"POSTOPS"}, 5)
    assert not can_request_change(record, {"CREDIT"}, 5)
    assert not edit_access("loan_details", record | {"credit_terms_locked": True}, {"POSTOPS"}, 5)[0]
    assert not can_request_change(record | {"status": "Completed"}, {"POSTOPS"}, 5)
