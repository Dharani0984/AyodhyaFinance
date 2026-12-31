"""Register unassigned LMS roles; existing employee grants remain unchanged."""
import sqlalchemy as sa
from alembic import op

revision = "0007_lms_roles"
down_revision = "0006_global_allocation_teams"
branch_labels = None
depends_on = None


def upgrade():
    from app.modules.identity_org.services.module_access import LMS_ROLE_NAMES
    roles = sa.table("identity_roles", sa.column("code", sa.String(48)),
                     sa.column("display_name", sa.String(100)), sa.column("status", sa.String(24)))
    existing = set(op.get_bind().execute(sa.select(roles.c.code)).scalars())
    for code, name in LMS_ROLE_NAMES.items():
        if code not in existing:
            op.get_bind().execute(roles.insert().values(code=code, display_name=name, status="active"))


def downgrade():
    # Never delete role identities that may subsequently have approved grants.
    pass
