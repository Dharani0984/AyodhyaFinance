"""Pure guards for maker-checker and locked-fee disbursement decisions."""
from app.modules.product_policy.public import fee_breakups_match, validate_net_payout


def lock_issued_sanction_snapshot(product_fields, sanction, fee_breakup, locked_at):
    """Persist the checker-approved sanction and its fee snapshot before customer acceptance."""
    fields = dict(product_fields or {})
    fields.update({
        "sanctioned_amount": sanction["amount"],
        "annual_interest_rate": sanction["annual_interest_rate"],
        "sanctioned_tenure_months": sanction["tenure_months"],
        "sanction_fee_breakup": dict(fee_breakup),
        "sanction_fee_breakup_locked_at": locked_at,
        "sanction_fee_breakup_kfs_reissue_required": False,
    })
    return fields


def sanction_fee_is_locked(fee_breakup, sanction, product_fields):
    """A checker-issued sanction locks fees; customer acceptance is not a prerequisite."""
    if not fee_breakup:
        return False
    sanction = sanction or {}
    product_fields = product_fields or {}
    accepted_snapshot_locked = bool(
        product_fields.get("sanction_fee_breakup") and product_fields.get("sanction_fee_breakup_locked_at")
    )
    issued_snapshot_locked = bool(sanction.get("approved_by") and sanction.get("approved_at"))
    return accepted_snapshot_locked or issued_snapshot_locked


def require_different_employee(maker_id, checker_id, label="maker and checker"):
    if maker_id is not None and int(maker_id) == int(checker_id):
        raise ValueError(f"{label} must be different employees")


def sanction_approval_mode(maker_id, approver_id, decision, single_approval_granted):
    """Same-employee issuance requires an effective grant; rejection still
    requires independent review. Other approval stages do not use this guard."""
    if int(maker_id) != int(approver_id):
        return "MAKER_CHECKER"
    if decision == "APPROVE" and single_approval_granted:
        return "SINGLE_APPROVAL"
    raise ValueError("Sanction maker and checker must be different employees unless Single Approval is granted")


def require_locked_fee_match(accepted_breakup, proposed_breakup):
    if not accepted_breakup or not proposed_breakup or not fee_breakups_match(accepted_breakup, proposed_breakup):
        raise ValueError("Fee breakup differs from the customer-accepted sanction KFS")
    return accepted_breakup


def require_net_payout(fee_breakup, payout_amount):
    return validate_net_payout(fee_breakup, payout_amount)
