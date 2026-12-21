"""Allow automated Credit allocations to have no human assigning actor."""
import sqlalchemy as sa
from alembic import op


revision = "0042_nullable_auto_credit_assignment_actor"
down_revision = "0041_versioned_cam_tab_drafts"
branch_labels = None
depends_on = None


def _alter_actor(bind, actor, *, nullable):
    kwargs = dict(existing_type=actor["type"], existing_nullable=not nullable, nullable=nullable)
    if bind.dialect.name == "sqlite":
        # SQLite versions bundled with Windows Python do not all support
        # ALTER COLUMN ... DROP/SET NOT NULL. Preserve rows, indexes and FKs.
        with op.batch_alter_table("credit_assignments", recreate="always") as batch:
            batch.alter_column("assigned_by", **kwargs)
    else:
        op.alter_column("credit_assignments", "assigned_by", **kwargs)


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("credit_assignments"):
        return
    columns = {column["name"]: column for column in inspector.get_columns("credit_assignments")}
    actor = columns.get("assigned_by")
    if actor and not actor.get("nullable", True):
        _alter_actor(bind, actor, nullable=True)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("credit_assignments"):
        return
    columns = {column["name"]: column for column in inspector.get_columns("credit_assignments")}
    actor = columns.get("assigned_by")
    if actor and actor.get("nullable", True):
        # A downgrade must not silently fabricate a human actor for automated
        # assignments. Refuse while such rows exist.
        if bind.scalar(sa.text("SELECT count(*) FROM credit_assignments WHERE assigned_by IS NULL")):
            raise RuntimeError("Cannot restore required Credit assignment actor while automatic rows exist")
        _alter_actor(bind, actor, nullable=False)
