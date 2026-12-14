Warning: truncated output (original token count: 35061)
Total output lines: 1987

"""Credit and Pre-Sanction workspace endpoints for configured LOS products."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import hashlib
import logging
import textwrap
import uuid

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
    cam_decimal, super_admin_decision_denied,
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
    appraisal_drafts = table("los", "credit_appraisal_drafts")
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

    def analyst_workloads(connection, branch_id):
        rows = connection.execute(select(assignments.c.analyst_id,
            func.count(func.distinct(assignments.c.application_id)).label("workload")).select_from(
                assignments.join(applications, applications.c.id == assignments.c.application_id)
                .join(summary, summary.c.application_id == assignments.c.application_id)
            ).where(assignments.c.released_at.is_(None), applications.c.branch_id == branch_id,
                    summary.c.stage == "Credit").group_by(assignments.c.analyst_id)).all()
        return {row[0]: int(row[1]) for row in rows}

    class AllocationInput(BaseModel):
        analyst_id: int | None = None
        mode: str = Field(default="MANUAL", pattern="^(MANUAL|ROUND_ROBIN)$")
        reason: str | None = Field(default=None, max_length=500)
        priority: str = "NORMAL"

    class DeviationInput(BaseModel):
        rule_code: str = Field(min_length=1, max_length=80)
        deviation_type: str = Field(min_length=1, max_length=48)
        actual_value: object = None
        policy_value: object = None
        reason_code: str = Field(min_length=1, max_length=60)
        mitigant: str = Field(min_length=2, max_length=2000)

    class AppraisalInput(BaseModel):
        assessed_values: dict
        adjustment_reason: str | None = Field(default=None, max_length=1000)
        bank_statement: dict = Field(default_factory=dict)
        manual_bank_summary: dict = Field(default_factory=dict)
        bureau_summary: dict = Field(default_factory=dict)
        proposal: dict
        risks: list[str] = Field(default_factory=list)
        mitigants: list[str] = Field(default_factory=list)
        strengths: list[str] = Field(default_factory=list)
        comments: list[str] = Field(default_factory=list)
        deviations: list[DeviationInput] = Field(default_factory=list)

    class AppraisalDraftInput(BaseModel):
        tab_code: str = Field(pattern="^(applicant|income|bureau|bank_analysis|eligibility|proposed_terms|risks)$")
        values: dict

    class EligibilityPreviewInput(BaseModel):
        proposal: dict
        assessed_values: dict
        manual_bank_summary: dict = Field(default_factory=dict)
        bureau_summary: dict = Field(default_factory=dict)

    class ReopenAppraisalInput(BaseModel):
        reason: str = Field(min_length=3, max_length=1000)

    class CommentInput(BaseModel):
        comment: str = Field(min_length=1, max_length=2000)

    class RecommendationInput(BaseModel):
        decision: str = Field(pattern="^(APPROVE|REJECT|SEND_BACK|MORE_INFORMATION)$")
        remarks: str = Field(min_length=2, max_length=1000)
        reason_code: str | None = None
        query_subject: str | None = Field(default=None, max_length=160)
        query_text: str | None = Field(default=None, max_length=2000)
        assigned_role: str | None = None

    class ReviewDecisionInput(BaseModel):
        decision: str = Field(pattern="^(APPROVE|REJECT|SEND_BACK)$")
        comment: str = Field(min_length=2, max_length=1000)
        reason_code: str | None = None

    class FinalApprovalInput(BaseModel):
        decision: str = Field(pattern="^(APPROVE|REJECT|SEND_BACK|ESCALATE)$")
        comment: str = Field(min_length=2, max_length=1000)
        reason_code: str | None = None
        target: str | None = Field(default=None, pattern="^(ANALYST|PREVIOUS|NEXT)$")
        conditions: list[dict] = Field(default_factory=list)
        validity_days: int = Field(default=30, ge=1, le=3650)

    class DelegationInput(BaseModel):
        branch_id: int = Field(gt=0)
        product_code: str = Field(min_length=2, max_length=40)
        role_code: str = Field(pattern="^(CREDIT_MANAGER|REGIONAL_CREDIT|CHIEF_CREDIT_OFFICER)$")
        delegate_id: int = Field(gt=0)
        effective_from: datetime
        effective_to: datetime
        reason: str = Field(min_length=5, max_length=500)

    class ConditionsInput(BaseModel):
        items: list[dict]
        remarks: str = Field(min_length=2, max_length=1000)

    class LoanNumberVoidInput(BaseModel):
        reason: str = Field(min_length=5, max_length=500)

    @router.get("/queue")
    def credit_queue(branch_id: int, user: int = Depends(actor_dependency)):
        roles = authorize(user, branch_id)
        manager_roles = {"CREDIT", "CREDIT_MANAGER", "ADMIN", "SUPER_ADMIN"}
        analyst_roles = {"CREDIT_ANALYST"}
        if not can_access_credit_queue(roles):
            raise HTTPException(403, "Credit queue access denied")
        stmt = select(applications.c.id, applications.c.application_number, applications.c.branch_id,
                      applications.c.created_at, summary.c.stage, summary.c.sub_stage,
                      summary.c.status, summary.c.stage_entered_at, requirements.c.requested_amount,
                      requirements.c.tenure_months, products.c.product_code, products.c.sub_product_code)
        stmt = stmt.select_from(applications.join(summary, summary.c.application_id == applications.c.id)
            .join(requirements, requirements.c.application_id == applications.c.id)
            .join(products, products.c.id == requirements.c.product_version_id)).where(
                applications.c.branch_id == branch_id, summary.c.stage.in_(["Credit", "Pre-Sanction"]))
        with database("los").connect() as connection:
            rows = [dict(row) for row in connection.execute(stmt.order_by(summary.c.stage_entered_at)).mappings()]
            # Regional and chief approvers need to see the Credit Approval inbox
            # as well as deviation items. The case endpoint and decision endpoint
            # still enforce the exact configured role and authority.
            assigned = connection.execute(credit_queue_state_query(
                state, [row["id"] for row in rows])).mappings().all()
        state_by_id = {row["application_id"]: dict(row) for row in assigned}
        result = []
        for row in rows:
            row.update(state_by_id.get(row["id"], {}))
            row["tat_age_hours"] = elapsed_tat_hours(row.get("stage_entered_at"), row.get("created_at"))
            row["tat_breached"] = bool(row.get("tat_due_at") and now() > row["tat_due_at"])
            row["assigned_to_me"] = (row.get("assigned_analyst_id") is not None and
                int(row["assigned_analyst_id"]) == int(user))
            result.append(row)
        if roles.intersection(manager_roles):
            with database("los").connect() as connection:
                workload = analyst_workloads(connection, branch_id)
            for row in result:
                row["analyst_candidates"] = []
                if row.get("stage") != "Credit" or row.get("sub_stage") not in {"Credit Allocation", "Credit Appraisal", "CAM (Credit Appraisal Memo)"}:
                    continue
                try:
                    record = case_record(row["id"], user)
                    config = credit_config(record)
                    allocation = policy_value(record,
                        config.get("allocation_policy_key", "credit_allocation"), required=True)
                    allocation = allocation.get("value", allocation) if isinstance(allocation, dict) else allocation
                    if not isinstance(allocation, dict):
                        continue
                    candidate_roles = credit_analyst_role_codes(allocation.get("analyst_roles"),
                                                                  config.get("analyst_roles"))
                    candidates = credit_allocation_candidates(user, branch_id, candidate_roles,
                        allocation.get("scope", "BRANCH"))
                    amount = Decimal(str(record["requested_amount"]))
                    row["analyst_candidates"] = [candidate | {"workload": workload.get(candidate["id"], 0)}
                        for candidate in candidates
                        if choose_analyst([candidate], amount, allocation, "ROUND_ROBIN") is not None]
                    assigned = next((candidate for candidate in candidates
                        if candidate["id"] == row.get("assigned_analyst_id")), None)
                    if assigned:
                        row["assigned_analyst_name"] = assigned["full_name"]
                    elif row.get("assigned_analyst_id"):
                        person = employee_brief(user, branch_id, int(row["assigned_analyst_id"]))
                        row["assigned_analyst_name"] = (person or {}).get("full_name")
                except HTTPException as exc:
                    if exc.status_code not in {404, 409}:
                        raise
        # Analysts see only their assigned cases; managers and approvers see
        # the branch queue. The API remains the source of access control.
        if roles.intersection(analyst_roles) and not roles.intersection(manager_roles):
            result = [row for row in result if row["assigned_to_me"]]
            person = employee_brief(user, branch_id, user)
            for row in result:
                row["assigned_analyst_name"] = (person or {}).get("full_name") or "Credit Analyst"
        return {"items": result}

    @router.get("/cases/{application_id}")
    def credit_case(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        ensure_routed_case_access(user, record)
        with database("los").connect() as connection:
            state_info = connection.execute(select(state).where(state.c.application_id == application_id)).mappings().one_or_none()
            appraisal_rows = connection.execute(select(appraisals).where(appraisals.c.application_id == application_id)
                .order_by(appraisals.c.version.desc())).mappings().all()
            case_deviation_rows = connection.execute(select(deviations).where(deviations.c.application_id == application_id)
                .order_by(deviations.c.id)).mappings().all()
            condition_rows = connection.execute(select(conditions).where(conditions.c.application_id == application_id)
                .order_by(conditions.c.id)).mappings().all()
            assignment_rows = connection.execute(select(assignments).where(assignments.c.application_id == application_id)
                .order_by(assignments.c.id.desc())).mappings().all()
            appraisal_draft_row = connection.execute(select(appraisal_drafts).where(
                appraisal_drafts.c.application_id == application_id)).mappings().one_or_none()
            loan_number_row = connection.execute(select(loan_numbers).where(
                loan_numbers.c.application_id == application_id)).mappings().one_or_none()
            approval_rows = connection.execute(select(approval_chain).where(
                approval_chain.c.application_id == application_id).order_by(
                approval_chain.c.chain_version.desc(), approval_chain.c.level_order)).…20061 tokens truncated…mber(application_id)
            with database("los").connect() as connection:
                current_stage = connection.execute(select(summary.c.stage, summary.c.sub_stage).where(
                    summary.c.application_id == application_id)).mappings().one()
            return {"status": "APPROVED", "stage": current_stage["stage"],
                "next_step": current_stage["sub_stage"], "decision_locked": True,
                "loan_number": number, "loan_number_message": number or "Loan number is being issued"}
        stage_guard(record, "Credit", "Credit Approval")
        config = credit_config(record)
        stamp = now()
        with database("los").connect() as connection:
            approved_rec = connection.execute(select(decisions).where(decisions.c.application_id == application_id,
                decisions.c.decision_type == "RECOMMENDATION", decisions.c.decision == "APPROVE",
                decisions.c.status == "APPROVED").order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
            assigned_state = connection.execute(select(state).where(state.c.application_id == application_id)).mappings().one_or_none()
            latest_credit = latest_appraisal(connection, application_id)
            pending = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(deviations).where(
                deviations.c.application_id == application_id, deviations.c.status == "PENDING"))
            chain_rows = connection.execute(select(approval_chain).where(
                approval_chain.c.application_id == application_id).order_by(
                approval_chain.c.chain_version.desc(), approval_chain.c.level_order)).mappings().all()
        if not approved_rec:
            raise HTTPException(409, "Approved Credit Recommendation is required before final approval")
        if not latest_credit:
            raise HTTPException(409, "Latest credit appraisal is unavailable")
        proposed = latest_credit.get("recommendation") or {}
        try:
            amount = Decimal(str(proposed["amount"]))
            tenure = int(proposed["tenure_months"])
            rate = Decimal(str(proposed["annual_rate_pct"]))
        except (KeyError, InvalidOperation, TypeError, ValueError):
            raise HTTPException(409, "Credit appraisal must include an approved amount, rate and tenure")
        if not credit_approver_is_independent(user, latest_credit["created_by"], approved_rec["maker_id"]):
            raise HTTPException(403, "The CAM preparer and recommendation maker cannot approve this case")
        if pending:
            raise HTTPException(409, "Resolve all deviations before final approval")
        if assigned_state and assigned_state["decision_locked_at"]:
            raise HTTPException(409, "Credit decision is already locked")
        with database("los").connect() as connection:
            matrix, plan = required_approval(record, connection, amount)
        if not plan["roles"]:
            raise HTTPException(409, plan.get("error") or "Credit Approval levels are not configured")
        if not chain_rows:
            with database("los").begin() as connection:
                seed_approval_chain(connection, record, amount, stamp, 1)
            with database("los").connect() as connection:
                chain_rows = connection.execute(select(approval_chain).where(
                    approval_chain.c.application_id == application_id).order_by(approval_chain.c.level_order)).mappings().all()
        active_rows = [dict(row) for row in chain_rows if row["chain_version"] == chain_rows[0]["chain_version"]]
        current = next((row for row in active_rows if row["status"] == "PENDING"), None)
        if not current:
            raise HTTPException(409, "There is no pending approval action for this case")
        actor_role = next((role for role in record["roles"] if role in approval_roles and role == current["role_code"]), None)
        delegation = None
        if not actor_role:
            with database("los").connect() as connection:
                delegation = active_delegation(connection, record, current["role_code"], user, stamp)
            if delegation:
                actor_role = current["role_code"]
        if not actor_role and not record["roles"].intersection({"ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "This approval is waiting for " + current["role_code"].replace("_", " "))
        if record["roles"].intersection({"ADMIN", "SUPER_ADMIN"}) and not actor_role:
            raise HTTPException(403, "Super users can view the approval chain; an assigned approver must take the action")
        if data.decision in {"REJECT", "SEND_BACK", "ESCALATE"} and not data.comment.strip():
            raise HTTPException(422, "Enter remarks for this approval action")
        if data.decision == "REJECT":
            reason = get_reason_code(data.reason_code, "CREDIT_REJECTION", "Credit")
            if not reason:
                raise HTTPException(422, "Choose an active rejection reason code")
        if data.decision == "ESCALATE":
            try:
                target_role = approval_action_result(current["role_code"], plan["required_role"], "ESCALATE")["next_role"]
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
        elif data.decision == "SEND_BACK" and data.target == "NEXT":
            raise HTTPException(422, "Choose the previous level or the analyst for send-back")
        if data.decision == "SEND_BACK":
            try:
                approval_action_result(current["role_code"], plan["required_role"], "SEND_BACK", data.target or "ANALYST")
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        with database("los").begin() as connection:
            locked_state = connection.execute(select(state).where(
                state.c.application_id == application_id).with_for_update()).mappings().one_or_none()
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
