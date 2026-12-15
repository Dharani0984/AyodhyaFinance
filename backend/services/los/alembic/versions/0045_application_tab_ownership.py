"""Configure Application tab completion and owning stage from product master."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0045_application_tab_ownership"
down_revision = "0044_application_stage_psr_photo_policy"
branch_labels = None
depends_on = None

TABS = [
    {"code":"summary", "label":"Summary", "required":False},
    {"code":"borrower", "label":"Borrower", "section_codes":["borrower"], "required":True},
    {"code":"financial", "label":"Financial", "section_codes":["employment_income"], "required":True},
    {"code":"parties", "label":"Co-applicants & Guarantors", "section_codes":["co_applicants_guarantors"], "required":False},
    {"code":"references", "label":"References", "section_codes":["references"], "required":True},
    {"code":"communication", "label":"Communication", "section_codes":["communication"], "required":True},
    {"code":"documents", "label":"Documents", "required":True},
    {"code":"psr", "label":"PSR", "section_codes":["psr"], "required":False},
    {"code":"fees", "label":"Fees", "required":False},
    {"code":"timeline", "label":"Timeline", "required":False},
    {"code":"bureau", "label":"Bureau", "owner":"Pre-Ops", "required_at_stage":"Pre-Ops", "required":True},
    {"code":"bank_summary", "label":"Bank Summary", "owner":"Credit", "required_at_stage":"Credit", "required":True},
]


def _set_tabs(configuration):
    result = dict(configuration or {})
    app = dict(result.get("application_stage") or {})
    app["tabs"] = TABS
    result["application_stage"] = app
    return result


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("product_versions"):
        return
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    for row in bind.execute(sa.select(products).where(products.c.product_code == "PERSONAL_EMPLOYEE")).mappings():
        bind.execute(products.update().where(products.c.id == row["id"]).values(
            configuration=_set_tabs(row["configuration"])))
    if not inspector.has_table("workflow_master") or not inspector.has_table("workflow_master_versions"):
        return
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    row = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not row:
        return
    config = dict(row["configuration"] or {})
    products_config = dict(config.get("products") or {})
    product = dict(products_config.get("PERSONAL_EMPLOYEE") or {})
    product["application_stage"] = _set_tabs({"application_stage": product.get("application_stage")})["application_stage"]
    products_config["PERSONAL_EMPLOYEE"] = product
    config["products"] = products_config
    revision_number = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or row["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(configuration=config,
        revision=revision_number, updated_at=stamp))
    bind.execute(versions.insert().values(revision=revision_number, configuration=config,
        status="APPROVED", maker_id=None, checker_id=None,
        change_reason="Configure Application tab completion and stage owners",
        created_at=stamp, approved_at=stamp))


def downgrade():
    # Preserve the configured tab ownership for cases created after this migration.
    pass
