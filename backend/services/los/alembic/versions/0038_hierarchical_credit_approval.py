"""Add auditable hierarchical Credit Approval and delegation records."""
from datetime import date, datetime, timezone
import sqlalchemy as sa
from alembic import op

revision = "0038_hierarchical_credit_approval"
down_revision = "0037_credit_appraisal_workspace"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("credit_approval_chain"):
        op.create_table(
            "credit_approval_chain",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id", ondelete="CASCADE"), nullable=False),
            sa.Column("chain_version", sa.Integer(), nullable=False),
            sa.Column("level_order", sa.Integer(), nullable=False),
            sa.Column("role_code", sa.String(48), nullable=False),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("assigned_to", sa.BigInteger()),
            sa.Column("started_at", sa.DateTime(), nullable=False),
            sa.Column("decided_by", sa.BigInteger()),
            sa.Column("decided_at", sa.DateTime()),
            sa.Column("decision", sa.String(24)),
            sa.Column("remarks", sa.String(1000)),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.UniqueConstraint("application_id", "chain_version", "level_order", name="uq_credit_approval_chain_level"),
        )
        op.create_index("ix_credit_approval_current", "credit_approval_chain",
            ["application_id", "chain_version", "status", "role_code"])
    if not inspector.has_table("credit_approval_delegations"):
        op.create_table(
            "credit_approval_delegations",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
            sa.Column("branch_id", sa.BigInteger(), nullable=False),
            sa.Column("product_code", sa.String(40), nullable=False),
            sa.Column("role_code", sa.String(48), nullable=False),
            sa.Column("approver_id", sa.BigInteger(), nullable=False),
            sa.Column("delegate_id", sa.BigInteger(), nullable=False),
            sa.Column("effective_from", sa.DateTime(), nullable=False),
            sa.Column("effective_to", sa.DateTime(), nullable=False),
            sa.Column("reason", sa.String(500), nullable=False),
            sa.Column("created_by", sa.BigInteger(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime()),
            sa.CheckConstraint("approver_id <> delegate_id", name="ck_credit_delegate_different_user"),
        )
        op.create_index("ix_credit_delegation_active", "credit_approval_delegations",
            ["branch_id", "product_code", "role_code", "effective_from", "effective_to"])

    if inspector.has_table("policy_master"):
        policy = sa.Table("policy_master", sa.MetaData(), autoload_with=bind)
        exists = bind.scalar(sa.select(policy.c.id).where(
            policy.c.product_code == "PERSONAL_EMPLOYEE",
            policy.c.policy_key == "credit_approval_authority_matrix",
            policy.c.status == "DRAFT_PENDING_APPROVAL").limit(1))
        if not exists:
            version = (bind.scalar(sa.select(sa.func.max(policy.c.version)).where(
                policy.c.product_code == "PERSONAL_EMPLOYEE",
                policy.c.policy_key == "credit_approval_authority_matrix")) or 0) + 1
            bind.execute(policy.insert().values(
                product_code="PERSONAL_EMPLOYEE", policy_key="credit_approval_authority_matrix",
                version=version, policy_value={"bands": [
                    {"role": "CREDIT_MANAGER", "max_amount": 300000},
                    {"role": "REGIONAL_CREDIT", "max_amount": 1000000},
                    {"role": "CHIEF_CREDIT_OFFICER", "max_amount": None}],
                    "deviation_authority_policy_key": "credit_deviation_approval_matrix"},
                description="Credit Approval amount authority by product", status="DRAFT_PENDING_APPROVAL",
                effective_from=date.today(), effective_to=None,
                change_reason="Initial hierarchical Credit Approval levels for business review",
                created_by=None, approved_by=None,
                created_at=datetime.now(timezone.utc).replace(tzinfo=None), approved_at=None))


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table_name in ("credit_approval_delegations", "credit_approval_chain"):
        if inspector.has_table(table_name):
            op.drop_table(table_name)
