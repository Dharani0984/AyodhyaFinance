"""Transfer immutable verified LOS payout snapshots into the LMS schema."""
import sqlalchemy as sa
from alembic import op

revision = "lms_0002_loan_boarding"
down_revision = "lms_0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "lms_loan_accounts",
        sa.Column("application_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("application_number", sa.String(100), nullable=False, unique=True),
        sa.Column("loan_number", sa.String(32), nullable=False, unique=True),
        sa.Column("customer_id", sa.BigInteger(), nullable=False),
        sa.Column("customer_number", sa.String(80), nullable=False),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("product_code", sa.String(80), nullable=False),
        sa.Column("sub_product_code", sa.String(80), nullable=False),
        sa.Column("borrower_name", sa.String(200), nullable=False),
        sa.Column("gross_principal", sa.Numeric(18, 2), nullable=False),
        sa.Column("net_disbursal", sa.Numeric(18, 2), nullable=False),
        sa.Column("annual_interest_rate", sa.Numeric(12, 6), nullable=False),
        sa.Column("tenure_months", sa.Integer(), nullable=False),
        sa.Column("disbursement_date", sa.Date(), nullable=False),
        sa.Column("utr", sa.String(100), nullable=False),
        sa.Column("simulated", sa.Boolean(), nullable=False),
        sa.Column("parties", sa.JSON(), nullable=False),
        sa.Column("mandate", sa.JSON()),
        sa.Column("fee_lines", sa.JSON(), nullable=False),
        sa.Column("total_gst", sa.Numeric(18, 2), nullable=False),
        sa.Column("repayment_schedule", sa.JSON(), nullable=False),
        sa.Column("approval_id", sa.BigInteger(), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False),
        sa.Column("checker_id", sa.BigInteger(), nullable=False),
        sa.Column("disbursement_event_id", sa.String(150), nullable=False, unique=True),
        sa.Column("boarding_event_id", sa.String(150), nullable=False, unique=True),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("boarded_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("gross_principal > 0 AND net_disbursal > 0 AND net_disbursal <= gross_principal", name="ck_lms_boarding_amounts"),
        sa.CheckConstraint("maker_id <> checker_id", name="ck_lms_boarding_checker"),
    )
    op.create_index("ix_lms_account_branch_mode", "lms_loan_accounts", ["branch_id", "simulated", "application_id"])
    op.create_table(
        "lms_boarding_issues",
        sa.Column("application_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("application_number", sa.String(100), nullable=False),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("simulated", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(255), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime()),
    )
    op.create_index("ix_lms_issue_branch_mode", "lms_boarding_issues", ["branch_id", "simulated", "resolved_at"])


def downgrade():
    # Never discard boarded loans or their diagnostic history.
    bind = op.get_bind()
    for name in ("lms_loan_accounts", "lms_boarding_issues"):
        if bind.scalar(sa.select(sa.func.count()).select_from(sa.table(name))):
            raise RuntimeError("LMS boarding records exist; downgrade would lose data.")
    op.drop_table("lms_boarding_issues")
    op.drop_table("lms_loan_accounts")
