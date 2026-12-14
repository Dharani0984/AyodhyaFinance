"""Keep CAM tab values and completion per draft version without deleting history."""
import sqlalchemy as sa
from alembic import op


revision = "0041_versioned_cam_tab_drafts"
down_revision = "0040_global_allocation"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("credit_appraisal_draft_heads"):
        op.create_table(
            "credit_appraisal_draft_heads",
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("current_version", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="DRAFT"),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("updated_by", sa.BigInteger(), nullable=False),
            sa.Column("reopen_reason", sa.String(1000)),
        )
    inspector = sa.inspect(bind)
    if not inspector.has_table("credit_appraisal_tab_drafts"):
        op.create_table(
            "credit_appraisal_tab_drafts",
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("cam_version", sa.Integer(), primary_key=True),
            sa.Column("tab_code", sa.String(32), primary_key=True),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("is_complete", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("updated_by", sa.BigInteger(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_cam_tab_draft_version", "credit_appraisal_tab_drafts",
            ["application_id", "cam_version"])

    if not inspector.has_table("credit_appraisal_drafts"):
        return
    legacy = sa.Table("credit_appraisal_drafts", sa.MetaData(), autoload_with=bind)
    heads = sa.Table("credit_appraisal_draft_heads", sa.MetaData(), autoload_with=bind)
    tabs = sa.Table("credit_appraisal_tab_drafts", sa.MetaData(), autoload_with=bind)
    appraisals = None
    if inspector.has_table("credit_appraisals"):
        appraisals = sa.Table("credit_appraisals", sa.MetaData(), autoload_with=bind)
    for row in bind.execute(sa.select(legacy)).mappings():
        existing_head = bind.execute(sa.select(heads).where(
            heads.c.application_id == row["application_id"])).mappings().one_or_none()
        if existing_head:
            continue
        last_submitted = 0
        if appraisals is not None:
            last_submitted = bind.scalar(sa.select(sa.func.max(appraisals.c.version)).where(
                appraisals.c.application_id == row["application_id"])) or 0
        cam_version = max(1, int(last_submitted) + 1)
        updated_at = row["updated_at"]
        bind.execute(heads.insert().values(application_id=row["application_id"],
            current_version=cam_version, status="DRAFT", updated_at=updated_at,
            updated_by=row["updated_by"], reopen_reason=None))
        payload = dict(row["payload"] or {})
        completed = set(row["completed_tabs"] or [])
        for tab_code, tab_payload in payload.items():
            if tab_code.startswith("_"):
                continue
            bind.execute(tabs.insert().values(application_id=row["application_id"],
                cam_version=cam_version, tab_code=tab_code, payload=tab_payload or {},
                is_complete=tab_code in completed, updated_by=row["updated_by"], updated_at=updated_at))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("credit_appraisal_tab_drafts"):
        op.drop_index("ix_cam_tab_draft_version", table_name="credit_appraisal_tab_drafts")
        op.drop_table("credit_appraisal_tab_drafts")
    if inspector.has_table("credit_appraisal_draft_heads"):
        op.drop_table("credit_appraisal_draft_heads")
