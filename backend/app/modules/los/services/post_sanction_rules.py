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


def require_locked_fee_match(accepted_breakup, proposed_breakup):
    if not accepted_breakup or not proposed_breakup or not fee_breakups_match(accepted_breakup, proposed_breakup):
        raise ValueError("Fee breakup differs from the customer-accepted sanction KFS")
    return accepted_breakup


def require_net_payout(fee_breakup, payout_amount):
    return validate_net_payout(fee_breakup, payout_amount)
