"""Mark the configured salary account flag as a required true value."""

import sqlalchemy as sa
from alembic import op

revision = "0023_salary_account_flag_requirement"
down_revision = "0022_application_preops_tat"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    for row in bind.execute(sa.select(products)).mappings().all():
        configuration = dict(row["configuration"] or {})
        application = dict(configuration.get("application_stage") or {})
        if not application:
            continue
        sections = dict(application.get("sections") or {})
        income = dict(sections.get("employment_income") or {})
        income["must_be_true_fields"] = ["salary_account"]
        sections["employment_income"] = income
        application["sections"] = sections
        configuration["application_stage"] = application
        bind.execute(products.update().where(products.c.id == row["id"]).values(
            configuration=configuration
        ))


def downgrade():
    # Retain the stronger completeness rule for saved borrower applications.
    pass
