"""Keep the legacy Sanction acceptance workflow with the Sanction team."""
from datetime import datetime, timezone
from copy import deepcopy

from alembic import op
import sqlalchemy as sa

revision = "0048_sanction_acceptance_owner"
down_revision = "0047_document_mapping_revisions"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    current = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not current:
        return
    config = deepcopy(current["configuration"] or {})
    for flow in (config.get("products") or {}).values():
        if (flow.get("post_sanction_workflow") or {}).get("enabled") is not True:
            continue
        sanction = next((stage for stage in flow.get("stages", [])
                         if stage.get("label") == "Sanction"), {})
        steps = sanction.get("steps", [])
        decision = next((step for step in steps if step.get("label") == "Sanction Decision"), {})
        if decision.get("owner_role") != "SANCTION":
            continue
        for step in steps:
            if step.get("label") == "Customer Acceptance" and step.get("owner_role") == "OPS":
                step["owner_role"] = "SANCTION"
    if config == (current["configuration"] or {}):
        return
    number = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or current["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(
        configuration=config, revision=number, updated_at=stamp))
    bind.execute(versions.insert().values(revision=number, configuration=config,
        status="APPROVED", maker_id=None, checker_id=None,
        change_reason="Correct legacy Customer Acceptance owner to Sanction",
        created_at=stamp, approved_at=stamp))


def downgrade():
    # Preserve the approved owner and existing case history.
    pass
