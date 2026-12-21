from decimal import Decimal

import pytest

from app.modules.los.services.post_sanction_rules import (
    lock_issued_sanction_snapshot,
    require_different_employee,
    require_locked_fee_match,
    require_net_payout,
    sanction_fee_is_locked,
)
from app.modules.documents.services.document_access import can_generate_pack
from app.modules.documents.services.document_service import validate_document_pack


def test_maker_checker_requires_two_employees():
    require_different_employee(11, 12)
    with pytest.raises(ValueError, match="different employees"):
        require_different_employee(11, 11)


def test_customer_accepted_fee_breakup_is_locked():
    breakup = {"gross_sanctioned_amount":"300000.00","total_fees":"2360.00",
        "net_disbursal":"297640.00","apr_pct":"42.13","charges":[
            {"charge_code":"PROCESSING_FEE","base":"2000.00","gst":"360.00","total":"2360.00"}]}
    assert require_locked_fee_match(breakup, dict(breakup)) is breakup
    changed = dict(breakup, net_disbursal="297000.00")
    with pytest.raises(ValueError, match="customer-accepted"):
        require_locked_fee_match(breakup, changed)


def test_payout_must_equal_locked_net_disbursal():
    breakup = {"net_disbursal":"297640.00"}
    assert require_net_payout(breakup, Decimal("297640.00")) == Decimal("297640.00")
    with pytest.raises(ValueError, match="net disbursal"):
        require_net_payout(breakup, Decimal("300000.00"))


def test_final_credit_sanction_pack_then_acceptance_sequence_does_not_wait_for_acceptance_lock():
    # Final Credit Approval is the frozen source; checker-issued sanction copies those
    # terms and locks its computed fee breakup before Customer Acceptance exists.
    approved_credit = {"amount": "300000.00", "tenure_months": 24,
        "annual_interest_rate": "20.00", "emi": "15000.00"}
    sanction = {"amount": approved_credit["amount"],
        "tenure_months": approved_credit["tenure_months"],
        "annual_interest_rate": approved_credit["annual_interest_rate"],
        "approved_by": 18, "approved_at": "2026-12-14T10:00:00+00:00",
        "valid_until": "2027-01-13"}
    fee = {"gross_sanctioned_amount": "300000.00", "total_fees": "2360.00",
        "net_disbursal": "297640.00", "charges": []}
    fields = lock_issued_sanction_snapshot({"existing_field": "preserved"}, sanction, fee,
        sanction["approved_at"])

    assert fields["existing_field"] == "preserved"
    assert fields["sanction_fee_breakup"] == fee
    assert fields["sanction_fee_breakup_locked_at"] == sanction["approved_at"]
    assert "customer_acceptance" not in sanction
    assert sanction_fee_is_locked(fee, sanction, fields)

    template_values = {
        "application": {"application_number": "APP-TEST-001", "loan_account_number": "AF2600001",
            "full_name": "Test Applicant", "pan": "ABCDE1234F", "current_address": "10 Test Road"},
        "approved_credit": approved_credit,
        "borrower": {"current_address": "10 Test Road"},
        "credit": {"sanction_validity_days": 30},
        "fee_breakup": fee,
        "schedule": {"apr_pct": "42.13", "emi": "15000.00", "amount": "300000.00",
            "tenure_months": 24, "total_repayment": "360000.00",
            "schedule": [{"payment": "15000.00"} for _ in range(24)]},
    }
    context = {"case_stage": "Sanction", "application": template_values["application"],
        "approved_credit": approved_credit, "locked_fee_breakup": fee,
        "approved_fee_breakup": fields["sanction_fee_breakup"], "fee_breakup_locked": True,
        "schedule": template_values["schedule"], "kyc": {"full_name": "Test Applicant",
            "pan": "ABCDE1234F", "current_address": "10 Test Road"},
        "product": {"rate_min_pa": "10", "rate_max_pa": "50"},
        "template_values": template_values, "signers": []}
    template = {"doc_code": "ABFPL/PL/LD-01", "approval_status": "APPROVED", "signers": [],
        "html_body": "{{application.loan_account_number}} {{approved_credit.amount}} "
            "{{approved_credit.annual_interest_rate}} {{approved_credit.emi}} "
            "{{approved_credit.tenure_months}} {{borrower.current_address}} "
            "{{credit.sanction_validity_days}} {{fee_breakup.total_fees}} "
            "{{schedule.apr_pct}} {{schedule.total_repayment}}"}

    assert can_generate_pack({"SANCTION"}, "PRE_DISBURSAL", "Sanction")
    assert validate_document_pack(context, [template]) == []

    # Acceptance can be recorded afterward; it is not part of the pre-disbursal pack gate.
    sanction["customer_acceptance"] = {"mode": "ESIGN"}
    assert sanction["customer_acceptance"]["mode"] == "ESIGN"


def test_single_approval_only_applies_to_authorized_sanction_issuance():
    from app.modules.los.services.post_sanction_rules import sanction_approval_mode
    assert sanction_approval_mode(7, 8, "APPROVE", False) == "MAKER_CHECKER"
    assert sanction_approval_mode(7, 7, "APPROVE", True) == "SINGLE_APPROVAL"
    with pytest.raises(ValueError, match="different employees"):
        sanction_approval_mode(7, 7, "APPROVE", False)
    with pytest.raises(ValueError, match="different employees"):
        sanction_approval_mode(7, 7, "REJECT", True)


def test_sanction_review_is_bound_to_current_issued_manifest():
    from app.modules.los.services.post_sanction_rules import sanction_document_manifest, sanction_documents_reviewed
    docs = [{"id": i, "sha256": str(i), "category": "SANCTION_ORDER" if i < 3 else "KFS"} for i in range(1, 5)]
    state = {"sanction": {"approved_at": "2026-12-18", "document_ids": [1, 2, 3, 4]}, "documents": docs}
    manifest = sanction_document_manifest(state)
    assert not sanction_documents_reviewed(state)
    state["sanction"]["document_review"] = {"reviewed_by": 12, "documents": manifest}
    assert sanction_documents_reviewed(state)
    state["documents"][3]["sha256"] = "changed"
    assert not sanction_documents_reviewed(state)
    state["documents"].pop()
    with pytest.raises(ValueError, match="incomplete"):
        sanction_document_manifest(state)


def test_legacy_sanction_review_uses_latest_order_and_kfs_only():
    from app.modules.los.services.post_sanction_rules import sanction_document_manifest
    docs = [{"id": i, "sha256": str(i), "category": "SANCTION_ORDER" if i % 4 < 2 else "KFS"} for i in range(8)]
    assert set(sanction_document_manifest({"sanction": {"approved_at": "2026-12-18"}, "documents": docs})) == {"4", "5", "6", "7"}


def test_agreement_verification_recognizes_only_prior_sanction_acceptance():
    from app.modules.los.services.post_sanction_rules import agreement_verification_requirements
    settings = {"agreement_verification_checks": ["signatures", "sanction_terms", "custom_review"]}
    assert agreement_verification_requirements(settings, {"configured_documents": [{"id": 1}]}) == [
        "sanction_acceptance", "sanction_terms", "custom_review", "parties", "schedule"]
    assert settings["agreement_verification_checks"][0] == "signatures"
