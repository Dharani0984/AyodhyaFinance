"""Independent maker-checker document mapping revisions per product variant."""
import sqlalchemy as sa
from alembic import op

revision = "0047_document_mapping_revisions"
down_revision = "0046_application_nominee_preferences"
branch_labels = None
depends_on = None


TABLE = "product_document_mapping_revisions"
STATUS_INDEX = "ix_product_document_mapping_status"
STATUS_COLUMNS = ["product_code", "sub_product_code", "status"]
REVISION_COLUMNS = ["product_code", "sub_product_code", "revision"]


def _columns():
    return (
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("product_code", sa.String(40), nullable=False),
        sa.Column("sub_product_code", sa.String(40), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("source_product_version_id", sa.BigInteger(), sa.ForeignKey("product_versions.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("previous_items", sa.JSON(), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False),
        sa.Column("checker_id", sa.BigInteger()),
        sa.Column("change_reason", sa.String(500), nullable=False),
        sa.Column("decision_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("effective_from", sa.Date()),
    )


def _create_table():
    op.create_table(
        TABLE, *_columns(),
        sa.UniqueConstraint(*REVISION_COLUMNS, name="uq_product_document_mapping_revision"),
    )


def _validate_existing_table(inspector, dialect):
    """Only resume a completed CREATE TABLE; never silently adopt a drifted schema."""
    actual = {column["name"]: column for column in inspector.get_columns(TABLE)}
    problems = []
    for expected in _columns():
        column = actual.get(expected.name)
        if column is None:
            problems.append(f"missing column {expected.name}")
            continue
        expected_type = expected.type.dialect_impl(dialect).as_generic()
        actual_type = column["type"].as_generic()
        # MySQL integer display widths do not affect storage. Generic types
        # retain integer size, varchar length, JSON and date/time semantics.
        if (type(actual_type) is not type(expected_type)
                or getattr(actual_type, "length", None) != getattr(expected_type, "length", None)
                or getattr(column["type"], "unsigned", False)):
            problems.append(f"incompatible type for {expected.name}: {column['type']}")
        if column["nullable"] != expected.nullable:
            problems.append(f"incompatible nullability for {expected.name}")
    if inspector.get_pk_constraint(TABLE).get("constrained_columns") != ["id"]:
        problems.append("expected primary key (id)")
    if dialect.name in {"mysql", "mariadb"} and not actual.get("id", {}).get("autoincrement"):
        problems.append("expected AUTO_INCREMENT on id")
    foreign_keys = inspector.get_foreign_keys(TABLE)
    if not any(fk["constrained_columns"] == ["source_product_version_id"]
               and fk["referred_table"] == "product_versions"
               and fk["referred_columns"] == ["id"]
               and fk.get("referred_schema") in (None, inspector.default_schema_name)
               for fk in foreign_keys):
        problems.append("missing foreign key source_product_version_id -> product_versions.id")
    indexes = inspector.get_indexes(TABLE)
    unique_keys = inspector.get_unique_constraints(TABLE) + [
        index for index in indexes if index.get("unique")
    ]
    if not any(key.get("column_names") == REVISION_COLUMNS
               and not (key.get("dialect_options") or {}).get("mysql_length")
               for key in unique_keys):
        problems.append("missing unique product/sub-product/revision constraint")
    status_index = next((index for index in indexes if index["name"] == STATUS_INDEX), None)
    if status_index and (status_index["column_names"] != STATUS_COLUMNS
                         or status_index.get("unique")
                         or (status_index.get("dialect_options") or {}).get("mysql_length")):
        problems.append(f"incompatible index {STATUS_INDEX}")
    if problems:
        raise RuntimeError(f"Migration {revision}: existing {TABLE} has incompatible schema: "
                           + "; ".join(problems)
                           + ". No table or data was changed; reconcile the schema before retrying.")
    return status_index is not None


def upgrade():
    if op.get_context().as_sql:
        _create_table()
        op.create_index(STATUS_INDEX, TABLE, STATUS_COLUMNS)
        return
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(TABLE):
        _create_table()
        op.create_index(STATUS_INDEX, TABLE, STATUS_COLUMNS)
        return

    # MySQL DDL may commit CREATE TABLE before Alembic records the revision.
    # Reuse the table only after checking its complete required schema; the
    # separate CREATE INDEX may still be pending after an interrupted upgrade.
    if not _validate_existing_table(inspector, bind.dialect):
        op.create_index(STATUS_INDEX, TABLE, STATUS_COLUMNS)


def downgrade():
    op.drop_table("product_document_mapping_revisions")
