"""Seed explicit PSR photo requirements and retain the photo type per upload."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0044_application_stage_psr_photo_policy"
down_revision = "0043_preops_return_state"
branch_labels = None
depends_on = None

PSR_RULES = {
    "psr_photo_allowed_formats": ["jpg", "jpeg", "png"],
    "psr_photo_max_size_mb": 5,
    "psr_photo_min_count": 3,
    "psr_photo_max_count": 10,
    "psr_photo_geo_tag_required": True,
    "psr_photo_timestamp_required": True,
    "psr_photo_required_types": ["house", "business", "selfie_with_customer"],
}


def _update_config(configuration):
    result = dict(configuration or {})
    app = dict(result.get("application_stage") or {})
    for key, value in PSR_RULES.items():
        app[key] = value
    result["application_stage"] = app
    return result


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("application_stage_psr_photos"):
        columns = {item["name"] for item in inspector.get_columns("application_stage_psr_photos")}
        if "photo_type" not in columns:
            op.add_column("application_stage_psr_photos", sa.Column("photo_type", sa.String(40), nullable=True))
            bind.execute(sa.text("UPDATE application_stage_psr_photos SET photo_type = 'legacy' WHERE photo_type IS NULL"))
            with op.batch_alter_table("application_stage_psr_photos") as batch:
                batch.alter_column("photo_type", existing_type=sa.String(40), nullable=False,
                    server_default="legacy")
        with op.batch_alter_table("application_stage_psr_photos") as batch:
            for column, kind in (("latitude", sa.Numeric(9, 6)), ("longitude", sa.Numeric(9, 6)),
                                 ("captured_at", sa.DateTime())):
                if column in columns:
                    batch.alter_column(column, existing_type=kind, nullable=True)

    if inspector.has_table("product_versions"):
        products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
        for row in bind.execute(sa.select(products).where(products.c.product_code == "PERSONAL_EMPLOYEE")).mappings():
            bind.execute(products.update().where(products.c.id == row["id"]).values(
                configuration=_update_config(row["configuration"])))

    if inspector.has_table("workflow_master") and inspector.has_table("workflow_master_versions"):
        master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
        versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
        row = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
        if row:
            config = dict(row["configuration"] or {})
            products = dict(config.get("products") or {})
            product = dict(products.get("PERSONAL_EMPLOYEE") or {})
            product["application_stage"] = {**dict(product.get("application_stage") or {}), **PSR_RULES}
            products["PERSONAL_EMPLOYEE"] = product
            config["products"] = products
            revision_number = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or row["revision"]) + 1
            stamp = datetime.now(timezone.utc).replace(tzinfo=None)
            bind.execute(master.update().where(master.c.id == 1).values(configuration=config,
                revision=revision_number, updated_at=stamp))
            bind.execute(versions.insert().values(revision=revision_number, configuration=config,
                status="APPROVED", maker_id=None, checker_id=None,
                change_reason="Configure Personal/Employee PSR photo capture policy",
                created_at=stamp, approved_at=stamp))


def downgrade():
    # Retain the approved photo settings and photo type history for existing cases.
    pass
