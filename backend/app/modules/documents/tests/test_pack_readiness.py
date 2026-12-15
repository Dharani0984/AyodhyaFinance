from app.modules.documents.api.router import pack_readiness_items


def test_pack_readiness_groups_missing_data_by_owning_workflow_step():
    failures = [
        {"code": "KYC_FIELD_MISSING", "field": "kyc.current_address", "message": "Address is missing."},
        {"code": "APPROVED_TERM_MISSING", "field": "amount", "message": "Amount is missing."},
        {"code": "APPROVED_TERM_MISSING", "field": "tenure_months", "message": "Tenure is missing."},
        {"code": "MANDATORY_FIELD_BLANK", "field": "credit.sanction_validity_days", "message": "Validity is missing."},
        {"code": "FEE_BREAKUP_NOT_LOCKED", "field": "locked_fee_breakup", "message": "Fee lock is missing."},
        {"code": "PLACEHOLDER_UNRESOLVED", "field": "ABFPL/PL/LD-01",
         "message": "Template ABFPL/PL/LD-01 contains unresolved fields: borrower.current_address, approved_credit.amount, credit.sanction_validity_days."},
    ]

    items = pack_readiness_items(failures)

    assert len(items) == 3
    assert [(item["owner_stage"], item["owner_step"]) for item in items] == [
        ("Pre-Ops", "KYC Verification"),
        ("Credit", "Credit Approval"),
        ("Sanction", "Sanction Decision"),
    ]
    assert items[0]["templates"] == ["ABFPL/PL/LD-01"]
    assert "Approved amount" in items[1]["missing_fields"]
    assert "Sanction fee breakup lock" in items[2]["missing_fields"]
