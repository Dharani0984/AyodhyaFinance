"""Immutable principal opening record for each verified boarded loan."""
import sqlalchemy as sa
from alembic import op

revision = "lms_0003_opening_ledger"
down_revision = "lms_0002_loan_boarding"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    name = "lms_principal_openings"
    fields = {"application_id", "effective_date", "principal_debit", "source_hash", "source_event_id", "recorded_at", "calendar_rule"}
    if not sa.inspect(bind).has_table(name):
        op.create_table(
            name,
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("lms_loan_accounts.application_id"), primary_key=True, autoincrement=False),
            sa.Column("effective_date", sa.Date(), nullable=False),
            sa.Column("principal_debit", sa.Numeric(18, 2), nullable=False),
            sa.Column("source_hash", sa.String(64), nullable=False),
            sa.Column("source_event_id", sa.String(150), nullable=False, unique=True),
            sa.Column("recorded_at", sa.DateTime(), nullable=False),
            sa.Column("calendar_rule", sa.String(40), nullable=False),
            sa.CheckConstraint("principal_debit > 0", name="ck_lms_opening_positive"),
        )
    # MySQL DDL may survive a failed migration. Verify an existing table before
    # retrying and insert missing openings only; do not overwrite any evidence.
    inspector = sa.inspect(bind)
    if ({c["name"] for c in inspector.get_columns(name)} != fields
            or inspector.get_pk_constraint(name)["constrained_columns"] != ["application_id"]
            or not any(c["column_names"] == ["source_event_id"] for c in inspector.get_unique_constraints(name))
            or not any(c["constrained_columns"] == ["application_id"] and c["referred_table"] == "lms_loan_accounts"
                       and c["referred_columns"] == ["application_id"] for c in inspector.get_foreign_keys(name))
            or not any(c["name"] == "ck_lms_opening_positive" for c in inspector.get_check_constraints(name))):
        raise RuntimeError("Existing LMS opening schema differs from the expected schema.")
    meta = sa.MetaData()
    accounts = sa.Table("lms_loan_accounts", meta, autoload_with=bind)
    openings = sa.Table(name, meta, autoload_with=bind)
    a, o = accounts.c, openings.c
    mismatch = sa.or_(a.application_id.is_(None), o.effective_date != a.disbursement_date,
                      o.principal_debit != a.gross_principal, o.source_hash != a.source_hash,
                      o.source_event_id != a.disbursement_event_id, o.calendar_rule != "MONTHLY_ANNIVERSARY_V1")
    if bind.scalar(sa.select(sa.func.count()).select_from(openings.outerjoin(accounts)).where(mismatch)):
        raise RuntimeError("Existing LMS opening records conflict with immutable loan evidence.")
    bind.execute(openings.insert().from_select(
        ["application_id", "effective_date", "principal_debit", "source_hash", "source_event_id", "recorded_at", "calendar_rule"],
        sa.select(a.application_id, a.disbursement_date, a.gross_principal, a.source_hash,
                  a.disbursement_event_id, a.boarded_at, sa.literal("MONTHLY_ANNIVERSARY_V1")).where(
            ~sa.exists(sa.select(1).where(o.application_id == a.application_id)))))


def downgrade():
    if op.get_bind().scalar(sa.select(sa.func.count()).select_from(sa.table("lms_principal_openings"))):
        raise RuntimeError("LMS opening records exist; downgrade would lose data.")
    op.drop_table("lms_principal_openings")
