"""Configure nominee relationships, adult age and communication channel options."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0046_application_nominee_preferences"
down_revision = "0045_application_tab_ownership"
branch_labels = None
depends_on = None


def _update_app(app):
    app = dict(app or {})
    app["nominee"] = dict(app.get("nominee") or {}) | {
        "required": True,
        "allowed_relationships": ["Spouse", "Parent", "Father", "Mother", "Child", "Son",
            "Daughter", "Sibling", "Brother", "Sister", "Other"],
        "minimum_age_years": 18,
        "age_reference": "TODAY",
    }
    app["communication"] = dict(app.get("communication") or {}) | {
        "languages": ["English", "Telugu"],
        "channels": ["SMS", "Email", "WhatsApp", "Post"],
    }
    sections = dict(app.get("sections") or {})
    communication = dict(sections.get("communication") or {})
    communication["mandatory_fields"] = ["nominee_name", "nominee_date_of_birth", "nominee_relation",
        "nominee_mobile", "nominee_address", "communication_language", "communication_channels"]
    sections["communication"] = communication
    app["sections"] = sections
    return app


def _update(configuration):
    result = dict(configuration or {})
    result["application_stage"] = _update_app(result.get("application_stage") or {})
    return result


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    rows = bind.execute(sa.select(products).where(products.c.product_code == "PERSONAL_EMPLOYEE")).mappings().all()
    for row in rows:
        bind.execute(products.update().where(products.c.id == row["id"]).values(
            configuration=_update(row["configuration"])))

    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    workflow = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not workflow:
        return
    configuration = dict(workflow["configuration"] or {})
    products_config = dict(configuration.get("products") or {})
    product = dict(products_config.get("PERSONAL_EMPLOYEE") or {})
    product["application_stage"] = _update_app(product.get("application_stage") or {})
    products_config["PERSONAL_EMPLOYEE"] = product
    configuration["products"] = products_config
    revision_number = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or workflow["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(
        configuration=configuration, revision=revision_number, updated_at=stamp))
    bind.execute(versions.insert().values(revision=revision_number, configuration=configuration,
        status="APPROVED", maker_id=None, checker_id=None,
        change_reason="Personal/Employee nominee and communication preferences",
        created_at=stamp, approved_at=stamp))


def downgrade():
    # Keep approved product configuration intact; downgrade must not erase customer data.
    pass
