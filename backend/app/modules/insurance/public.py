"""Public entry points for credit-life insurance."""

def create_router(actor_dependency, identify, context_loader):
    from app.modules.insurance.api.router import create_router as build
    return build(actor_dependency, identify, context_loader)


def record_customer_esign_consent(application_id, signer_name, provider_reference):
    """Confirm a recorded election only after the borrower is in a successful pack session."""
    from datetime import datetime, timezone
    from sqlalchemy import select
    from app.shared.db import database, table
    from app.modules.los.public import current_revision_time
    corrected_at = current_revision_time(application_id)
    target = table("insurance", "elections")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("insurance").begin() as conn:
        rows = conn.execute(select(target).where(target.c.application_id == application_id,
            target.c.status == "PENDING_CUSTOMER_ESIGN").with_for_update()).mappings().all()
        count = 0
        for row in rows:
            if corrected_at and row["created_at"] < corrected_at:
                continue
            count += 1
            new_status = "ELECTED" if row["election"] == "OPT_IN" else "DECLINED"
            conn.execute(target.update().where(target.c.id == row["id"]).values(
                status=new_status, consent_mode="CUSTOMER_ESIGN", consent_reference=provider_reference,
                consent_signer_name=signer_name, consent_recorded_at=now, updated_at=now))
    return count


def get_application_election(application_id):
    from sqlalchemy import select
    from app.shared.db import database, table
    elections = table("insurance", "elections")
    with database("insurance").connect() as conn:
        row = conn.execute(select(elections).where(elections.c.application_id == application_id).order_by(elections.c.id.desc()).limit(1)).mappings().one_or_none()
    return dict(row) if row else None

__all__ = ["create_router", "get_application_election", "record_customer_esign_consent"]
