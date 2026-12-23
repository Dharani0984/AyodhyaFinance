"""Append-only correction and invalidation history; existing cases stay unchanged."""
import sqlalchemy as sa
from alembic import op

revision = "0053_case_data_rework"
down_revision = "0052_loan_customer_identity"
branch_labels = None
depends_on = None


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("case_data_changes"):
        op.create_table("case_data_changes",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
            sa.Column("section_code", sa.String(64), nullable=False),
            sa.Column("action", sa.String(24), nullable=False),
            sa.Column("reason", sa.String(500), nullable=False),
            sa.Column("actor_id", sa.BigInteger(), nullable=False),
            sa.Column("changed_fields", sa.JSON(), nullable=False),
            sa.Column("old_values", sa.JSON(), nullable=False),
            sa.Column("new_values", sa.JSON(), nullable=False),
            sa.Column("dependencies", sa.JSON(), nullable=False),
            sa.Column("superseded_snapshot", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False))
        op.create_index("ix_case_data_changes_case", "case_data_changes", ["application_id", "id"])


def downgrade():
    # Correction history is business evidence; never delete it.
    pass
