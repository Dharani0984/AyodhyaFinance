Warning: truncated output (original token count: 38305)
Total output lines: 2169

"""Credit and Pre-Sanction workspace endpoints for configured LOS products."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import hashlib
import logging
import os
import textwrap
import uuid
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select

from app.modules.audit.public import make_event, publish_event
from app.modules.identity_org.public import (
    branch_access, branch_employees_by_roles, credit_allocation_candidates, employee_brief, role_codes,
)
from app.modules.integration_adapter.public import analyze_bank_statement, analyze_bureau
from app.modules.masters.public import (
    add_working_hours, get_reason_code, list_reason_codes, list_workflow_templates,
)
from app.modules.product_policy.public import (
    calculate_fee_breakup, calculate_schedule, check_eligibility, get_application_product,
)
from app.shared.db import database, table

logger = logging.getLogger("ayodhya.credit")
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    CREDIT_APPROVED, CREDIT_APPROVED_VERSION, CreditApprovedV1,
    NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1,
)
from app.modules.los.services.credit_rules import (
    authority_for_amount, calculate_foir, can_access_assigned_credit_case, can_access_credit_queue, choose_analyst,
    approval_action_result, credit_approval_chain, credit_approver_is_independent,
    credit_case_deviation_data, credit_queue_state_query, credit_delegation_is_active,
    credit_analyst_role_codes,
    deviation_authority, elapsed_tat_hours,
    maximum_eligible_amount, resolve_pricing_band, workflow_credit_settings,
    evaluate_cam_readiness, validate_cam_tab, credit_approval_inbox_query,
    cam_decimal, cam_draft_version, CamValidationError, super_admin_decision_denied,
)


class TermsPreviewInput(BaseModel):
    amount: Decimal = Field(gt=0)
    tenure_months: int = Field(gt=0)
    annual_rate_pct: Decimal = Field(gt=0)

    @field_validator("amount", mode="before")
    @classmethod
    def require_amount(cls, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError("Amount is required")
        return value


def create_credit_workflow_router(actor_dependency):
    router = APIRouter(prefix="/api/los/credit", tags=["Credit and Pre-Sanction"])
    applications = table("los", "application_details")
    requirements = table("los", "loan_requirement")
    summary = table("los", "los_summary")
    products = table("los", "product_versions")
    sections = table("los", "application_sections")
    assignments = table("los", "credit_assignments")
    state = table("los", "credit_workflow_state")
    appraisals = table("los", "credit_appraisals")
    deviations = table("los", "credit_deviations")
    conditions = table("los", "credit_conditions")
    decisions = table("los", "credit_decisions")
    loan_numbers = table("los", "loan_numbers")
    loan_number_counters = table("los", "loan_number_counters")
    approval_chain = table("los", "credit_approval_chain")
    approval_delegations = table("los", "credit_approval_delegations")
    appraisal_draft_heads = table("los", "credit_appraisal_draft_heads")
    appraisal_tab_drafts = table("los", "credit_appraisal_tab_drafts")
    legacy_appraisal_drafts = table("los", "credit_appraisal_drafts")
    history = table("los", "stage_history")
    queries = table("los", "application_queries")

    def now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def roles_for(user_id, branch_id):
        return role_codes(user_id, branch_id) | role_codes(user_id)

    def authorize(user_id, branch_id, allowed=None, write=False):
        roles = roles_for(user_id, branch_id)
        if roles.intersection({"SUPER_ADMIN", "ADMIN"}):
            # Super Admin retains global visibility but does not gain Credit decision
            # authority from the administrative role. A separate matching role is required.
            if write and allowed and super_admin_decision_denied(roles, allowed):
                raise HTTPException(403, "You can view this case. Credit decisions require the matching authority role")
            return roles
        if allowed and not roles.intersection(allowed):
            raise HTTPException(403, "Only configured Credit roles may act on this stage")
        try:
            branch_access(user_id, branch_id, allowed if write else None)
        except HTTPException:
            raise
        return roles

    def case_record(application_id, user_id, action_roles=None, write=False):
        stmt = select(applications, requirements, summary,
                      products.c.product_code, products.c.sub_product_code,
                      products.c.product_name).select_from(
            applications.join(requirements, requirements.c.application_id == applications.c.id)
            .join(summary, summary.c.application_id == applications.c.id)
            .join(products, products.c.id == requirements.c.product_version_id)
        ).where(applications.c.id == application_id)
        with database("los").connect() as connection:
            row = connection.execute(stmt).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "Application not found")
        record = dict(row)
        roles = authorize(user_id, record["branch_id"], action_roles, write)
        record["roles"] = roles
        try:
            record["product"] = get_application_product(record["product_code"], record["sub_product_code"] or "STANDARD")
        except LookupError as exc:
            raise HTTPException(409, "An approved product version is required for Credit review") from exc
        return record

    def ensure_routed_case_access(user_id, record):
        roles = record["roles"]
        if roles.intersection({"ADMIN", "SUPER_ADMIN", "CREDIT", "CREDIT_MANAGER", "PRESANCTION"}):
            return
        if "CREDIT_ANALYST" in roles:
            with database("los").connect() as connection:
                assigned_analyst_id = connection.scalar(select(state.c.assigned_analyst_id).where(
                    state.c.application_id == record["id"]))
            if can_access_assigned_credit_case(roles, user_id, assigned_analyst_id):
                return
            raise HTTPException(403, "This Credit case is assigned to another analyst")
        routed_roles = roles.intersection({"REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"})
        if not routed_roles:
            raise HTTPException(403, "Credit case access denied")
        with database("los").connect() as connection:
            if record["stage"] == "Credit" and record["sub_stage"] == "Credit Approval":
                chain_row = connection.execute(select(approval_chain).where(
                    approval_chain.c.application_id == record["id"],
                    approval_chain.c.status == "PENDING").order_by(
                    approval_chain.c.chain_version.desc(), approval_chain.c.level_order).limit(1)).mappings().one_or_none()
                if chain_row and (chain_row["role_code"] in routed_roles or chain_row["assigned_to"] == user_id):
                    return
            routed = connection.scalar(select(deviations.c.id).where(
                deviations.c.application_id == record["id"],
                deviations.c.approver_role.in_(routed_roles), deviations.c.status == "PENDING").limit(1))
            if not routed and record["stage"] == "Credit" and record["sub_stage"] == "Credit Approval":
                recommendation = connection.execute(select(decisions.c.id).where(
                    decisions.c.application_id == record["id"],
                    decisions.c.decision_type == "RECOMMENDATION",
                    decisions.c.decision == "APPROVE", decisions.c.status == "APPROVED")
                    .order_by(decisions.c.version.desc()).limit(1)).first()
                matrix = policy_value(record, "credit_approval_authority_matrix")
                matrix = matrix.get("value", matrix) if isinstance(matrix, dict) else matrix
                latest = latest_appraisal(connection, record["id"])
                recommended_amount = ((latest or {}).get("recommendation") or {}).get(
                    "amount", record.get("requested_amount"))
                current_authority = authority_for_amount(matrix, recommended_amount) if matrix else None
                routed = recommendation and current_authority and current_authority.get("role") in routed_roles
        if not routed:
            raise HTTPException(404, "No Credit case is routed to this approver")

    def credit_config(record):
        # Credit enablement is owned by the maker-checker controlled workflow
        # master. Product policy snapshots own credit limits and rule values;
        # they do not own workflow availability.
        master = table("los", "workflow_master")
        with database("los").connect() as connection:
            configuration = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none() or {}
        settings = workflow_credit_settings(configuration, record["product_code"])
        if settings.get("enabled") is not True:
            raise HTTPException(409, "Credit workspace is not enabled for this approved product")
        return settings

    def cam_step_names(record):
        names = {"CAM", "Credit Appraisal", "Credit Appraisal Memo", "CAM (Credit Appraisal Memo)"}
        with database("los").connect() as connection:
            master = table("los", "workflow_master")
            configuration = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none() or {}
        products_config = configuration.get("products") or {}
        flow = next((value for code, value in products_config.items()
                     if str(code).upper() == str(record["product_code"]).upper()), {})
        stages = flow.get("stages") or configuration.get("stages") or []
        for stage_item in stages:
            if str(stage_item.get("code") or stage_item.get("label", "")).lower() != "credit":
                continue
            for step_item in stage_item.get("steps") or []:
                code = str(step_item.get("code", "")).lower()
                label = str(step_item.get("label", ""))
                if code in {"cam", "credit_appraisal", "credit_appraisal_memo"} or label in names:
                    return label or "CAM (Credit Appraisal Memo)"
        return "CAM (Credit Appraisal Memo)"

    def require_assigned_appraiser(record, user_id):
        stage_guard(record, "Credit")
        if record["sub_stage"] not in {"CAM", "Credit Appraisal", "Credit Appraisal Memo", "CAM (Credit Appraisal Memo)"}:
            raise HTTPException(409, "Credit Appraisal is not the current step. Open the active Credit step first.")
        with database("los").connect() as connection:
            state_info = connection.execute(select(state).where(
                state.c.application_id == record["id"])).mappings().one_or_none()
        if not state_info or (state_info["assigned_analyst_id"] != user_id and
                              "CREDIT_MANAGER" not in record["roles"]):
            raise HTTPException(403, "Only the assigned Credit Analyst or Credit Manager can edit this appraisal")
        return state_info

    def policy_value(record, key, required=False):
        value = (record["product"].get("policies") or {}).get(key)
        if isinstance(value, dict) and "value" in value:
            value = value["value"]
        if value is None and required:
            raise HTTPException(409, f"Approved policy '{key}' is required")
        return value

    def approved_approval_matrix(record):
        config = credit_config(record)
        key = config.get("authority_matrix_policy_key", "credit_approval_authority_matrix")
        matrix = policy_value(record, key)
        if matrix:
            return matrix.get("value", matrix) if isinstance(matrix, dict) else matrix
        policies = table("los", "policy_master")
        with database("los").connect() as connection:
            row = connection.execute(select(policies.c.policy_value).where(
                policies.c.product_code == record["product_code"], policies.c.policy_key == key,
                policies.c.status == "APPROVED", policies.c.effective_from <= now().date(),
                or_(policies.c.effective_to.is_(None), policies.c.effective_to >= now().date())
            ).order_by(policies.c.version.desc()).limit(1)).scalar_one_or_none()
        if row is None:
            raise HTTPException(409, "Credit Approval matrix is awaiting maker-checker approval in Masters > Policies")
        return row

    def required_approval(record, connection, amount):
        matrix = approved_approval_matrix(record)
        rows = connection.execute(select(deviations.c.approver_role).where(
            deviations.c.application_id == record["id"]).distinct()).scalars().all()
        result = credit_approval_chain(matrix, amount, rows)
        if result["error"]:
            raise HTTPException(409, result["error"])
        return matrix, result

    def active_delegation(connection, record, role_code, user_id, stamp):
        row = connection.execute(select(approval_delegations).where(
            approval_delegations.c.branch_id == record["branch_id"],
            approval_delegations.c.product_code == record["product_code"],
            approval_delegations.c.role_code == role_code,
            approval_delegations.c.delegate_id == user_id,
            approval_delegations.c.effective_from <= stamp,
            approval_delegations.c.effective_to >= stamp,
            approval_delegations.c.revoked_at.is_(None)
        ).order_by(approval_delegations.c.id.desc()).limit(1)).mappings().one_or_none()
        return dict(row) if credit_delegation_is_active(row, user_id, role_code, stamp) else None

    def seed_approval_chain(connection, record, amount, stamp, version=None):
        _, plan = required_approval(record, connection, amount)
        chain_version = version or ((connection.scalar(select(func.max(approval_chain.c.chain_version)).where(
            approval_chain.c.application_id == record["id"])) or 0) + 1)
        if not plan["roles"]:
            raise HTTPException(409, "No approval levels are configured for this case")
        for index, role_code in enumerate(plan["roles"]):
            connection.execute(approval_chain.insert().values(
                application_id=record["id"], chain_version=chain_version, level_order=index + 1,
                role_code=role_code, status="PENDING" if index == 0 else "SKIPPED",
                assigned_to=None, started_at=stamp if index == 0 else stamp,
                decided_by=None, decided_at=None, decision=None, remarks=None,
                details={"required_role": plan["required_role"], "amount_role": plan["amount_role"]}))
        return chain_version, plan

    def stage_guard(record, stage, step=None):
        if record["stage"] != stage:
            raise HTTPException(409, f"Application must be at {stage}")
        if step and record["sub_stage"] != step:
            raise HTTPException(409, f"Application must be at {step}")
        if record["status"] in {"Rejected", "Cancelled", "Completed", "Declined"}:
            raise HTTPException(409, "This application is no longer actionable")

    def audit(user_id, record, action, old_value=None, new_value=None, reason=None, request=None):
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user_id,
            actor_name=f"Employee {user_id}", actor_role=",".join(sorted(record["roles"])),
            branch_id=record["branch_id"], occurred_at=now().isoformat(), module="los",
            entity="credit_case", entity_id=str(record["id"]), action=action,
            old_value=old_value, new_value=new_value, reason=reason,
            ip_address=request.client.host if request and request.client else None,
            request_id=request.headers.get("X-Request-ID") if request else None))

    def history_row(connection, user_id, record, action, to_stage=None, to_step=None,
                    status=None, remarks=None, details=None):
        stamp = now()
        old_stage, old_step, old_status = record["stage"], record["sub_stage"], record["status"]
        elapsed = max(0, int((stamp - record["stage_entered_at"]).total_seconds())) if record.get("stage_entered_at") else 0
        values = {"application_id": record["id"], "actor_id": user_id,
            "from_stage": old_stage, "to_stage": to_stage or old_stage,
            "remarks": remarks or action.replace("_", " ").title(),
            "elapsed_seconds": elapsed, "created_at": stamp}
        if "from_sub_stage" in history.c: values["from_sub_stage"] = old_step
        if "to_sub_stage" in history.c: values["to_sub_stage"] = to_step or old_step
        if "from_status" in history.c: values["from_status"] = old_status
        if "to_status" in history.c: values["to_status"] = status or old_status
        connection.execute(history.insert().values(**values))
        connection.execute(summary.update().where(summary.c.application_id == record["id"]).values(
            stage=to_stage or old_stage, sub_stage=to_step or old_step, status=status or old_status,
            stage_entered_at=stamp if to_stage and to_stage != old_stage else record["stage_entered_at"]))
        return stamp

    def read_sections(application_id):
        with database("los").connect() as connection:
            rows = connection.execute(select(sections).where(sections.c.application_id == application_id)).mappings().all()
        return {row["section_code"]: dict(row.get("payload") or {}) for row in rows}

    def notify(user_id, event_name, language="English", variables=None):
        for selected_language in (language, "Telugu") if language == "English" else (language,):
            event_bus.publish(NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION,
                NotificationRequestedV1(event_id=str(uuid.uuid4()), event_name=event_name,
                    channel="IN_APP", language=selected_language, recipient=str(user_id),
                    variables={key: str(value) for key, value in (variables or {}).items()}))

    def state_row(connection, application_id):
        current = connection.execute(select(state).where(state.c.application_id == application_id).with_for_update()).mappings().one_or_none()
        if current:
            return dict(current)
        values = {"application_id": application_id, "priority": "NORMAL", "step_state": {}, "updated_at": now()}
        connection.execute(state.insert().values(**values))
        return values

    def latest_appraisal(connection, application_id):
        row = connection.execute(select(appraisals).where(appraisals.c.application_id == application_id)
            .order_by(appraisals.c.version.desc()).limit(1)).mappings().one_or_none()
        return dict(row) if row else None

    def draft_token(payload, completed, updated_at, cam_version):
        return f"{cam_version}:{cam_draft_version(payload, completed, updated_at)}"

    def current_cam_draft(connection, application_id, *, for_update=False):
        head_query = select(appraisal_draft_heads).where(
            appraisal_draft_heads.c.application_id == application_id)
        if for_update:
            head_query = head_query.with_for_update()
        head_row = connection.execute(head_query).mappings().one_or_none()
        if not head_row:
            # The migration backfills this path. The fallback keeps older test and
            # partially upgraded databases readable without mutating them on GET.
            legacy = connection.execute(select(legacy_appraisal_drafts).where(
                legacy_appraisal_drafts.c.application_id == application_id)).mappings().one_or_none()
            if not legacy:
                return None
            payload = dict(legacy["payload"] or {})
            completed = list(legacy["completed_tabs"] or [])
            updated_at = legacy["updated_at"]
            return {"payload": payload, "completed_tabs": completed,
                "updated_at": updated_at, "updated_by": legacy["updated_by"],
                "cam_version": 1, "status": "DRAFT", "reopen_reason": None}
        cam_version = int(head_row["current_version"])
        tab_rows = connection.execute(select(appraisal_tab_drafts).where(
            appraisal_tab_drafts.c.application_id == application_id,
            appraisal_tab_drafts.c.cam_version == cam_version).order_by(
                appraisal_tab_drafts.c.tab_code)).mappings().all()
        payload = {row["tab_code"]: dict(row["payload"] or {}) for row in tab_rows}
        completed = [row["tab_code"] for row in tab_rows if row["is_complete"]]
        updated_at = max((row["updated_at"] for row in tab_rows), default=head_row["updated_at"])
        if head_row["reopen_reason"]:
            payload["_reopen_reason"] = head_row["reopen_reason"]
        return {"payload": payload, "completed_tabs": completed,
            "updated_at": updated_at, "updated_by": head_row["updated_by"],
            "cam_version": cam_version, "status": head_row["status"],
            "reopen_reason": head_row["reopen_reason"]}

    def ensure_cam_draft_head(connection, application_id, user_id):
        # Lock the application row to serialize first writes even when no draft
        # head exists yet. This also protects the per-case active version.
        connection.execute(select(applications.c.id).where(
            applications.c.id == application_id).with_for_update()).first()
        head = connection.execute(select(appraisal_draft_heads).where(
            appraisal_draft_heads.c.application_id == application_id).with_for_update()).mappings().one_or_none()
        if head:
            return dict(head)
        last = connection.scalar(select(func.max(appraisals.c.version)).where(
            appraisals.c.application_id == application_id)) or 0
        stamp = now()
        values = {"application_id": application_id, "current_version": int(last) + 1,
            "status": "DRAFT", "updated_at": stamp, "updated_by": user_id,
            "reopen_reason": None}
        connection.execute(appraisal_draft_heads.insert().values(**values))
        legacy = connection.execute(select(legacy_appraisal_drafts).where(
            legacy_appraisal_drafts.c.application_id == application_id)).mappings().one_or_none()
        if legacy:
            legacy_payload = dict(legacy["payload"] or {})
            legacy_completed = set(legacy["completed_tabs"] or [])
            values["updated_at"] = legacy["updated_at"]
            values["updated_by"] = legacy["updated_by"]
            connection.execute(appraisal_draft_heads.update().where(
                appraisal_draft_heads.c.application_id == application_id).values(
                    updated_at=legacy["updated_at"], updated_by=legacy["updated_by"]))
            for legacy_tab, legacy_values in legacy_payload.items():
                if legacy_tab.startswith("_"):
                    continue
                connection.execute(appraisal_tab_drafts.insert().values(
                    application_id=application_id, cam_version=values["current_version"],
                    tab_code=legacy_tab, payload=legacy_values or {},
                    is_complete=legacy_tab in legacy_completed,
                    updated_by=legacy["updated_by"], updated_at=legacy["updated_at"]))
            values["reopen_reason"] = legacy_payload.get("_reopen_reason")
        return values

    def write_cam_tab(connection, application_id, user_id, tab_code, values, *, complete,
                      expe…26305 tokens truncated…()
            if locked_state and locked_state["decision_locked_at"]:
                raise HTTPException(409, "Credit decision is already locked")
            live_chain = connection.execute(select(approval_chain).where(
                approval_chain.c.application_id == application_id,
                approval_chain.c.chain_version == current["chain_version"]).order_by(
                approval_chain.c.level_order).with_for_update()).mappings().all()
            live_current = next((row for row in live_chain if row["status"] == "PENDING"), None)
            if not live_current or live_current["id"] != current["id"]:
                raise HTTPException(409, "Another approver has already updated this case. Refresh the page.")
            step_state = dict((locked_state or {}).get("step_state") or {})
            if data.decision == "REJECT":
                connection.execute(approval_chain.update().where(approval_chain.c.id == current["id"]).values(
                    status="REJECTED", decided_by=user, decided_at=stamp, decision="REJECT", remarks=data.comment))
                for row in live_chain:
                    if row["status"] == "SKIPPED":
                        connection.execute(approval_chain.update().where(approval_chain.c.id == row["id"]).values(status="SKIPPED"))
                step_state["Credit Approval"] = "Rejected"
                connection.execute(state.update().where(state.c.application_id == application_id).values(
                    step_state=step_state, updated_at=stamp))
                summary_update = summary.update().where(summary.c.application_id == application_id).values(status="Rejected", stage_entered_at=stamp)
                connection.execute(summary_update)
                history_row(connection, user, record, "CREDIT_APPROVAL_REJECTED", status="Rejected",
                    remarks=data.comment, details={"reason_code": data.reason_code, "level": current["role_code"]})
                result = {"status": "REJECTED", "stage": "Credit", "loan_number": None}
            elif data.decision == "SEND_BACK":
                connection.execute(approval_chain.update().where(approval_chain.c.id == current["id"]).values(
                    status="SENT_BACK", decided_by=user, decided_at=stamp, decision="SEND_BACK", remarks=data.comment))
                if data.target == "PREVIOUS":
                    previous = next((row for row in reversed(live_chain) if row["level_order"] < current["level_order"] and row["status"] == "APPROVED"), None)
                    if not previous:
                        raise HTTPException(409, "There is no previous approver. Send the case back to the analyst.")
                    connection.execute(approval_chain.update().where(approval_chain.c.id == current["id"]).values(status="SKIPPED"))
                    connection.execute(approval_chain.update().where(approval_chain.c.id == previous["id"]).values(
                        status="PENDING", started_at=stamp, decided_by=None, decided_at=None, decision=None, remarks=None))
                    target_step = "Credit Approval"
                else:
                    step_state["Credit Approval"] = "Sent Back"
                    step_state["CAM (Credit Appraisal Memo)"] = "In Progress"
                    connection.execute(summary.update().where(summary.c.application_id == application_id).values(
                        stage="Credit", sub_stage="CAM (Credit Appraisal Memo)", status="Assigned", stage_entered_at=stamp))
                    target_step = "CAM (Credit Appraisal Memo)"
                connection.execute(state.update().where(state.c.application_id == application_id).values(
                    step_state=step_state, updated_at=stamp))
                history_row(connection, user, record, "CREDIT_APPROVAL_SENT_BACK", to_stage="Credit", to_step=target_step,
                    status="Sent Back", remarks=data.comment, details={"level": current["role_code"]})
                result = {"status": "SENT_BACK", "stage": "Credit", "next_step": target_step, "loan_number": None}
            elif data.decision == "ESCALATE":
                connection.execute(approval_chain.update().where(approval_chain.c.id == current["id"]).values(
                    status="ESCALATED", decided_by=user, decided_at=stamp, decision="ESCALATE", remarks=data.comment))
                next_order = max(int(row["level_order"]) for row in live_chain) + 1
                next_existing = next((row for row in live_chain if row["role_code"] == target_role), None)
                if next_existing:
                    connection.execute(approval_chain.update().where(approval_chain.c.id == next_existing["id"]).values(
                        status="PENDING", started_at=stamp,
                        details={**(next_existing["details"] or {}), "escalated_from": current["role_code"],
                            "reason": data.comment}))
                else:
                    connection.execute(approval_chain.insert().values(application_id=application_id,
                        chain_version=current["chain_version"], level_order=next_order, role_code=target_role,
                        status="PENDING", assigned_to=None, started_at=stamp, decided_by=None,
                        decided_at=None, decision=None, remarks=None,
                        details={"escalated_from": current["role_code"], "reason": data.comment}))
                history_row(connection, user, record, "CREDIT_APPROVAL_ESCALATED", to_stage="Credit", to_step="Credit Approval",
                    status="Awaiting " + target_role, remarks=data.comment, details={"from": current["role_code"], "to": target_role})
                result = {"status": "ESCALATED", "stage": "Credit", "next_role": target_role, "loan_number": None}
            else:
                decision_required_role = plan["required_role"]
                if (current.get("details") or {}).get("escalated_from"):
                    decision_required_role = current["role_code"]
                progress = approval_action_result(current["role_code"], decision_required_role, "APPROVE")
                if delegation:
                    # Delegates act only within the named level, retaining the principal in the audit trail.
                    actor_details = {"delegated_for": delegation["approver_id"], "delegation_id": delegation["id"]}
                else:
                    actor_details = {}
                connection.execute(approval_chain.update().where(approval_chain.c.id == current["id"]).values(
                    status="APPROVED", decided_by=user, decided_at=stamp, decision="APPROVE", remarks=data.comment,
                    details={**(current.get("details") or {}), **actor_details}))
                if not progress["final"]:
                    next_row = next((row for row in live_chain if row["level_order"] > current["level_order"] and row["status"] == "SKIPPED"), None)
                    if not next_row:
                        raise HTTPException(409, "The next approval level is missing from the configured chain")
                    connection.execute(approval_chain.update().where(approval_chain.c.id == next_row["id"]).values(
                        status="PENDING", started_at=stamp))
                    history_row(connection, user, record, "CREDIT_APPROVAL_FORWARDED", to_stage="Credit", to_step="Credit Approval",
                        status="Awaiting " + next_row["role_code"], remarks=data.comment,
                        details={"approved_level": current["role_code"], "next_level": next_row["role_code"]})
                    result = {"status": "FORWARDED", "stage": "Credit", "next_role": next_row["role_code"], "loan_number": None}
                else:
                    latest = connection.scalar(select(decisions.c.version).where(decisions.c.application_id == application_id,
                        decisions.c.decision_type == "FINAL_CREDIT_APPROVAL").order_by(decisions.c.version.desc()).limit(1)) or 0
                    condition_items = []
                    for item in data.conditions:
                        description = str(item.get("description", "")).strip()
                        if len(description) < 3:
                            raise HTTPException(422, "Each sanction condition needs a description")
                        condition_type = str(item.get("condition_type", "SANCTION")).upper()
                        owner_role = str(item.get("owner_role", "SANCTION")).upper()
                        due_stage = str(item.get("due_stage", "Sanction Decision")).strip()
                        if condition_type not in {"SANCTION", "PRE_DISBURSAL"} or not owner_role or not due_stage:
                            raise HTTPException(422, "Each condition needs a valid type, owner and due stage")
                        condition_items.append({"description": description, "condition_type": condition_type,
                            "owner_role": owner_role, "due_stage": due_stage})
                        connection.execute(conditions.insert().values(application_id=application_id,
                            condition_type=condition_type, description=description, owner_role=owner_role,
                            due_stage=due_stage, status="OPEN", created_by=user, created_at=stamp))
                    approvers = [{"level": row["role_code"],
                        "user_id": user if row["id"] == current["id"] else row["decided_by"],
                        "decided_at": stamp.isoformat() if row["id"] == current["id"] else
                            row["decided_at"].isoformat() if row["decided_at"] else None,
                        "decision": "APPROVE" if row["id"] == current["id"] else row["decision"]}
                        for row in live_chain if row["status"] == "APPROVED" or row["id"] == current["id"]]
                    frozen = {"approved_amount": str(amount), "approved_tenure_months": tenure,
                        "annual_rate_pct": str(rate), "conditions": condition_items,
                        "validity_days": data.validity_days, "cam_version": latest_credit["version"],
                        "approvers": approvers, "policy_versions": record["product"].get("policy_versions"),
                        "loan_number": None}
                    connection.execute(decisions.insert().values(application_id=application_id,
                        decision_type="FINAL_CREDIT_APPROVAL", version=latest + 1, decision="APPROVE",
                        payload=frozen, status="APPROVED", maker_id=approved_rec["maker_id"], checker_id=user,
                        checker_comment=data.comment, created_at=stamp, approved_at=stamp))
                    step_state["Credit Approval"] = "Completed"
                    step_state["Conditions Review"] = "In Progress"
                    connection.execute(state.update().where(state.c.application_id == application_id).values(
                        decision_locked_at=stamp, step_state=step_state, updated_at=stamp))
                    connection.execute(summary.update().where(summary.c.application_id == application_id).values(
                        stage="Pre-Sanction", sub_stage="Conditions Review", status="Credit approved", stage_entered_at=stamp))
                    history_row(connection, user, record, "CREDIT_APPROVED", to_stage="Pre-Sanction",
                        to_step="Conditions Review", status="Credit approved", remarks=data.comment,
                        details={"decision": frozen, "credit_approval_policy": "versioned"})
                    result = {"status": "APPROVED", "stage": "Pre-Sanction", "next_step": "Conditions Review",
                        "decision_locked": True, "loan_number": None, "loan_number_message": "Loan number: next step"}
        audit(user, record, "CREDIT_APPROVAL_" + data.decision, new_value={"level": current["role_code"],
            "result": result, "conditions": data.conditions, "validity_days": data.validity_days},
            reason=data.comment, request=request)
        if result.get("status") == "APPROVED":
            event_bus.publish(CREDIT_APPROVED, CREDIT_APPROVED_VERSION, CreditApprovedV1(
                event_id=str(uuid.uuid5(uuid.NAMESPACE_URL,
                    f"credit-approved:{application_id}:{latest + 1}")), application_id=application_id,
                application_number=record["application_number"], branch_id=record["branch_id"],
                product_code=record["product_code"], approved_amount=str(amount), tenure_months=tenure,
                annual_rate_pct=str(rate), cam_version=latest_credit["version"],
                approved_at=stamp.isoformat(), approved_by=user))
            from app.modules.los.services.loan_number_service import get_loan_number
            result["loan_number"] = get_loan_number(application_id)
            result["loan_number_message"] = result["loan_number"] or "Loan number is being issued"
            with database("los").connect() as connection:
                current_stage = connection.execute(select(summary.c.stage, summary.c.sub_stage).where(
                    summary.c.application_id == application_id)).mappings().one()
            try:
                from app.modules.los.services.allocation_service import allocate_stage_entry
                allocate_stage_entry(application_id, current_stage["stage"], "Credit", record["branch_id"], entered_at=stamp)
            except Exception:
                logger.exception("Stage allocation failed after final credit approval application_id=%s", application_id)
            result["stage"] = current_stage["stage"]
            result["next_step"] = current_stage["sub_stage"]
        return result

    @router.get("/approval-inbox")
    def approval_inbox(user: int = Depends(actor_dependency)):
        roles = roles_for(user, 1)
        if not roles.intersection({"CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER", "ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Credit Approval inbox access denied")
        with database("los").connect() as connection:
            query = credit_approval_inbox_query(approval_chain, applications, summary,
                requirements, products, state)
            rows = connection.execute(query).mappings().all()
            result = []
            for row in rows:
                if row["role_code"] in roles or active_delegation(connection, {"branch_id": row["branch_id"],
                    "product_code": row["product_code"]}, row["role_code"], user, now()):
                    try:
                        branch_access(user, row["branch_id"])
                    except HTTPException:
                        continue
                    item = dict(row)
                    result.append(item)
        return {"items": result}

    @router.get("/approval-delegates")
    def approval_delegate_options(branch_id: int, role_code: str, user: int = Depends(actor_dependency)):
        roles = roles_for(user, branch_id)
        if role_code not in {"CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"}:
            raise HTTPException(422, "Choose a configured Credit approval level")
        if role_code not in roles and not roles.intersection({"ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Only the approver for this level can choose a delegate")
        try:
            branch_access(user, branch_id)
        except HTTPException:
            if not roles.intersection({"ADMIN", "SUPER_ADMIN"}):
                raise
        people = branch_employees_by_roles(user, branch_id, [role_code])
        return {"items": [{"id": person["id"], "employee_code": person.get("employee_code"),
            "full_name": person.get("full_name")} for person in people if person["id"] != user]}

    @router.post("/delegations")
    def create_delegation(data: DelegationInput, request: Request, user: int = Depends(actor_dependency)):
        record_roles = roles_for(user, data.branch_id)
        if data.role_code not in record_roles and not record_roles.intersection({"ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Only an approver can delegate their own approval level")
        if data.delegate_id == user or data.effective_to <= data.effective_from:
            raise HTTPException(422, "Choose another employee and a valid delegation period")
        delegate_roles = roles_for(data.delegate_id, data.branch_id)
        if data.role_code not in delegate_roles:
            raise HTTPException(422, "The delegate must have the same Credit approval role")
        try:
            branch_access(user, data.branch_id)
        except HTTPException:
            if not record_roles.intersection({"ADMIN", "SUPER_ADMIN"}):
                raise
        stamp = now()
        with database("los").begin() as connection:
            overlap = connection.scalar(select(approval_delegations.c.id).where(
                approval_delegations.c.branch_id == data.branch_id,
                approval_delegations.c.product_code == data.product_code,
                approval_delegations.c.role_code == data.role_code,
                approval_delegations.c.approver_id == user, approval_delegations.c.revoked_at.is_(None),
                approval_delegations.c.effective_from <= data.effective_to,
                approval_delegations.c.effective_to >= data.effective_from).limit(1))
            if overlap:
                raise HTTPException(409, "An active delegation already covers this period")
            inserted = connection.execute(approval_delegations.insert().values(branch_id=data.branch_id,
                product_code=data.product_code, role_code=data.role_code, approver_id=user,
                delegate_id=data.delegate_id, effective_from=data.effective_from,
                effective_to=data.effective_to, reason=data.reason, created_by=user, created_at=stamp))
            delegation_id = inserted.inserted_primary_key[0]
        audit(user, {"id": 0, "branch_id": data.branch_id, "roles": record_roles}, "CREDIT_APPROVAL_DELEGATED",
            new_value={"delegation_id": delegation_id, "delegate_id": data.delegate_id,
                "role_code": data.role_code, "effective_from": data.effective_from.isoformat(),
                "effective_to": data.effective_to.isoformat()}, reason=data.reason, request=request)
        return {"id": delegation_id, "status": "ACTIVE"}

    @router.get("/options")
    def options(user: int = Depends(actor_dependency)):
        return {"deviation_reasons": list_reason_codes("DEVIATION", "Credit"),
                "rejection_reasons": list_reason_codes("CREDIT_REJECTION", "Credit")}

    @router.get("/loan-numbers/by-application/{application_id}")
    def loan_number_by_application(application_id: int, user: int = Depends(actor_dependency)):
        with database("los").connect() as connection:
            value = connection.execute(select(loan_numbers).where(
                loan_numbers.c.application_id == application_id)).mappings().one_or_none()
        row = dict(value) if value else None
        if not row:
            raise HTTPException(404, "Loan number not found for this application")
        branch_access(user, row["branch_id"])
        return row

    @router.get("/loan-numbers/search")
    def search_loan_numbers(q: str, user: int = Depends(actor_dependency)):
        q = q.strip()
        if not q or len(q) > 100:
            raise HTTPException(422, "Enter an application ID or loan number to search")
        pattern = f"%{q.strip()}%"
        predicates = [loan_numbers.c.loan_number.ilike(pattern),
            applications.c.application_number.ilike(pattern)]
        if q.isdigit():
            predicates.append(loan_numbers.c.application_id == int(q))
        with database("los").connect() as connection:
            rows = connection.execute(select(loan_numbers, applications.c.application_number).select_from(
                loan_numbers.join(applications, applications.c.id == loan_numbers.c.application_id)
            ).where(or_(*predicates)).order_by(loan_numbers.c.generated_at.desc()).limit(50)).mappings().all()
        visible = []
        for row in rows:
            try:
                branch_access(user, row["branch_id"])
            except HTTPException:
                continue
            visible.append(dict(row))
        return {"items": visible}

    @router.get("/loan-numbers/{loan_number}")
    def find_loan_number(loan_number: str, user: int = Depends(actor_dependency)):
        with database("los").connect() as connection:
            row = connection.execute(select(loan_numbers).where(
                loan_numbers.c.loan_number == loan_number)).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "Loan number not found")
        branch_access(user, row["branch_id"])
        return dict(row)

    @router.post("/loan-numbers/{loan_number}/void")
    def void_loan_number(loan_number: str, data: LoanNumberVoidInput, request: Request,
                         user: int = Depends(actor_dependency)):
        with database("los").begin() as connection:
            row = connection.execute(select(loan_numbers).where(
                loan_numbers.c.loan_number == loan_number).with_for_update()).mappings().one_or_none()
            if not row:
                raise HTTPException(404, "Loan number not found")
            roles = authorize(user, row["branch_id"], {"ADMIN", "SUPER_ADMIN"}, write=True)
            if row["status"] == "VOID":
                raise HTTPException(409, "Loan number is already void")
            connection.execute(loan_numbers.update().where(loan_numbers.c.id == row["id"]).values(
                status="VOID", voided_at=now(), void_reason=data.reason))
        audit(user, {"id": row["application_id"], "branch_id": row["branch_id"], "roles": roles},
              "LOAN_NUMBER_VOIDED", old_value={"status": row["status"]},
              new_value={"loan_number": loan_number, "status": "VOID"}, reason=data.reason, request=request)
        return {"loan_number": loan_number, "status": "VOID"}

    return router


def _minimal_pdf(lines):
    def esc(value):
        return str(value).encode("ascii", "replace").decode("ascii").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    wrapped = [part for line in lines for part in (textwrap.wrap(str(line), width=88) or [""])]
    page_lines = [wrapped[index:index + 34] for index in range(0, len(wrapped), 34)] or [[]]
    page_ids = [4 + index * 2 for index in range(len(page_lines))]
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_lines)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for index, content_lines in enumerate(page_lines):
        page_id = page_ids[index]
        content_id = page_id + 1
        text = ["BT", "/F1 10 Tf", "45 750 Td"]
        for row, line in enumerate(content_lines):
            if row:
                text.append("0 -20 Td")
            text.append(f"({esc(line)[:4000]}) Tj")
        text.append("ET")
        stream = "\n".join(text).encode("ascii")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode())
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n"); offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(out)); out.extend(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = len(out); out.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return bytes(out)
