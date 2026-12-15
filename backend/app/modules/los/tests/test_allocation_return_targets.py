import pytest
from sqlalchemy import BigInteger, Column, MetaData, String, Table

from app.modules.los.api.allocation import resolve_return_target, return_case_query


WORKFLOW = [
    ("Application", "Application Entry"),
    ("Pre-Ops", "Document Scrutiny"),
    ("Pre-Ops", "KYC Verification"),
    ("Pre-Ops", "Screening (dedupe, bureau, CERSAI)"),
    ("Pre-Ops", "Query Clearance"),
    ("Credit", "CAM (Credit Appraisal Memo)"),
    ("Sanction", "Sanction Decision"),
]


def test_manager_can_select_an_earlier_kyc_step_from_sanction():
    assert resolve_return_target(WORKFLOW, "Sanction", "Sanction Decision",
        "Pre-Ops", "KYC Verification") == ("Pre-Ops", "KYC Verification")


@pytest.mark.parametrize("stage,step", [
    ("Sanction", "Sanction Decision"),
    ("Disbursal", "Disbursal"),
    ("Pre-Ops", "Unknown step"),
])
def test_return_target_must_be_a_configured_earlier_step(stage, step):
    with pytest.raises(ValueError):
        resolve_return_target(WORKFLOW, "Sanction", "Sanction Decision", stage, step)


def test_legacy_return_without_target_uses_last_historical_previous_step():
    assert resolve_return_target(WORKFLOW, "Sanction", "Sanction Decision",
        previous_target=("Credit", "CAM (Credit Appraisal Memo)")) == (
            "Credit", "CAM (Credit Appraisal Memo)")


def test_return_case_query_includes_branch_id_for_audit_and_reallocation():
    metadata = MetaData()
    summary = Table("los_summary", metadata,
        Column("application_id", BigInteger), Column("stage", String), Column("sub_stage", String))
    cases = Table("application_details", metadata,
        Column("id", BigInteger), Column("branch_id", BigInteger))

    query = return_case_query(summary, cases, 7)

    assert "branch_id" in query.selected_columns.keys()
