"""Independent maker-checker document mapping revisions per product variant."""
import sqlalchemy as sa
from alembic import op

revision = "0047_document_mapping_revisions"
down_revision = "0046_application_nominee_preferences"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_document_mapping_revisions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("product_code", sa.String(40), nullable=False),
        sa.Column("sub_product_code", sa.String(40), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("source_product_version_id", sa.BigInteger(), sa.ForeignKey("product_versions.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("previous_items", sa.JSON(), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False),
        sa.Column("checker_id", sa.BigInteger()),
        sa.Column("change_reason", sa.String(500), nullable=False),
        sa.Column("decision_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("effective_from", sa.Date()),
        sa.UniqueConstraint("product_code", "sub_product_code", "revision", name="uq_product_document_mapping_revision"),
    )
    op.create_index("ix_product_document_mapping_status", "product_document_mapping_revisions",
                    ["product_code", "sub_product_code", "status"])


def downgrade():
    op.drop_table("product_document_mapping_revisions")
