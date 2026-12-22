"""Serialize customer identity allocation without merging historical customers."""
import sqlalchemy as sa
from alembic import op

revision = "0004_customer_number_guard"
down_revision = "0003_customer_onboarding"
branch_labels = None
depends_on = None


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("customer_identity_guard"):
        guard = op.create_table("customer_identity_guard",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("revision", sa.BigInteger(), nullable=False))
    else:
        guard = sa.Table("customer_identity_guard", sa.MetaData(), autoload_with=op.get_bind())
    if op.get_bind().scalar(sa.select(guard.c.id).where(guard.c.id == 1)) is None:
        op.bulk_insert(guard, [{"id": 1, "revision": 0}])


def downgrade():
    op.drop_table("customer_identity_guard")
