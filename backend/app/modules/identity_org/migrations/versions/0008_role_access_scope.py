"""Add configurable role scope without expanding existing employee access."""
import sqlalchemy as sa
from alembic import op

revision = "0008_role_access_scope"
down_revision = "0007_lms_roles"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("identity_roles", sa.Column("access_scope", sa.String(16),
                                            nullable=False, server_default="BRANCH"))


def downgrade():
    # Fail closed rather than silently remove an approved broad-access policy.
    roles = sa.table("identity_roles", sa.column("access_scope", sa.String(16)))
    if op.get_bind().execute(sa.select(roles.c.access_scope).where(
            roles.c.access_scope != "BRANCH").limit(1)).first():
        raise RuntimeError("Return all role scopes to Branch through approval before downgrade")
    op.drop_column("identity_roles", "access_scope")
