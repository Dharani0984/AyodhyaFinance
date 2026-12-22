"""Retain the customer identity associated with issued loan numbers."""
import sqlalchemy as sa
from alembic import op

revision = "0052_loan_customer_identity"
down_revision = "0051_simple_documents_master"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "customer_id" not in {c["name"] for c in sa.inspect(bind).get_columns("loan_numbers")}:
        op.add_column("loan_numbers", sa.Column("customer_id", sa.BigInteger(), nullable=True))
    op.execute("DROP TRIGGER IF EXISTS trg_loan_number_customer_immutable")
    op.execute("""UPDATE loan_numbers SET customer_id = (
        SELECT application_details.customer_id FROM application_details
        WHERE application_details.id = loan_numbers.application_id)
        WHERE customer_id IS NULL""")
    if bind.dialect.name == "mysql":
        op.execute("""CREATE TRIGGER trg_loan_number_customer_immutable BEFORE UPDATE ON loan_numbers
        FOR EACH ROW BEGIN
            IF NOT (NEW.customer_id <=> OLD.customer_id) THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Loan customer identity is immutable';
            END IF;
        END""")
    elif bind.dialect.name == "sqlite":
        op.execute("""CREATE TRIGGER trg_loan_number_customer_immutable BEFORE UPDATE ON loan_numbers
        WHEN NEW.customer_id IS NOT OLD.customer_id
        BEGIN SELECT RAISE(ABORT, 'Loan customer identity is immutable'); END""")


def downgrade():
    # Issued identity is historical evidence; never remove it on downgrade.
    pass
