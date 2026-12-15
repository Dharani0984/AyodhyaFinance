import pytest

from app.modules.los.api.allocation import resolve_return_target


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
