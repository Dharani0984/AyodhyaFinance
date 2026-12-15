from app.modules.documents.services.pack_diagnostics import build_pack_diagnostics


def test_pack_diagnostics_report_provenance_and_template_placeholder_values():
    context = {
        "kyc": {"full_name": "Applicant", "pan": "ABCDE1234F", "current_address": None},
        "approved_credit": {"amount": "300000", "tenure_months": 24,
            "annual_interest_rate": "20", "emi": "15000"},
        "approved_fee_breakup": {"total_fees": "2360", "net_disbursal": "297640",
            "gross_sanctioned_amount": "300000"},
        "fee_breakup_locked": False,
        "locked_fee_breakup": None,
        "template_values": {"credit": {"sanction_validity_days": 30},
            "application": {"loan_account_number": "AF2600001"}},
        "_diagnostic_source_data": {"sanction": {}, "step_state": {"Sanction Decision": "In Progress"},
            "kyc_results": {"pan": {"status": "VERIFIED"}, "address": {"status": "MISSING"}}},
    }
    templates = [{"doc_code": "LD-01", "html_body": "{{approved_credit.amount}} {{borrower.current_address}}"}]

    report = build_pack_diagnostics(7, context, templates)

    address = next(item for item in report["kyc"] if item["field"] == "current_address")
    assert address["exists"] is False
    assert address["table"] == "los.application_sections"
    assert "payload.current_address/address" in address["key"]
    placeholder = report["pack_data_builder_placeholders"][1]
    assert placeholder["field"] == "borrower.current_address"
    assert placeholder["exists"] is False
    assert report["sanction_decision"]["status"] == "In Progress"
    assert report["sanction_decision"]["locked_fee_breakup"]["exists"] is False
