"""Tie loan number identity to the generated event and enforce immutability."""
import sqlalchemy as sa
from alembic import op

revision = "0039_event_driven_loan_numbers"
down_revision = "0038_hierarchical_credit_approval"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("loan_numbers"):
        return
    columns = {column["name"] for column in inspector.get_columns("loan_numbers")}
    if "generated_event_id" not in columns:
        op.add_column("loan_numbers", sa.Column("generated_event_id", sa.String(36), nullable=True))
    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("loan_numbers")}
    if "uq_loan_number_generated_event_id" not in indexes:
        op.create_index("uq_loan_number_generated_event_id", "loan_numbers", ["generated_event_id"], unique=True)
    counters = sa.Table("loan_number_counters", sa.MetaData(), autoload_with=op.get_bind())
    loan_number_years = sa.table("loan_numbers", sa.column("year_2", sa.String(2)))
    for year_row in op.get_bind().execute(sa.select(loan_number_years.c.year_2).distinct()):
        year_2 = str(year_row[0])
        next_sequence = (op.get_bind().scalar(sa.text(
            "SELECT COALESCE(MAX(sequence_no), 0) + 1 FROM loan_numbers WHERE year_2 = :year_2"
        ), {"year_2": year_2}) or 1)
        key = f"GLOBAL:year:{year_2}"
        if op.get_bind().dialect.name == "mysql":
            from sqlalchemy.dialects.mysql import insert
            op.get_bind().execute(insert(counters).values(series_key=key, year_2=year_2,
                next_sequence=next_sequence).prefix_with("IGNORE"))
        elif op.get_bind().dialect.name == "sqlite":
            from sqlalchemy.dialects.sqlite import insert
            op.get_bind().execute(insert(counters).values(series_key=key, year_2=year_2,
                next_sequence=next_sequence).prefix_with("OR IGNORE"))
        else:
            if op.get_bind().scalar(sa.select(counters.c.series_key).where(counters.c.series_key == key)) is None:
                op.get_bind().execute(counters.insert().values(series_key=key, year_2=year_2,
                    next_sequence=next_sequence))

    if op.get_bind().dialect.name == "sqlite":
        op.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_loan_numbers_identity_immutable
        BEFORE UPDATE ON loan_numbers
        WHEN NEW.status NOT IN ('ACTIVE', 'VOID')
          OR (NEW.status = 'VOID' AND (NEW.void_reason IS NULL OR length(trim(NEW.void_reason)) < 3))
          OR (NEW.status = 'VOID' AND NEW.voided_at IS NULL)
          OR (OLD.status = 'ACTIVE' AND NEW.status = 'ACTIVE' AND (NEW.void_reason IS NOT NULL OR NEW.voided_at IS NOT NULL))
          OR NEW.loan_number IS NOT OLD.loan_number
          OR NEW.application_id IS NOT OLD.application_id
          OR NEW.branch_id IS NOT OLD.branch_id
          OR NEW.product_code IS NOT OLD.product_code
          OR NEW.year_2 IS NOT OLD.year_2
          OR NEW.sequence_no IS NOT OLD.sequence_no
          OR NEW.generated_at IS NOT OLD.generated_at
          OR NEW.approved_by IS NOT OLD.approved_by
          OR NEW.generated_event_id IS NOT OLD.generated_event_id
          OR (OLD.status = 'VOID' AND NEW.status != 'VOID')
          OR (OLD.status = 'VOID' AND (NEW.void_reason IS NOT OLD.void_reason OR NEW.voided_at IS NOT OLD.voided_at))
        BEGIN
          SELECT RAISE(ABORT, 'Loan number identity is immutable');
        END;
        """)
        op.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_loan_numbers_no_delete
        BEFORE DELETE ON loan_numbers BEGIN
          SELECT RAISE(ABORT, 'Loan number history cannot be deleted');
        END;
        """)
    elif op.get_bind().dialect.name == "mysql":
        op.execute("DROP TRIGGER IF EXISTS trg_loan_numbers_identity_immutable")
        op.execute("DROP TRIGGER IF EXISTS trg_loan_numbers_no_delete")
        op.execute("""
        CREATE TRIGGER trg_loan_numbers_identity_immutable BEFORE UPDATE ON loan_numbers
        FOR EACH ROW
        BEGIN
          IF NEW.status NOT IN ('ACTIVE', 'VOID')
             OR (NEW.status = 'VOID' AND (NEW.void_reason IS NULL OR CHAR_LENGTH(TRIM(NEW.void_reason)) < 3))
             OR (NEW.status = 'VOID' AND NEW.voided_at IS NULL)
             OR (OLD.status = 'ACTIVE' AND NEW.status = 'ACTIVE' AND (NEW.void_reason IS NOT NULL OR NEW.voided_at IS NOT NULL))
             OR NOT (NEW.loan_number <=> OLD.loan_number)
             OR NOT (NEW.application_id <=> OLD.application_id)
             OR NOT (NEW.branch_id <=> OLD.branch_id)
             OR NOT (NEW.product_code <=> OLD.product_code)
             OR NOT (NEW.year_2 <=> OLD.year_2)
             OR NOT (NEW.sequence_no <=> OLD.sequence_no)
             OR NOT (NEW.generated_at <=> OLD.generated_at)
             OR NOT (NEW.approved_by <=> OLD.approved_by)
             OR NOT (NEW.generated_event_id <=> OLD.generated_event_id)
             OR (OLD.status = 'VOID' AND NEW.status <> 'VOID')
             OR (OLD.status = 'VOID' AND (NEW.void_reason <> OLD.void_reason OR NEW.voided_at <> OLD.voided_at)) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Loan number identity is immutable';
          END IF;
        END
        """)
        op.execute("""
        CREATE TRIGGER trg_loan_numbers_no_delete BEFORE DELETE ON loan_numbers
        FOR EACH ROW
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Loan number history cannot be deleted'
        """)


def downgrade():
    # Preserve immutable loan number identity and history on rollback.
    pass
