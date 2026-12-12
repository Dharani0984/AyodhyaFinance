"""Own a policy-engine snapshot and persist immutable decision records.

The legacy LOS catalog remains in place during rollout. Rows are copied into
the product_policy database, counts are verified, and the source stays intact
for compatibility until all catalog writers have migrated.
"""
import os
import sqlalchemy as sa
from alembic import op
from sqlalchemy import MetaData, Table, create_engine, inspect, select

revision = "pp_0001_policy_engine"
down_revision = None
branch_labels = None
depends_on = None


def _create_table_if_missing(name, *columns, **kwargs):
    if not inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, **kwargs)


def _create_index_if_missing(name, table_name, columns):
    indexes = {item["name"] for item in inspect(op.get_bind()).get_indexes(table_name)}
    if name not in indexes:
        op.create_index(name, table_name, columns)

def _copy_table(source, target, source_name, target_name):
    if not inspect(source).has_table(source_name):
        return
    src = Table(source_name, MetaData(), autoload_with=source)
    dst = Table(target_name, MetaData(), autoload_with=target)
    source_rows = source.execute(select(src)).mappings().all()
    columns = set(dst.c.keys())
    primary_key = [column.name for column in dst.primary_key.columns]
    existing_keys = {tuple(row) for row in target.execute(sa.select(*(dst.c[name] for name in primary_key))).all()}
    source_keys = set()
    for row in source_rows:
        data = {key: value for key, value in dict(row).items() if key in columns}
        key = tuple(data[name] for name in primary_key)
        source_keys.add(key)
        if key in existing_keys:
            continue
        target.execute(dst.insert().values(**data))
        existing_keys.add(key)
    target_keys = {tuple(row) for row in target.execute(sa.select(*(dst.c[name] for name in primary_key))).all()}
    missing = source_keys - target_keys
    if missing:
        raise RuntimeError(f"{source_name} copy verification failed: {len(missing)} source rows are missing")

def upgrade():
    _create_table_if_missing("product_policy_products",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("product_code", sa.String(40), nullable=False), sa.Column("sub_product_code", sa.String(40), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("product_name", sa.String(120)),
        sa.Column("category", sa.String(24)), sa.Column("rate_min_pa", sa.Numeric(7,3)), sa.Column("rate_max_pa", sa.Numeric(7,3)),
        sa.Column("interest_min_per_100_month", sa.Numeric(8,4)), sa.Column("interest_max_per_100_month", sa.Numeric(8,4)),
        sa.Column("amount_min", sa.Numeric(18,2)), sa.Column("amount_max", sa.Numeric(18,2)),
        sa.Column("tenure_min", sa.Integer()), sa.Column("tenure_max", sa.Integer()), sa.Column("tenure_unit", sa.String(16)),
        sa.Column("tenure_type", sa.String(32)), sa.Column("repayment_type", sa.String(24)),
        sa.Column("approval_status", sa.String(32), nullable=False), sa.Column("effective_from", sa.Date()), sa.Column("effective_to", sa.Date()),
        sa.Column("is_active", sa.Boolean(), nullable=False), sa.Column("configuration", sa.JSON()),
        sa.UniqueConstraint("product_code", "sub_product_code", "version", name="uq_pp_product_version"))
    _create_index_if_missing("ix_pp_product_active", "product_policy_products", ["product_code", "approval_status", "effective_from"])
    _create_table_if_missing("product_policy_charges",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("charge_code", sa.String(48), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("calc_type", sa.String(24), nullable=False),
        sa.Column("value", sa.Numeric(18,4)), sa.Column("gst_applicable", sa.Boolean(), nullable=False),
        sa.Column("gst_inclusive", sa.Boolean(), nullable=False), sa.Column("payable_stage", sa.String(32), nullable=False),
        sa.Column("refundable", sa.Boolean(), nullable=False), sa.Column("max_cap", sa.Numeric(18,2)),
        sa.Column("rules", sa.JSON()), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False), sa.Column("effective_to", sa.Date()),
        sa.UniqueConstraint("charge_code", "version", name="uq_pp_charge_version"))
    _create_table_if_missing("product_policy_charge_mappings",
        sa.Column("product_version_id", sa.BigInteger(), primary_key=True), sa.Column("charge_version_id", sa.BigInteger(), primary_key=True),
        sa.Column("is_applicable", sa.Boolean(), nullable=False))
    _create_table_if_missing("product_policy_policies",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("product_code", sa.String(40), nullable=False), sa.Column("policy_key", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("policy_value", sa.JSON(), nullable=False),
        sa.Column("description", sa.String(255)), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False), sa.Column("effective_to", sa.Date()),
        sa.Column("created_by", sa.BigInteger()), sa.Column("approved_by", sa.BigInteger()), sa.Column("approved_at", sa.DateTime()),
        sa.UniqueConstraint("product_code", "policy_key", "version", name="uq_pp_policy_version"))
    _create_index_if_missing("ix_pp_policy_lookup", "product_policy_policies", ["product_code", "policy_key", "status", "effective_from"])
    _create_table_if_missing("product_policy_decisions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_id", sa.BigInteger()), sa.Column("decision_type", sa.String(32), nullable=False),
        sa.Column("input_snapshot", sa.JSON(), nullable=False), sa.Column("output", sa.JSON(), nullable=False),
        sa.Column("policy_versions", sa.JSON(), nullable=False), sa.Column("is_draft", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("created_by", sa.BigInteger()))
    _create_index_if_missing("ix_pp_decision_application", "product_policy_decisions", ["application_id", "created_at"])

    # MySQL commits DDL before copying legacy rows. If a prior run stopped in
    # the copy phase, widen the already-created column before resuming it.
    bind = op.get_bind()
    if bind.dialect.name in {"mysql", "mariadb"}:
        charges = sa.Table("product_policy_charges", sa.MetaData(), autoload_with=bind)
        payable_stage = charges.c.payable_stage.type
        if getattr(payable_stage, "length", 0) < 32:
            op.alter_column("product_policy_charges", "payable_stage",
                existing_type=payable_stage, type_=sa.String(32), existing_nullable=False)

    source_url = os.getenv("LOS_DATABASE_URL")
    target = op.get_bind()
    if source_url:
        source_engine = create_engine(source_url, pool_pre_ping=True)
        try:
            with source_engine.connect() as source:
                for old, new in (("product_versions", "product_policy_products"),
                                 ("charge_versions", "product_policy_charges"),
                                 ("product_charge_mappings", "product_policy_charge_mappings"),
                                 ("policy_master", "product_policy_policies")):
                    _copy_table(source, target, old, new)
        finally:
            source_engine.dispose()

def downgrade():
    op.drop_index("ix_pp_decision_application", table_name="product_policy_decisions")
    op.drop_table("product_policy_decisions")
    op.drop_index("ix_pp_policy_lookup", table_name="product_policy_policies")
    op.drop_table("product_policy_policies")
    op.drop_table("product_policy_charge_mappings")
    op.drop_table("product_policy_charges")
    op.drop_index("ix_pp_product_active", table_name="product_policy_products")
    op.drop_table("product_policy_products")
