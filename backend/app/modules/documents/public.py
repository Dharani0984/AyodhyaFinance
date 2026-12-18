"""Public entry points for document pack management."""

def create_router(actor_dependency, identify, context_loader):
    from app.modules.documents.api.router import create_router as build
    return build(actor_dependency, identify, context_loader)


def is_application_pack_signed(application_id):
    from sqlalchemy import select
    from app.shared.db import database, table
    packs = table("documents", "pack_versions")
    with database("documents").connect() as conn:
        row = conn.execute(select(packs.c.id).where(packs.c.application_id == application_id,
            packs.c.status == "SIGNED").limit(1)).first()
    return bool(row)

__all__ = ["create_router", "is_application_pack_signed", "approved_kfs_stamp_amount"]


def approved_kfs_stamp_amount(state_code, sanctioned_amount):
    """Resolve only currently approved KFS stamp duty, using the existing master."""
    from datetime import date
    from decimal import Decimal
    from sqlalchemy import select
    from app.shared.db import database, table
    rules = table("documents", "stamp_duty_rules")
    today = date.today()
    with database("documents").connect() as conn:
        rule = conn.execute(select(rules).where(
            rules.c.state_code == state_code, rules.c.document_type == "KFS",
            rules.c.approval_status == "APPROVED", rules.c.effective_from <= today
        ).order_by(rules.c.version.desc()).limit(1)).mappings().one_or_none()
    if not rule or (rule["effective_to"] and rule["effective_to"] < today):
        raise ValueError("Configure an effective approved KFS stamp duty rule for this state")
    formula = rule["rule_json"]
    if formula.get("calculation") == "FLAT":
        amount = Decimal(str(formula["amount"]))
    elif formula.get("rate_pct") is not None:
        amount = Decimal(str(sanctioned_amount)) * Decimal(str(formula["rate_pct"])) / Decimal("100")
    else:
        raise ValueError("Invalid approved stamp duty rule")
    if rule["cap_amount"] is not None:
        amount = min(amount, Decimal(str(rule["cap_amount"])))
    return amount.quantize(Decimal("0.01"))
