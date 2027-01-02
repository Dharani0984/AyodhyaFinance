"""Unified Stage Move, append-only events and transactional in-app notifications."""
from alembic import op
import sqlalchemy as sa

revision = "0054_stage_move"
down_revision = "0053_case_data_rework"
branch_labels = None
depends_on = None

def upgrade():
    pk = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    op.create_table("stage_moves",
        sa.Column("id", pk, primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        # NULL after closure; MySQL permits multiple NULLs in unique indexes.
        sa.Column("active_application_id", sa.BigInteger(), unique=True),
        sa.Column("request_id", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("source_stage", sa.String(40), nullable=False),
        sa.Column("source_step", sa.String(100), nullable=False),
        sa.Column("source_status", sa.String(40), nullable=False),
        sa.Column("source_owner_id", sa.BigInteger()),
        sa.Column("target_stage", sa.String(40), nullable=False),
        sa.Column("target_step", sa.String(100), nullable=False),
        sa.Column("raised_by", sa.BigInteger(), nullable=False),
        sa.Column("issues", sa.JSON(), nullable=False),
        sa.Column("baseline", sa.JSON(), nullable=False),
        sa.Column("approval_snapshot", sa.JSON(), nullable=False),
        sa.Column("changed_fields", sa.JSON(), nullable=False),
        sa.Column("reply", sa.Text()),
        sa.Column("responded_by", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime()),
        sa.UniqueConstraint("application_id", "request_id", name="uq_stage_move_request"))
    op.create_index("ix_stage_moves_case", "stage_moves", ["application_id", "id"])
    op.create_table("stage_move_events",
        sa.Column("id", pk, primary_key=True, autoincrement=True),
        sa.Column("move_id", sa.BigInteger(), sa.ForeignKey("stage_moves.id"), nullable=False),
        sa.Column("actor_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_stage_move_events_move", "stage_move_events", ["move_id", "id"])
    op.create_table("stage_move_notifications",
        sa.Column("id", pk, primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.BigInteger(), sa.ForeignKey("stage_move_events.id"), nullable=False),
        sa.Column("move_id", sa.BigInteger(), sa.ForeignKey("stage_moves.id"), nullable=False),
        sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("recipient_id", sa.BigInteger(), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime()),
        sa.UniqueConstraint("event_id", "recipient_id", name="uq_stage_move_event_recipient"))
    op.create_index("ix_stage_move_notification_recipient", "stage_move_notifications", ["recipient_id", "read_at", "id"])

def downgrade():
    # Business history is non-destructive. Rollback requires a reviewed migration.
    raise RuntimeError("Stage Move history must be retained; use a forward migration.")
