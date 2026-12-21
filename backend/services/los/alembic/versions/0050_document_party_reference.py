"""Record optional case-party references without relabelling existing documents."""
from alembic import op
import sqlalchemy as sa

revision = "0050_document_party_reference"
down_revision = "0049_query_pause_windows"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    for name in ("application_documents", "application_stage_documents"):
        if "party_reference" not in {column["name"] for column in inspector.get_columns(name)}:
            op.add_column(name, sa.Column("party_reference", sa.String(128), nullable=True))


def downgrade():
    # Leave this additive field and its evidence links intact on code rollback.
    pass
