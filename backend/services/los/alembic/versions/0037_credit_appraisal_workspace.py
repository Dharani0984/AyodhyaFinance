"""Persist CAM drafts and immutable versioned memo PDFs."""
import sqlalchemy as sa
from alembic import op

revision = "0037_credit_appraisal_workspace"
down_revision = "0036_credit_approval_and_loan_numbers"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("credit_appraisals"):
        return
    columns = {column["name"] for column in inspector.get_columns("credit_appraisals")}
    if "memo_pdf" not in columns:
        op.add_column("credit_appraisals", sa.Column("memo_pdf", sa.LargeBinary(), nullable=True))
    if "memo_pdf_sha256" not in columns:
        op.add_column("credit_appraisals", sa.Column("memo_pdf_sha256", sa.String(64), nullable=True))
    if not inspector.has_table("credit_appraisal_drafts"):
        op.create_table(
            "credit_appraisal_drafts",
            sa.Column("application_id", sa.BigInteger(),
                sa.ForeignKey("application_details.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("completed_tabs", sa.JSON(), nullable=False),
            sa.Column("updated_by", sa.BigInteger(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("credit_appraisal_drafts"):
        op.drop_table("credit_appraisal_drafts")
    if inspector.has_table("credit_appraisals"):
        columns = {column["name"] for column in inspector.get_columns("credit_appraisals")}
        for column in ("memo_pdf_sha256", "memo_pdf"):
            if column in columns:
                op.drop_column("credit_appraisals", column)
