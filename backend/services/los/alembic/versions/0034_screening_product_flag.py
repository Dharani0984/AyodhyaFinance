"""Add a default-on negative-list flag to each product workflow configuration."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0034_screening_product_flag"
down_revision = "0033_preops_workspaces"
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
    changed = False
    for product_code, product_config in list(products.items()):
        if not isinstance(product_config, dict):
            continue
        if "negative_list_enabled" not in product_config:
            products[product_code] = {**product_config, "negative_list_enabled": True}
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
        change_reason="Default-on per-product negative-list screening configuration",
        created_at=stamp, approved_at=stamp))


def downgrade():
    # Preserve live screening settings and approved workflow history.
    pass
