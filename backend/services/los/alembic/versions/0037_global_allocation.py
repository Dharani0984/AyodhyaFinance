"""Persist stage entry allocation and migration-safe ownership history."""
import sqlalchemy as sa
from alembic import op
import json

revision = "0040_global_allocation"
down_revision = "0039_event_driven_loan_numbers"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "allocation_assignments",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("stage_code", sa.String(40), nullable=False),
        sa.Column("team_id", sa.BigInteger(), nullable=False),
        sa.Column("assigned_user_id", sa.BigInteger()),
        sa.Column("assigned_at", sa.DateTime(), nullable=False),
        sa.Column("released_at", sa.DateTime()),
        sa.Column("status", sa.String(16), nullable=False, server_default="OPEN"),
        sa.Column("assignment_kind", sa.String(24), nullable=False, server_default="AUTO"),
        sa.Column("previous_owner_id", sa.BigInteger()),
        sa.Column("source_event_id", sa.BigInteger()),
        sa.Column("remarks", sa.String(500)),
    )
    op.create_index("ix_allocation_assignments_workload", "allocation_assignments", ["assigned_user_id", "status", "stage_code"])
    op.create_index("ix_allocation_assignments_case_stage", "allocation_assignments", ["application_id", "stage_code", "id"])
    op.create_table(
        "allocation_stage_events",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("event_key", sa.String(160), nullable=False, unique=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("stage_code", sa.String(40), nullable=False),
        sa.Column("source_stage", sa.String(40)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime()),
        sa.Column("result", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("details", sa.JSON(), nullable=False),
    )
    op.create_index("ix_allocation_stage_events_pending", "allocation_stage_events", ["result", "created_at"])
    op.create_table(
        "allocation_alerts",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("stage_code", sa.String(40), nullable=False),
        sa.Column("team_id", sa.BigInteger(), nullable=False),
        sa.Column("recipient_user_id", sa.BigInteger()),
        sa.Column("alert_type", sa.String(32), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime()),
    )
    op.create_index("ix_allocation_alerts_open", "allocation_alerts", ["stage_code", "resolved_at", "created_at"])
    # Existing Credit Allocation is an assignment task, not a separate workflow step.
    # Keep each case at its current stage and start CAM for already assigned cases.
    if sa.inspect(op.get_bind()).has_table("workflow_master"):
        master = sa.Table("workflow_master", sa.MetaData(), autoload_with=op.get_bind())
        current = op.get_bind().execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
        if current:
            raw = current["configuration"] or {}
            config = dict(json.loads(raw) if isinstance(raw, str) else raw)
            stages = config.get("stages") or []
            for stage in stages:
                if stage.get("code") == "Credit" or stage.get("label") == "Credit":
                    steps = [step for step in stage.get("steps", []) if step.get("label") != "Credit Allocation"]
                    for index, step in enumerate(steps, start=1):
                        step["sort_order"] = index
                    stage["steps"] = steps
                    stage["sub_stages"] = [step["label"] for step in steps]
                    stage["entry_substage"] = "CAM (Credit Appraisal Memo)"
            products = config.get("products") or {}
            for flow in products.values():
                for stage in flow.get("stages", []):
                    if stage.get("code") == "Credit" or stage.get("label") == "Credit":
                        steps = [step for step in stage.get("steps", []) if step.get("label") != "Credit Allocation"]
                        for index, step in enumerate(steps, start=1):
                            step["sort_order"] = index
                        stage["steps"] = steps
                        stage["sub_stages"] = [step["label"] for step in steps]
                        stage["entry_substage"] = "CAM (Credit Appraisal Memo)"
            op.get_bind().execute(master.update().where(master.c.id == 1).values(configuration=config))
            if sa.inspect(op.get_bind()).has_table("workflow_master_versions"):
                versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=op.get_bind())
                for version in op.get_bind().execute(sa.select(versions)).mappings():
                    raw_version = version["configuration"] or {}
                    value = dict(json.loads(raw_version) if isinstance(raw_version, str) else raw_version)
                    for stage in value.get("stages", []) or []:
                        if stage.get("code") == "Credit" or stage.get("label") == "Credit":
                            steps = [step for step in stage.get("steps", []) if step.get("label") != "Credit Allocation"]
                            for index, step in enumerate(steps, start=1):
                                step["sort_order"] = index
                            stage["steps"] = steps
                            stage["sub_stages"] = [step["label"] for step in steps]
                            stage["entry_substage"] = "CAM (Credit Appraisal Memo)"
                    for flow in (value.get("products") or {}).values():
                        for stage in flow.get("stages", []) or []:
                            if stage.get("code") == "Credit" or stage.get("label") == "Credit":
                                steps = [step for step in stage.get("steps", []) if step.get("label") != "Credit Allocation"]
                                for index, step in enumerate(steps, start=1):
                                    step["sort_order"] = index
                                stage["steps"] = steps
                                stage["sub_stages"] = [step["label"] for step in steps]
                                stage["entry_substage"] = "CAM (Credit Appraisal Memo)"
                    op.get_bind().execute(versions.update().where(versions.c.revision == version["revision"])
                        .values(configuration=value))
    if sa.inspect(op.get_bind()).has_table("los_summary"):
        summary = sa.Table("los_summary", sa.MetaData(), autoload_with=op.get_bind())
        op.get_bind().execute(summary.update().where(summary.c.stage == "Credit",
            summary.c.sub_stage == "Credit Allocation").values(sub_stage="CAM (Credit Appraisal Memo)"))
    if sa.inspect(op.get_bind()).has_table("credit_workflow_state"):
        state = sa.Table("credit_workflow_state", sa.MetaData(), autoload_with=op.get_bind())
        for row in op.get_bind().execute(sa.select(state.c.application_id, state.c.step_state)).mappings():
            raw_state = row["step_state"] or {}
            values = dict(json.loads(raw_state) if isinstance(raw_state, str) else raw_state)
            was_allocated = values.pop("Credit Allocation", None) == "Completed"
            if "CAM (Credit Appraisal Memo)" in values and was_allocated:
                values["CAM (Credit Appraisal Memo)"] = values.get("CAM (Credit Appraisal Memo)") or "In Progress"
            op.get_bind().execute(state.update().where(state.c.application_id == row["application_id"])
                .values(step_state=values))


def downgrade():
    # Preserve assignments and allocation events for audit; the retired step is
    # intentionally not restored because that would reintroduce duplicate ownership.
    # Assignment history and the removed Credit Allocation step are retained.
    # Downgrading this feature would lose ownership and queue history.
    pass
