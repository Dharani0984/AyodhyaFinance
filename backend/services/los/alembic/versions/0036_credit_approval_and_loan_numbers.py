"""Align Credit workflow ownership and add immutable loan number storage."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0036_credit_approval_and_loan_numbers"
down_revision = "0035_verification_checklist_settings"
branch_labels = None
depends_on = None


OLD_TO_NEW = {
    "Credit Appraisal": "CAM (Credit Appraisal Memo)",
    "Deviation Review": "Deviations",
    "Credit Recommendation": "Recommendation",
    "Final Credit Approval": "Credit Approval",
}
NEW_CREDIT_STEPS = [
    ("credit_allocation", "Credit Allocation", 1, "CREDIT"),
    ("cam", "CAM (Credit Appraisal Memo)", 2, "CREDIT"),
    ("deviations", "Deviations", 3, "CREDIT"),
    ("recommendation", "Recommendation", 4, "CREDIT"),
    ("credit_approval", "Credit Approval", 5, "CREDIT"),
]


def _step(code, label, order, owner):
    return {"code": code, "label": label, "sort_order": order, "owner_role": owner,
            "mandatory": True, "parallel": False, "applicable_products": None,
            "tat_policy_key": "tat_credit_hours"}


def _normalize_stages(stages):
    result = [dict(item) for item in stages or []]
    for stage in result:
        code = stage.get("code") or stage.get("label")
        if code == "Credit":
            stage["steps"] = [_step(*row) for row in NEW_CREDIT_STEPS]
            stage["sub_stages"] = [row[1] for row in NEW_CREDIT_STEPS]
            stage["entry_substage"] = "Credit Allocation"
        elif code == "Pre-Sanction":
            step = {"code": "conditions_review", "label": "Conditions Review", "sort_order": 1,
                    "owner_role": "PRESANCTION", "mandatory": True, "parallel": False,
                    "applicable_products": None, "tat_policy_key": "tat_sanction_hours"}
            stage["steps"] = [step]
            stage["sub_stages"] = ["Conditions Review"]
            stage["entry_substage"] = "Conditions Review"
    return result


def _ensure_table(name, *columns, constraints=()):
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, *constraints)


def _migrate_workflow():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("workflow_master"):
        return
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    current = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not current:
        return
    configuration = dict(current["configuration"] or {})
    configuration["stages"] = _normalize_stages(configuration.get("stages"))
    products = dict(configuration.get("products") or {})
    changed = False
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    for code, existing in list(products.items()):
        if not ("PERSONAL" in str(code).upper() or "EMPLOYEE" in str(code).upper()):
            continue
        flow = dict(existing or {})
        flow["stages"] = _normalize_stages(flow.get("stages"))
        credit = dict(flow.get("credit_workspace") or {})
        # This is a workflow availability flag. Rule limits continue to come
        # from approved product policies and are not seeded or bypassed here.
        # The shipped PERSONAL/EMPLOYEE flow has Credit enabled. Keep this
        # migration explicit so an old false value or an omitted flag cannot
        # strand cases on the "workspace is not enabled" guard.
        credit["enabled"] = True
        credit.setdefault("loan_number_format", "AF{YY}{SEQ:05d}")
        flow["credit_workspace"] = credit
        products[code] = flow
        changed = True
    if changed:
        configuration["products"] = products
        revision_num = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or current["revision"]) + 1
        bind.execute(master.update().where(master.c.id == 1).values(
            configuration=configuration, revision=revision_num, updated_at=stamp))
        bind.execute(versions.insert().values(revision=revision_num, configuration=configuration,
            status="APPROVED", maker_id=None, checker_id=None,
            change_reason="Credit approval step and loan number workflow migration",
            created_at=stamp, approved_at=stamp))


def _migrate_case_state():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("los_summary"):
        return
    summary = sa.Table("los_summary", sa.MetaData(), autoload_with=bind)
    state = sa.Table("credit_workflow_state", sa.MetaData(), autoload_with=bind) if sa.inspect(bind).has_table("credit_workflow_state") else None
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    for old, new in OLD_TO_NEW.items():
        bind.execute(summary.update().where(summary.c.stage == "Credit", summary.c.sub_stage == old)
                     .values(sub_stage=new, stage_entered_at=stamp))
    # Approval used to be the second Pre-Sanction step. Keep active cases at
    # their pending approval action, now owned by Credit.
    bind.execute(summary.update().where(summary.c.stage == "Pre-Sanction",
        summary.c.sub_stage == "Final Credit Approval").values(
            stage="Credit", sub_stage="Credit Approval", status="Awaiting Credit Approval",
            stage_entered_at=stamp))
    if state is None:
        return
    rows = bind.execute(sa.select(state.c.application_id, state.c.step_state).join(
        summary, summary.c.application_id == state.c.application_id).where(summary.c.stage == "Credit")).mappings().all()
    for row in rows:
        step = bind.execute(sa.select(summary.c.sub_stage).where(summary.c.application_id == row["application_id"])).scalar_one()
        order = [item[1] for item in NEW_CREDIT_STEPS]
        current_index = order.index(step) if step in order else 0
        normalized = {label: ("Completed" if index < current_index else "In Progress" if index == current_index else "Pending")
                      for index, label in enumerate(order)}
        bind.execute(state.update().where(state.c.application_id == row["application_id"])
                     .values(step_state=normalized, updated_at=stamp))


def upgrade():
    _ensure_table("loan_number_counters",
        sa.Column("series_key", sa.String(80), primary_key=True),
        sa.Column("year_2", sa.String(2), nullable=False),
        sa.Column("next_sequence", sa.BigInteger(), nullable=False))
    _ensure_table("loan_numbers",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("loan_number", sa.String(32), nullable=False, unique=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False, unique=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("product_code", sa.String(40), nullable=False),
        sa.Column("year_2", sa.String(2), nullable=False),
        sa.Column("sequence_no", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="ACTIVE"),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("approved_by", sa.BigInteger(), nullable=False),
        sa.Column("voided_at", sa.DateTime()),
        sa.Column("void_reason", sa.String(500)),
        sa.UniqueConstraint("branch_id", "product_code", "year_2", "sequence_no", name="uq_loan_number_series_sequence"))
    counters = sa.Table("loan_number_counters", sa.MetaData(), autoload_with=op.get_bind())
    if op.get_bind().scalar(sa.select(counters.c.series_key).where(counters.c.series_key == "GLOBAL")) is None:
        op.get_bind().execute(counters.insert().values(
            series_key="GLOBAL", year_2=datetime.now(timezone.utc).strftime("%y"), next_sequence=1))
    _migrate_workflow()
    _migrate_case_state()


def downgrade():
    # Loan numbers are immutable business records; retain them on rollback.
    pass
