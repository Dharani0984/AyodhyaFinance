"""Store explicit Pre-Ops step state when an earlier step is returned."""
import sqlalchemy as sa
from alembic import op

revision = "0043_preops_return_state"
down_revision = "0042_nullable_auto_credit_assignment_actor"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("preops_case_state"):
        columns = {column["name"] for column in inspector.get_columns("preops_case_state")}
        if "step_state" not in columns:
            op.add_column("preops_case_state", sa.Column("step_state", sa.JSON(), nullable=False,
                server_default=sa.text("('{}')")))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("preops_case_state") and "step_state" in {
        column["name"] for column in inspector.get_columns("preops_case_state")
    }:
        op.drop_column("preops_case_state", "step_state")
