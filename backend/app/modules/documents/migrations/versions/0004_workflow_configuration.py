"""Independent product/sub-product document rules; never modify issued documents."""
import sqlalchemy as sa
from alembic import op

revision = "documents_0004_workflow_config"
down_revision = "documents_0003_exec_mappings"
branch_labels = None
depends_on = None
NAME = "documents_workflow_configurations"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(NAME):
        op.create_table(NAME,
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
            sa.Column("product_code", sa.String(64), nullable=False),
            sa.Column("sub_product_code", sa.String(64), nullable=False),
            sa.Column("language", sa.String(8), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("rules", sa.JSON(), nullable=False),
            sa.Column("approval_status", sa.String(24), nullable=False),
            sa.Column("maker_id", sa.BigInteger(), nullable=False),
            sa.Column("checker_id", sa.BigInteger()),
            sa.Column("change_reason", sa.String(500), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("approved_at", sa.DateTime()),
            sa.UniqueConstraint("product_code", "sub_product_code", "language", "version", name="uq_documents_workflow_config"))
    else:
        required = {"id", "product_code", "sub_product_code", "language", "version", "rules", "approval_status",
                    "maker_id", "checker_id", "change_reason", "created_at", "approved_at"}
        if not required.issubset({c["name"] for c in inspector.get_columns(NAME)}) or not any(
            tuple(c["column_names"]) == ("product_code", "sub_product_code", "language", "version")
            for c in inspector.get_unique_constraints(NAME)
        ):
            raise RuntimeError("Existing workflow configuration schema is incompatible; no data modified.")


def downgrade():
    # Preserve configuration history; do not silently drop user data.
    raise RuntimeError("Downgrade requires an explicit configuration history backup.")
