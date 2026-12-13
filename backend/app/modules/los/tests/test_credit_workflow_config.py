import importlib.util
from pathlib import Path


MIGRATION = (Path(__file__).resolve().parents[4] / "services" / "los" / "alembic" /
             "versions" / "0036_credit_approval_and_loan_numbers.py")


def _migration():
    spec = importlib.util.spec_from_file_location("credit_workflow_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_credit_approval_moves_into_credit_and_personal_presanction_keeps_conditions_only():
    stages = _migration()._normalize_stages([
        {"code": "Credit", "label": "Credit", "steps": []},
        {"code": "Pre-Sanction", "label": "Pre-Sanction", "steps": []},
    ])
    stages = {stage["label"]: stage for stage in stages}
    assert stages["Credit"]["sub_stages"] == [
        "Credit Allocation", "CAM (Credit Appraisal Memo)", "Deviations", "Recommendation", "Credit Approval"]
    assert stages["Pre-Sanction"]["sub_stages"] == ["Conditions Review"]
    assert not {"Valuation", "Legal (TSR)"}.intersection(stages["Pre-Sanction"]["sub_stages"])

