"""Add effective-dated allocation teams, members and stage maps."""
import sqlalchemy as sa
from alembic import op

revision = "0006_global_allocation_teams"
down_revision = "0005_identity_table_prefixes"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "identity_allocation_teams",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("team_code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("manager_user_id", sa.BigInteger(), sa.ForeignKey("identity_users.id")),
        sa.Column("scope_type", sa.String(16), nullable=False, server_default="BRANCH"),
        sa.Column("scope_id", sa.BigInteger()),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("identity_users.id")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("identity_users.id")),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("ix_allocation_teams_code_effective", "identity_allocation_teams", ["team_code", "status", "effective_from", "effective_to"])
    op.create_table(
        "identity_team_members",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("identity_allocation_teams.id"), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("identity_users.id"), nullable=False),
        sa.Column("level", sa.String(48), nullable=False),
        sa.Column("scope_type", sa.String(16), nullable=False, server_default="BRANCH"),
        sa.Column("scope_id", sa.BigInteger()),
        sa.Column("capacity_cap", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("availability", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("leave_from", sa.Date()),
        sa.Column("leave_to", sa.Date()),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()),
        sa.Column("last_assignment_at", sa.DateTime()),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("identity_users.id")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("identity_users.id")),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("ix_team_members_stage_scope", "identity_team_members", ["team_id", "status", "scope_type", "scope_id"])
    op.create_index("ix_team_members_user_effective", "identity_team_members", ["user_id", "effective_from", "effective_to"])
    op.create_table(
        "identity_stage_team_map",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("stage_code", sa.String(40), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("identity_allocation_teams.id"), nullable=False),
        sa.Column("weight", sa.Numeric(8, 3), nullable=False, server_default="1"),
        sa.Column("tat_hours", sa.Numeric(8, 2), nullable=False, server_default="24"),
        sa.Column("auto_assign", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("conflict_rules", sa.JSON(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("identity_users.id")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("identity_users.id")),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_index("ix_stage_team_map_effective", "identity_stage_team_map", ["stage_code", "status", "effective_from", "effective_to"])


def downgrade():
    op.drop_index("ix_stage_team_map_effective", table_name="identity_stage_team_map")
    op.drop_table("identity_stage_team_map")
    op.drop_index("ix_allocation_teams_code_effective", table_name="identity_allocation_teams")
    op.drop_index("ix_team_members_user_effective", table_name="identity_team_members")
    op.drop_index("ix_team_members_stage_scope", table_name="identity_team_members")
    op.drop_table("identity_team_members")
    op.drop_table("identity_allocation_teams")
