"""Extend checklist records for the unified documents master; preserve historic mappings."""
import sqlalchemy as sa
from alembic import op

revision = "0051_simple_documents_master"
down_revision = "0050_document_party_reference"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if "master_config" not in {c["name"] for c in sa.inspect(connection).get_columns("document_checklist_versions")}:
        op.add_column("document_checklist_versions", sa.Column("master_config", sa.JSON(), nullable=True))


def downgrade():
    # Do not discard user-entered configuration.
    pass
