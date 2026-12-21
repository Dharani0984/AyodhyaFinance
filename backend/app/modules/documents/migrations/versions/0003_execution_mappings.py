"""Independent, versioned product PDF assignments; existing templates remain untouched."""
import sqlalchemy as sa
from alembic import op

revision = "documents_0003_exec_mappings"
down_revision = "documents_0002_app_values"
branch_labels = None
depends_on = None

NAME = "documents_execution_mappings"
KEY = ("product_code", "execution_stage", "language", "version")


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(NAME):
        op.create_table(NAME,
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
            sa.Column("product_code", sa.String(64), nullable=False),
            sa.Column("execution_stage", sa.String(24), nullable=False),
            sa.Column("language", sa.String(8), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("template_ids", sa.JSON(), nullable=False),
            sa.Column("approval_status", sa.String(24), nullable=False),
            sa.Column("maker_id", sa.BigInteger(), nullable=False),
            sa.Column("checker_id", sa.BigInteger()),
            sa.Column("change_reason", sa.String(500), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("approved_at", sa.DateTime()),
            sa.UniqueConstraint(*KEY, name="uq_documents_execution_mapping"))
    else:
        expected = {"id", *KEY, "template_ids", "approval_status", "maker_id", "checker_id",
                    "change_reason", "created_at", "approved_at"}
        if not expected.issubset({col["name"] for col in inspector.get_columns(NAME)}) or not any(
                tuple(item["column_names"]) == KEY for item in inspector.get_unique_constraints(NAME)):
            raise RuntimeError("Existing execution mapping table has incompatible schema; no data was modified")


def downgrade():
    op.drop_table(NAME)
