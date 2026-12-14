"""Persist product-specific document values collected in LOS workflows."""
import sqlalchemy as sa
from alembic import op

revision = "documents_0002_application_values"
down_revision = "documents_0001_foundation"
branch_labels = None
depends_on = None

PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade():
    op.create_table(
        "documents_application_template_values",
        sa.Column("id", PK, primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("values_json", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("application_id", "source", name="uq_documents_app_template_values"),
    )
    op.create_index(
        "ix_documents_app_template_values_application",
        "documents_application_template_values",
        ["application_id", "source"],
    )


def downgrade():
    op.drop_index("ix_documents_app_template_values_application", table_name="documents_application_template_values")
    op.drop_table("documents_application_template_values")
