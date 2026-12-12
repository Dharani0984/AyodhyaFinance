"""Add durable Pre-Ops KYC, screening, and query timing state."""
import sqlalchemy as sa
from alembic import op

revision = "0033_preops_workspaces"
down_revision = "0032_backfill_employment_income_section"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("preops_case_state"):
        op.create_table(
            "preops_case_state",
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), primary_key=True),
            sa.Column("kyc_consent", sa.JSON(), nullable=False),
            sa.Column("kyc_results", sa.JSON(), nullable=False),
            sa.Column("screening", sa.JSON(), nullable=False),
            sa.Column("completed_steps", sa.JSON(), nullable=False),
            sa.Column("updated_by", sa.BigInteger(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )

    query_columns = {column["name"] for column in inspector.get_columns("application_queries")}
    query_additions = (
        ("linked_field", sa.Column("linked_field", sa.String(120))),
        ("linked_document_id", sa.Column("linked_document_id", sa.BigInteger())),
        ("reason_code", sa.Column("reason_code", sa.String(64))),
        ("due_at", sa.Column("due_at", sa.DateTime())),
        ("tat_paused_at", sa.Column("tat_paused_at", sa.DateTime())),
        ("tat_pause_seconds", sa.Column("tat_pause_seconds", sa.BigInteger(), nullable=False, server_default="0")),
    )
    for column_name, column in query_additions:
        if column_name not in query_columns:
            op.add_column("application_queries", column)
            query_columns.add(column_name)


def downgrade():
    op.drop_column("application_queries", "tat_pause_seconds")
    op.drop_column("application_queries", "tat_paused_at")
    op.drop_column("application_queries", "due_at")
    op.drop_column("application_queries", "linked_document_id")
    op.drop_column("application_queries", "reason_code")
    op.drop_column("application_queries", "linked_field")
    op.drop_table("preops_case_state")
