"""Keep exact query pause windows for downstream working-time TAT."""
from alembic import op
import sqlalchemy as sa

revision = "0049_query_pause_windows"
down_revision = "0048_sanction_acceptance_owner"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "tat_pause_windows" not in {
        column["name"] for column in sa.inspect(bind).get_columns("application_queries")
    }:
        op.add_column("application_queries", sa.Column("tat_pause_windows", sa.JSON(), nullable=True))


def downgrade():
    # A rolling rollback does not require removing this optional column.
    # Retain recorded windows: they are operational timing evidence.
    pass
