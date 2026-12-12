"""Configure verification tabs and optional KYC providers per product."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0035_verification_checklist_settings"
down_revision = "0034_screening_product_flag"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("workflow_master") or not inspector.has_table("workflow_master_versions"):
        return
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    current = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if current is None:
        return
    configuration = dict(current["configuration"] or {})
    products = dict(configuration.get("products") or {})
    checks = {
        "KYC Verification": ["pan", "aadhaar", "address", "bank_account"],
        "Screening": ["dedupe", "bureau", "negative_list"],
        "Query Clearance": ["queries"],
        "Bank Verification": ["bank_account"],
    }
    providers = {name: "mock" for name in ("pan", "aadhaar", "address", "bank_account")}
    changed = False
    for code, product in products.items():
        if not isinstance(product, dict):
            continue
        updated = dict(product)
        if "verification_checks" not in updated:
            updated["verification_checks"] = checks
        if "kyc_providers" not in updated:
            updated["kyc_providers"] = providers
        if updated != product:
            products[code] = updated
            changed = True
    if not changed:
        return
    configuration["products"] = products
    revision_number = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or current["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == current["id"]).values(
        configuration=configuration, revision=revision_number, updated_at=stamp))
    bind.execute(versions.insert().values(revision=revision_number, configuration=configuration,
        status="APPROVED", maker_id=None, checker_id=None,
        change_reason="Configure verification checklist tabs and optional KYC providers per product",
        created_at=stamp, approved_at=stamp))


def downgrade():
    # Preserve approved workflow settings and history.
    pass
