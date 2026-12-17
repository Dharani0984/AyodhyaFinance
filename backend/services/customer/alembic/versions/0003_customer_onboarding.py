"""Store the submitted customer profile and unique onboarding identity."""
import sqlalchemy as sa
from alembic import op

revision = "0003_customer_onboarding"
down_revision = "0002_customer_contact"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("customers", sa.Column("onboarding_profile", sa.JSON(), nullable=True))
    op.add_column("customers", sa.Column("onboarding_lead_number", sa.String(100), nullable=True))
    op.add_column("customers", sa.Column("onboarding_pan", sa.String(10), nullable=True))
    op.create_unique_constraint("uq_customers_onboarding_lead", "customers", ["onboarding_lead_number"])
    op.create_unique_constraint("uq_customers_onboarding_pan", "customers", ["onboarding_pan"])


def downgrade():
    op.drop_constraint("uq_customers_onboarding_pan", "customers", type_="unique")
    op.drop_constraint("uq_customers_onboarding_lead", "customers", type_="unique")
    op.drop_column("customers", "onboarding_pan")
    op.drop_column("customers", "onboarding_lead_number")
    op.drop_column("customers", "onboarding_profile")
