"""Credit and Pre-Sanction workspace endpoints for configured LOS products."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import hashlib
import textwrap
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select

from app.modules.audit.public import make_event, publish_event
from app.modules.identity_org.public import (
    branch_access, branch_employees_by_roles, credit_allocation_candidates, employee_brief, has_role, role_codes,
)
from app.modules.integration_adapter.public import analyze_bank_statement, analyze_bureau
from app.modules.masters.public import (
    add_working_hours, get_reason_code, list_reason_codes, list_workflow_templates,
)
from app.modules.product_policy.public import (
    calculate_fee_breakup, calculate_schedule, check_eligibility, get_application_product,
)
from app.shared.db import database, table
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    LOAN_NUMBER_GENERATED, LOAN_NUMBER_GENERATED_VERSION, LoanNumberGeneratedV1,
    NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1,
)
from app.modules.los.services.credit_rules import (
    authority_for_amount, calculate_foir, can_access_assigned_credit_case, can_access_credit_queue, choose_analyst,
    credit_case_deviation_data, credit_queue_state_query,
    credit_analyst_role_codes,
    deviation_authority, elapsed_tat_hours,
    maximum_eligible_amount, resolve_pricing_band, workflow_credit_settings,
    evaluate_cam_readiness, validate_cam_tab,
)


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
    appraisal_drafts = table("los", "credit_appraisal_drafts")
    history = table("los", "stage_history")
    queries = table("los", "application_queries")

    def now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def issue_loan_number(connection, record, user_id, settings, stamp):
        existing = connection.execute(select(loan_numbers).where(
            loan_numbers.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
        if existing:
            if existing["status"] == "VOID":
                raise HTTPException(409, "This application already has a void loan number; numbers are never reused")
            return dict(existing), False
        year_2 = stamp.strftime("%y")
        counter = connection.execute(select(loan_number_counters).where(
            loan_number_counters.c.series_key == "GLOBAL").with_for_update()).mappings().one_or_none()
        # The locked counter serializes approvals for different applications;
        # recheck the application after acquiring it to make duplicate clicks
        # idempotent even when both requests started before the first commit.
        existing = connection.execute(select(loan_numbers).where(
            loan_numbers.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
        if existing:
            return dict(existing), False
        if counter is None:
            connection.execute(loan_number_counters.insert().values(
                series_key="GLOBAL", year_2=year_2, next_sequence=2))
            sequence = 1
        else:
            sequence = 1 if counter["year_2"] != year_2 else int(counter["next_sequence"])
            connection.execute(loan_number_counters.update().where(
                loan_number_counters.c.series_key == "GLOBAL").values(
                    year_2=year_2, next_sequence=sequence + 1))
        template = settings.get("loan_number_format", "AF{YY}{SEQ:05d}")
        try:
            number = template.format(YY=year_2, SEQ=sequence,
                BRANCH=record["branch_id"], PRODUCT=record["product_code"])
        except (KeyError, ValueError) as exc:
            raise HTTPException(409, "Approved loan number format is invalid") from exc
        if not number or len(number) > 32:
            raise HTTPException(409, "Approved loan number format must produce 1–32 characters")
        connection.execute(loan_numbers.insert().values(
            loan_number=number, application_id=record["id"], branch_id=record["branch_id"],
            product_code=record["product_code"], year_2=year_2, sequence_no=sequence, status="ACTIVE",
            generated_at=stamp, approved_by=user_id))
        issued = connection.execute(select(loan_numbers).where(
            loan_numbers.c.application_id == record["id"])).mappings().one()
        return dict(issued), True

    def roles_for(user_id, branch_id):
        return role_codes(user_id, branch_id) | role_codes(user_id)

    def authorize(user_id, branch_id, allowed=None, write=False):
        roles = roles_for(user_id, branch_id)
        if roles.intersection({"SUPER_ADMIN", "ADMIN"}):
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
            raise HTTPException(409, "Complete Credit Allocation first")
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

    class TermsPreviewInput(BaseModel):
        amount: Decimal = Field(gt=0)
        tenure_months: int = Field(gt=0)
        annual_rate_pct: Decimal = Field(gt=0)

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
        decision: str = Field(pattern="^(APPROVE|REJECT)$")
        comment: str = Field(min_length=2, max_length=1000)
        reason_code: str | None = None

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
        sections_data = read_sections(application_id)
        product = record["product"]
        config = credit_config(record)
        latest = dict(appraisal_rows[0]) if appraisal_rows else None
        authority_matrix = policy_value(record, config.get("authority_matrix_policy_key", "credit_approval_authority_matrix"))
        if isinstance(authority_matrix, dict) and "value" in authority_matrix:
            authority_matrix = authority_matrix["value"]
        final_authority = None
        if latest and authority_matrix:
            proposed = latest.get("recommendation") or {}
            if proposed.get("amount") is not None:
                final_authority = authority_for_amount(authority_matrix, proposed["amount"])
        analyst_candidates = []
        if record["stage"] == "Credit":
            # Preserve any product-specific analyst roles while supporting the
            # standard roles used by current and legacy employee masters.
            candidate_roles = credit_analyst_role_codes(config.get("analyst_roles"))
            analyst_candidates = branch_employees_by_roles(user, record["branch_id"], candidate_roles)
            with database("los").connect() as connection:
                workload = analyst_workloads(connection, record["branch_id"])
            analyst_candidates = [person | {"workload": workload.get(person["id"], 0)}
                                  for person in analyst_candidates]
        bureau_source = sections_data.get("bureau", {}).get("summary") or sections_data.get("bureau", {})
        deviation_matrix = policy_value(record, config.get("deviation_matrix_policy_key", "credit_deviation_approval_matrix"))
        case_deviations, deviation_types = credit_case_deviation_data(case_deviation_rows, deviation_matrix)
        safe_appraisals = [{key: value for key, value in dict(row).items() if key != "memo_pdf"}
                           for row in appraisal_rows]
        declared_financial = sections_data.get("employment_income") or sections_data.get("financial") or {}
        declared_cam = {"monthly_salary": declared_financial.get("net_salary") or declared_financial.get("monthly_salary"),
            "other_income": declared_financial.get("other_income", 0),
            "declared_obligations": declared_financial.get("existing_emis", declared_financial.get("existing_obligations", 0)),
            "employment_type": declared_financial.get("employer_type") or declared_financial.get("employment_type"),
            "months_with_current_employer": declared_financial.get("employment_months")}
        cam_readiness = evaluate_cam_readiness(
            dict(appraisal_draft_row["payload"] or {}) if appraisal_draft_row else {},
            list(appraisal_draft_row["completed_tabs"] or []) if appraisal_draft_row else [],
            declared=declared_cam)
        return {"application_id": application_id, "application_number": record["application_number"],
            "branch_id": record["branch_id"], "stage": record["stage"], "step": record["sub_stage"],
            "status": record["status"], "stage_entered_at": record["stage_entered_at"],
            "requested_amount": str(record["requested_amount"]), "tenure_months": record["tenure_months"],
            "product_code": record["product_code"], "sub_product_code": record["sub_product_code"],
            "product_limits": {key: product.get(key) for key in ("amount_min", "amount_max", "tenure_min", "tenure_max", "rate_min_pa", "rate_max_pa")},
            "product_name": product.get("product_name"), "product_configuration": product.get("configuration"),
            "policy_versions": product.get("policy_versions"), "roles": sorted(record["roles"]),
            "assigned_analyst_id": state_info["assigned_analyst_id"] if state_info else None,
            "priority": state_info["priority"] if state_info else "NORMAL",
            "tat_due_at": state_info["tat_due_at"] if state_info else None,
            "tat_breached": bool(state_info and state_info["tat_due_at"] and now() > state_info["tat_due_at"]),
            "final_approval_role": final_authority.get("role") if final_authority else None,
            "step_state": (state_info["step_state"] or {}) if state_info else {},
            "sections": sections_data, "bureau_summary": analyze_bureau(bureau_source, "MOCK"),
            "appraisals": safe_appraisals,
            "deviations": case_deviations,
            "conditions": [dict(row) for row in condition_rows],
            "assignments": [dict(row) for row in assignment_rows],
            "loan_number": dict(loan_number_row) if loan_number_row else None,
            "appraisal_draft": ({"payload": dict(appraisal_draft_row["payload"] or {}),
                "completed_tabs": list(appraisal_draft_row["completed_tabs"] or []),
                "updated_at": appraisal_draft_row["updated_at"].isoformat() if appraisal_draft_row["updated_at"] else None}
                if appraisal_draft_row else {"payload": {}, "completed_tabs": []}),
            "cam_readiness": cam_readiness,
            "analyst_candidates": analyst_candidates,
            "deviation_types": deviation_types,
            "condition_templates": list_workflow_templates(config.get("condition_template_type", "CREDIT_CONDITION"), record["product_code"])}

    @router.post("/cases/{application_id}/allocate")
    def allocate(application_id: int, data: AllocationInput, request: Request,
                  user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER"}, write=True)
        stage_guard(record, "Credit")
        if record["sub_stage"] not in {"Credit Allocation", "CAM (Credit Appraisal Memo)"}:
            raise HTTPException(409, "Analyst allocation is closed after CAM begins")
        config = credit_config(record)
        allocation = policy_value(record, config.get("allocation_policy_key", "credit_allocation"), required=True)
        allocation = allocation.get("value", allocation) if isinstance(allocation, dict) else allocation
        if not isinstance(allocation, dict):
            raise HTTPException(409, "Approved credit allocation policy is not configured")
        roles_allowed = credit_analyst_role_codes(allocation.get("analyst_roles"),
                                                   config.get("analyst_roles"))
        candidates = credit_allocation_candidates(user, record["branch_id"], roles_allowed,
            allocation.get("scope", "BRANCH"))
        amount = Decimal(str(record["requested_amount"]))
        with database("los").connect() as connection:
            workload = analyst_workloads(connection, record["branch_id"])
        candidates = [candidate | {"workload": workload.get(candidate["id"], 0)} for candidate in candidates]
        chosen = choose_analyst(candidates, amount, allocation, data.mode, data.analyst_id)
        eligible_candidates = [candidate for candidate in candidates if choose_analyst(
            [candidate], amount, allocation, "ROUND_ROBIN") is not None]
        if not eligible_candidates:
            raise HTTPException(409, "No eligible Credit Analyst is configured for this branch and amount")
        if data.mode == "MANUAL" and chosen is None:
            raise HTTPException(422, "Choose an eligible Credit Analyst")
        if data.mode == "MANUAL" and not record.get("roles", set()).intersection(
            {"CREDIT", "CREDIT_MANAGER", "ADMIN", "SUPER_ADMIN"}
        ):
            raise HTTPException(403, "Only Credit Manager may allocate manually")
        if record["status"] == "Assigned" and not (data.reason and data.reason.strip()):
            raise HTTPException(422, "Reallocation requires a reason")
        stamp = now()
        tat_hours = policy_value(record, "tat_credit_hours", required=True)
        tat_hours = tat_hours.get("value", tat_hours) if isinstance(tat_hours, dict) else tat_hours
        try:
            due_at = add_working_hours(stamp, Decimal(str(tat_hours)), record["branch_id"])
        except (TypeError, ValueError) as exc:
            raise HTTPException(409, "Approved Credit TAT policy is invalid") from exc
        with database("los").begin() as connection:
            current = state_row(connection, application_id)
            if current.get("assigned_analyst_id"):
                connection.execute(assignments.update().where(assignments.c.application_id == application_id,
                    assignments.c.released_at.is_(None)).values(released_at=stamp))
            connection.execute(assignments.insert().values(application_id=application_id,
                analyst_id=chosen["id"], assigned_by=user, allocation_type=data.mode,
                reason=data.reason, workload_snapshot={"analyst_id": chosen["id"], "workload": chosen["workload"], "branch_id": record["branch_id"]},
                assigned_at=stamp))
            step_state = dict(current.get("step_state") or {})
            appraisal_step = cam_step_names(record)
            step_state.update({"Credit Allocation": "Completed", appraisal_step: "In Progress"})
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                assigned_analyst_id=chosen["id"], priority=data.priority, tat_started_at=stamp,
                tat_due_at=due_at, tat_paused_at=None, step_state=step_state, updated_at=stamp))
            history_row(connection, user, record, "CREDIT_ALLOCATED", to_step=appraisal_step,
                        status="Assigned", remarks=data.reason or "Credit analyst allocated",
                        details={"analyst_id": chosen["id"], "allocation_type": data.mode})
        audit(user, record, "CREDIT_ALLOCATED", new_value={"analyst_id": chosen["id"], "mode": data.mode},
              reason=data.reason, request=request)
        notify(chosen["id"], "CREDIT_CASE_ASSIGNED", variables={"application_number": record["application_number"]})
        return {"application_id": application_id, "analyst": chosen, "tat_due_at": due_at.isoformat()}

    @router.post("/cases/{application_id}/appraisal/draft")
    def save_appraisal_draft(application_id: int, data: AppraisalDraftInput, request: Request,
                             user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        values = dict(data.values or {})
        tab = data.tab_code

        existing_draft = None
        if tab == "eligibility":
            with database("los").connect() as connection:
                existing_draft = connection.execute(select(appraisal_drafts).where(
                    appraisal_drafts.c.application_id == application_id)).mappings().one_or_none()
        saved_preview = (((existing_draft["payload"] or {}).get("eligibility") or {}).get("preview")
                         if existing_draft else None)
        source_sections = read_sections(application_id)
        financial = source_sections.get("employment_income") or source_sections.get("financial", {})
        declared = {
            "monthly_salary": financial.get("net_salary") or financial.get("monthly_salary"),
            "other_income": financial.get("other_income", 0),
            "declared_obligations": financial.get("existing_emis", financial.get("existing_obligations", 0)),
            "employment_type": financial.get("employer_type") or financial.get("employment_type"),
            "months_with_current_employer": financial.get("employment_months"),
        }
        try:
            validate_cam_tab(tab, values, declared=declared, saved_policy_preview=saved_preview)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

        with database("los").begin() as connection:
            existing = connection.execute(select(appraisal_drafts).where(
                appraisal_drafts.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            payload = dict(existing["payload"] or {}) if existing else {}
            payload[tab] = values
            completed = list(existing["completed_tabs"] or []) if existing else []
            order = ["applicant", "income", "bureau", "bank_analysis", "eligibility", "proposed_terms", "risks"]
            tab_index = order.index(tab)
            # Editing a completed section invalidates every later section so
            # derived FOIR, eligibility, fees and proposal values are reviewed again.
            completed = [code for code in completed if order.index(code) < tab_index]
            for later in order[tab_index + 1:]:
                payload.pop(later, None)
            if tab == "proposed_terms":
                # Proposed EMI is part of FOIR; changing any term invalidates
                # the prior policy preview even though Eligibility is an earlier tab.
                completed = [code for code in completed if code != "eligibility"]
                payload.pop("eligibility", None)
            completed.append(tab)
            if existing:
                connection.execute(appraisal_drafts.update().where(
                    appraisal_drafts.c.application_id == application_id).values(
                        payload=payload, completed_tabs=completed, updated_by=user, updated_at=now()))
            else:
                connection.execute(appraisal_drafts.insert().values(application_id=application_id,
                    payload=payload, completed_tabs=completed, updated_by=user, updated_at=now()))
        audit(user, record, "CAM_TAB_SAVED", new_value={"tab": tab, "completed_tabs": completed},
              request=request)
        return {"payload": payload, "completed_tabs": completed,
            "readiness": evaluate_cam_readiness(payload, completed, declared=declared)}

    @router.post("/cases/{application_id}/appraisal/eligibility-preview")
    def preview_appraisal_eligibility(application_id: int, data: EligibilityPreviewInput,
                                      request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        source = read_sections(application_id)
        financial = data.assessed_values
        income = Decimal(str(financial.get("monthly_salary", 0))) + Decimal(str(financial.get("other_income", 0)))
        obligations = Decimal(str(financial.get("declared_obligations", 0)))
        bank = data.manual_bank_summary or {}
        obligations += Decimal(str(bank.get("emi_debits", 0) or 0))
        bureau_source = source.get("bureau", {}).get("summary") or source.get("bureau", {})
        bureau = analyze_bureau(data.bureau_summary or bureau_source, "MOCK")
        obligations += sum((Decimal(str(row.get("emi", 0))) for row in bureau.get("active_loans", []) if isinstance(row, dict)), Decimal("0"))
        proposal = data.proposal or {}
        try:
            if proposal.get("amount") and proposal.get("annual_rate_pct") and proposal.get("tenure_months"):
                preview_schedule = calculate_schedule(Decimal(str(proposal["amount"])), Decimal(str(proposal["annual_rate_pct"])),
                    int(proposal["tenure_months"]), application={"id": application_id, "application_id": application_id,
                    "product_code": record["product_code"], "sub_product_code": record["sub_product_code"] or "STANDARD",
                    "requested_amount": str(proposal["amount"]), "sanctioned_amount": str(proposal["amount"]),
                    "annual_interest_rate": str(proposal["annual_rate_pct"]), "tenure_months": int(proposal["tenure_months"])}, actor_id=user)
                obligations += Decimal(str(preview_schedule["emi"]))
        except (LookupError, ValueError, InvalidOperation):
            raise HTTPException(409, "Proposed EMI could not be calculated from approved product settings")
        foir = calculate_foir(income, obligations)
        eligibility = check_eligibility({
            "id": application_id, "application_id": application_id,
            "product_code": record["product_code"],
            "sub_product_code": record["sub_product_code"] or "STANDARD",
            "requested_amount": str(proposal.get("amount") or record["requested_amount"]),
            "tenure_months": proposal.get("tenure_months") or record["tenure_months"],
            "date_of_birth": source.get("borrower", {}).get("date_of_birth"),
            "employment_type": financial.get("employment_type"),
            "months_with_current_employer": financial.get("months_with_current_employer"),
            "foir_pct": str(foir) if foir is not None else None,
            "bureau_score": bureau.get("score"),
        }, actor_id=user)
        if eligibility.get("is_draft"):
            raise HTTPException(409, "Eligibility cannot be checked until product policies are approved")
        with database("los").begin() as connection:
            draft = connection.execute(select(appraisal_drafts).where(
                appraisal_drafts.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            payload = dict(draft["payload"] or {}) if draft else {}
            payload["eligibility"] = {"preview": eligibility, "deviations": []}
            completed = list(draft["completed_tabs"] or []) if draft else []
            if draft:
                connection.execute(appraisal_drafts.update().where(
                    appraisal_drafts.c.application_id == application_id).values(
                        payload=payload, updated_by=user, updated_at=now()))
            else:
                connection.execute(appraisal_drafts.insert().values(application_id=application_id,
                    payload=payload, completed_tabs=completed, updated_by=user, updated_at=now()))
        audit(user, record, "CAM_ELIGIBILITY_PREVIEWED", new_value={"rule_count": len(eligibility.get("rules", [])),
            "failed_rule_count": sum(1 for rule in eligibility.get("rules", []) if not rule.get("passed"))},
            request=request)
        return {"foir_pct": str(foir) if foir is not None else None, **eligibility}

    @router.post("/cases/{application_id}/appraisal/terms-preview")
    def preview_appraisal_terms(application_id: int, data: TermsPreviewInput,
                                request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        product = record["product"]
        if data.amount < Decimal(str(product.get("amount_min") or 0)) or data.amount > Decimal(str(product.get("amount_max") or data.amount)):
            raise HTTPException(422, "Proposed loan amount is outside approved product limits")
        if data.tenure_months < int(product.get("tenure_min") or 1) or data.tenure_months > int(product.get("tenure_max") or data.tenure_months):
            raise HTTPException(422, "Proposed tenure is outside approved product limits")
        rate_min = Decimal(str(product.get("rate_min_pa") or 0))
        rate_max = Decimal(str(product.get("rate_max_pa") or 0))
        if data.annual_rate_pct <= 0 or (rate_min and data.annual_rate_pct < rate_min) or (rate_max and data.annual_rate_pct > rate_max):
            raise HTTPException(422, "Proposed annual rate is outside approved product limits")
        application = {"id": application_id, "application_id": application_id,
            "product_code": record["product_code"], "sub_product_code": record["sub_product_code"] or "STANDARD",
            "requested_amount": str(data.amount), "sanctioned_amount": str(data.amount),
            "annual_interest_rate": str(data.annual_rate_pct), "tenure_months": data.tenure_months,
            "repayment_type": product.get("configuration", {}).get("repayment_type") or "EMI"}
        try:
            fees = calculate_fee_breakup(application)
            schedule = calculate_schedule(data.amount, data.annual_rate_pct, data.tenure_months,
                application=application, actor_id=user)
        except (LookupError, ValueError) as exc:
            raise HTTPException(409, f"Terms could not be calculated from approved product settings: {exc}") from exc
        if fees.get("is_draft") or schedule.get("is_draft"):
            raise HTTPException(409, "Terms require approved product and fee settings")
        audit(user, record, "CAM_TERMS_PREVIEWED", new_value={"product_code": record["product_code"],
            "amount": str(data.amount), "tenure_months": data.tenure_months}, request=request)
        return {"emi": schedule["emi"], "apr_pct": schedule.get("apr_pct"), "fees": fees,
                "policy_versions": schedule.get("policy_versions") or fees.get("policy_versions")}

    @router.post("/cases/{application_id}/appraisal")
    def save_appraisal(application_id: int, data: AppraisalInput, request: Request,
                       user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        config = credit_config(record)
        with database("los").connect() as connection:
            saved_draft = connection.execute(select(appraisal_drafts).where(
                appraisal_drafts.c.application_id == application_id)).mappings().one_or_none()
        required_tabs = {"applicant", "income", "bureau", "bank_analysis", "eligibility", "proposed_terms", "risks"}
        if not saved_draft or not required_tabs.issubset(set(saved_draft["completed_tabs"] or [])):
            raise HTTPException(409, "Complete all seven CAM tabs before submitting")
        draft_payload = dict(saved_draft["payload"] or {})
        # Submission consumes the validated saved tabs. Caller fields cannot
        # replace a value after its checklist tab has been completed.
        data.assessed_values = dict((draft_payload.get("income") or {}).get("assessed_values") or {})
        data.adjustment_reason = (draft_payload.get("income") or {}).get("adjustment_reason")
        data.manual_bank_summary = dict(draft_payload.get("bank_analysis") or {})
        saved_bureau = dict(draft_payload.get("bureau") or {})
        if saved_bureau.get("source") == "MANUAL":
            data.bureau_summary = saved_bureau
        data.proposal = dict((draft_payload.get("proposed_terms") or {}).get("terms") or {})
        saved_risks = draft_payload.get("risks") or {}
        data.risks = [item.strip() for item in str(saved_risks.get("risks") or "").splitlines() if item.strip()]
        data.mitigants = [item.strip() for item in str(saved_risks.get("mitigants") or "").splitlines() if item.strip()]
        data.strengths = [item.strip() for item in str(saved_risks.get("strengths") or "").splitlines() if item.strip()]
        data.comments = [str((draft_payload.get("applicant") or {}).get("analyst_remarks") or "")]
        failed_eligibility = [rule for rule in (draft_payload.get("eligibility", {}).get("preview", {}).get("rules") or [])
                              if not rule.get("passed")]
        draft_deviations = {item.get("rule_code"): item for item in
                            draft_payload.get("eligibility", {}).get("deviations", [])}
        if any(rule.get("rule_code") not in draft_deviations for rule in failed_eligibility):
            raise HTTPException(422, "Every failed eligibility rule needs a reason and mitigant")
        source = read_sections(application_id)
        financial = source.get("employment_income", source.get("financial", {}))
        declared = {
            "monthly_salary": financial.get("net_salary") or financial.get("monthly_salary"),
            "other_income": financial.get("other_income", 0),
            "declared_obligations": financial.get("existing_emis", financial.get("existing_obligations", 0)),
            "employment_type": financial.get("employer_type") or financial.get("employment_type"),
            "months_with_current_employer": financial.get("employment_months"),
        }
        def numeric(value):
            if value in (None, ""):
                return Decimal("0")
            try:
                parsed = Decimal(str(value))
            except InvalidOperation as exc:
                raise HTTPException(422, "Income and obligation values must be numeric") from exc
            if parsed < 0:
                raise HTTPException(422, "Income and obligation values cannot be negative")
            return parsed

        assessed_comparable = {
            "monthly_salary": numeric(data.assessed_values.get("monthly_salary")),
            "other_income": numeric(data.assessed_values.get("other_income")),
            "declared_obligations": numeric(data.assessed_values.get("declared_obligations")),
            "employment_type": data.assessed_values.get("employment_type"),
            "months_with_current_employer": data.assessed_values.get("months_with_current_employer"),
        }
        declared_comparable = {
            "monthly_salary": numeric(declared.get("monthly_salary")),
            "other_income": numeric(declared.get("other_income")),
            "declared_obligations": numeric(declared.get("declared_obligations")),
            "employment_type": declared.get("employment_type"),
            "months_with_current_employer": declared.get("months_with_current_employer"),
        }
        if assessed_comparable != declared_comparable and not (data.adjustment_reason and data.adjustment_reason.strip()):
            raise HTTPException(422, "Enter a reason for changing declared income or obligation values")
        try:
            bank = analyze_bank_statement(data.bank_statement, config.get("bank_analysis_mode", "MOCK"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        manual_bank = data.manual_bank_summary or {}
        if manual_bank:
            try:
                bank["average_balance"] = str(Decimal(str(manual_bank["average_balance"])))
                bank["salary_credit_count"] = int(manual_bank["salary_credit_count"])
                bank["salary_credit_average"] = str(Decimal(str(manual_bank["salary_credit_average"])))
                bank["salary_credit_months"] = bank["salary_credit_count"]
                bank["bounce_count"] = int(manual_bank["bounce_count"])
                bank["emi_ecs_total"] = str(Decimal(str(manual_bank["emi_debits"])))
            except (KeyError, InvalidOperation, TypeError, ValueError) as exc:
                raise HTTPException(422, "Bank analysis tab values are incomplete or invalid") from exc
            if Decimal(bank["average_balance"]) < 0 or Decimal(bank["salary_credit_average"]) < 0 or Decimal(bank["emi_ecs_total"]) < 0 or bank["salary_credit_count"] < 0 or bank["bounce_count"] < 0:
                raise HTTPException(422, "Bank analysis values cannot be negative")
            bank["analysis_source"] = "Credit Analyst"
        bureau = analyze_bureau(data.bureau_summary or source.get("bureau", {}).get("summary") or source.get("bureau", {}), "MOCK")
        if data.bureau_summary.get("source") == "MANUAL":
            try:
                score = int(data.bureau_summary.get("score"))
                active_count = int(data.bureau_summary.get("active_loan_count"))
                overdue = Decimal(str(data.bureau_summary.get("overdue_amount")))
                report_date = datetime.strptime(str(data.bureau_summary.get("report_date")), "%Y-%m-%d").date()
            except (TypeError, ValueError, InvalidOperation) as exc:
                raise HTTPException(422, "Manual bureau score, loan count, overdue amount and report date are required") from exc
            if not 300 <= score <= 900 or not 0 <= active_count <= 50 or overdue < 0 or report_date > now().date():
                raise HTTPException(422, "Manual bureau values are outside the allowed range")
            bureau.update(score=score, active_loans=[{} for _ in range(active_count)],
                active_loan_count=active_count, overdue_amount=str(overdue), report_date=report_date.isoformat(),
                active_loan_details=data.bureau_summary.get("active_loan_details"), source="Entered manually")
        income = Decimal(str(data.assessed_values.get("monthly_salary", 0))) + Decimal(str(data.assessed_values.get("other_income", 0)))
        obligations = Decimal(str(data.assessed_values.get("declared_obligations", 0)))
        obligations += Decimal(bank.get("emi_ecs_total") or 0)
        foir = calculate_foir(income, obligations)
        existing_loans = bureau.get("active_loans") or []
        bureau_obligations = sum((Decimal(str(row.get("emi", 0))) for row in existing_loans if isinstance(row, dict)), Decimal("0"))
        obligations += bureau_obligations
        foir = calculate_foir(income, obligations)
        proposal = dict(data.proposal)
        try:
            proposed_amount = Decimal(str(proposal.get("amount")))
            proposed_rate = Decimal(str(proposal.get("annual_rate_pct")))
            proposed_tenure = int(proposal.get("tenure_months"))
        except (InvalidOperation, TypeError, ValueError):
            raise HTTPException(422, "Enter valid proposed amount, annual rate and tenure")
        product = record["product"]
        if proposed_amount < Decimal(str(product.get("amount_min") or 0)) or proposed_amount > Decimal(str(product.get("amount_max") or proposed_amount)):
            raise HTTPException(422, "Proposed amount is outside approved product limits")
        if proposed_tenure < int(product.get("tenure_min") or 1) or proposed_tenure > int(product.get("tenure_max") or proposed_tenure):
            raise HTTPException(422, "Proposed tenure is outside approved product limits")
        product_rate_min = Decimal(str(product.get("configuration", {}).get("rate_min_pa", product.get("rate_min_pa") or 0)))
        product_rate_max = Decimal(str(product.get("configuration", {}).get("rate_max_pa", product.get("rate_max_pa") or 0)))
        if product_rate_max and (proposed_rate < product_rate_min or proposed_rate > product_rate_max):
            raise HTTPException(422, "Proposed rate is outside the approved product range")
        try:
            proposed_schedule = calculate_schedule(proposed_amount, proposed_rate, proposed_tenure,
                application={"id": application_id, "application_id": application_id,
                    "product_code": record["product_code"], "sub_product_code": record["sub_product_code"] or "STANDARD",
                    "requested_amount": str(proposed_amount), "sanctioned_amount": str(proposed_amount),
                    "annual_interest_rate": str(proposed_rate), "tenure_months": proposed_tenure}, actor_id=user)
            obligations += Decimal(str(proposed_schedule["emi"]))
            foir = calculate_foir(income, obligations)
        except (LookupError, ValueError, InvalidOperation) as exc:
            raise HTTPException(409, "Proposed EMI could not be calculated from approved product settings") from exc
        quote_application = {"id": application_id, "application_id": application_id,
            "product_code": record["product_code"], "sub_product_code": record["sub_product_code"] or "STANDARD",
            "requested_amount": str(proposed_amount), "sanctioned_amount": str(proposed_amount),
            "annual_interest_rate": str(proposed_rate), "tenure_months": proposed_tenure,
            "repayment_type": product.get("configuration", {}).get("repayment_type") or "EMI"}
        try:
            recomputed_fees = calculate_fee_breakup(quote_application)
        except (LookupError, ValueError) as exc:
            raise HTTPException(409, "CAM fee breakup could not be recalculated from approved settings") from exc
        if recomputed_fees.get("is_draft") or proposed_schedule.get("is_draft"):
            raise HTTPException(409, "CAM terms require approved product and fee settings")
        server_quote = {"emi": proposed_schedule["emi"], "apr_pct": proposed_schedule.get("apr_pct"),
            "fees": recomputed_fees, "policy_versions": proposed_schedule.get("policy_versions") or recomputed_fees.get("policy_versions")}
        submitted_quote = (draft_payload.get("proposed_terms") or {}).get("quote") or {}
        try:
            quote_matches = (Decimal(str(submitted_quote.get("emi"))) == Decimal(str(server_quote["emi"])) and
                Decimal(str((submitted_quote.get("fees") or {}).get("net_disbursal"))) == Decimal(str(recomputed_fees.get("net_disbursal"))) and
                Decimal(str((submitted_quote.get("fees") or {}).get("total_fees"))) == Decimal(str(recomputed_fees.get("total_fees"))))
        except (InvalidOperation, TypeError, ValueError):
            quote_matches = False
        if not quote_matches:
            raise HTTPException(422, "Refresh the fee quote for the saved proposed terms before submitting")
        draft_payload.setdefault("proposed_terms", {})["quote"] = server_quote
        configured_bands = policy_value(record, config.get("rate_bands_policy_key", "credit_rate_bands"))
        if isinstance(configured_bands, dict) and "value" in configured_bands:
            configured_bands = configured_bands["value"]
        if configured_bands is None:
            configured_bands = product.get("configuration", {}).get("credit_rate_bands")
        if not configured_bands:
            raise HTTPException(409, "Approved score and amount based credit rate bands are required")
        selected_band = resolve_pricing_band(configured_bands, bureau.get("score"), proposed_amount)
        if not selected_band:
            raise HTTPException(409, "No approved credit rate band matches the bureau score and proposed amount")
        band_min = Decimal(str(selected_band.get("rate_min_pa", selected_band["annual_rate_pct"])))
        band_max = Decimal(str(selected_band.get("rate_max_pa", selected_band["annual_rate_pct"])))
        pricing_override = proposed_rate < band_min or proposed_rate > band_max
        if pricing_override and not any(row.rule_code == "RATE_BAND" for row in data.deviations):
            raise HTTPException(422, "An interest-rate override requires a RATE_BAND deviation with reason and mitigant")
        application_policy_input = {
            "id": application_id, "application_id": application_id, "product_code": record["product_code"],
            "sub_product_code": record["sub_product_code"] or "STANDARD",
            "requested_amount": str(proposed_amount), "tenure_months": proposed_tenure,
            "date_of_birth": source.get("borrower", {}).get("date_of_birth"),
            "employment_type": data.assessed_values.get("employment_type"),
            "months_with_current_employer": data.assessed_values.get("months_with_current_employer"),
            "foir_pct": str(foir) if foir is not None else None,
            "bureau_score": bureau.get("score"),
        }
        try:
            eligibility = check_eligibility(application_policy_input, actor_id=user)
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        if eligibility.get("is_draft"):
            raise HTTPException(409, "Credit appraisal requires approved product and policy values")
        if product_rate_min:
            max_eligible = maximum_eligible_amount(income, obligations,
                policy_value(record, "foir_max_pct", required=True), proposed_rate,
                proposed_tenure, product.get("amount_min"), product.get("amount_max"))
        else:
            raise HTTPException(409, "Approved product interest range is required")
        failed_rules = [row for row in eligibility.get("rules", []) if not row.get("passed")]
        deviation_inputs = {row.rule_code: row for row in data.deviations}
        matrix = policy_value(record, config.get("deviation_matrix_policy_key", "credit_deviation_approval_matrix"), required=bool(failed_rules or data.deviations))
        if isinstance(matrix, dict) and "value" in matrix: matrix = matrix["value"]
        pending_deviations = []
        for rule in failed_rules:
            requested = deviation_inputs.get(rule["rule_code"])
            if requested is None:
                raise HTTPException(422, {"message": "Every failed policy rule needs a deviation reason and mitigant",
                                          "failed_rules": failed_rules})
            reason = get_reason_code(requested.reason_code, "DEVIATION", "Credit")
            if not reason:
                raise HTTPException(422, f"Select an active reason code for {rule['rule_code']}")
            route = deviation_authority(matrix, requested.deviation_type, proposed_amount,
                                        len(data.deviations))
            if not route:
                raise HTTPException(409, "Approved deviation matrix does not route this deviation")
            pending_deviations.append((rule, requested, reason, route))
        for code, requested in deviation_inputs.items():
            if code not in {row["rule_code"] for row in failed_rules}:
                reason = get_reason_code(requested.reason_code, "DEVIATION", "Credit")
                if not reason:
                    raise HTTPException(422, f"Select an active reason code for {code}")
                route = deviation_authority(matrix, requested.deviation_type, proposed_amount, len(data.deviations))
                if not route:
                    raise HTTPException(409, "Approved deviation matrix does not route the requested override")
                pending_deviations.append(({"rule_code": code, "actual_value": requested.actual_value,
                    "threshold": requested.policy_value}, requested, reason, route))

        timestamp = now()
        with database("los").begin() as connection:
            latest = latest_appraisal(connection, application_id)
            version = (latest["version"] if latest else 0) + 1
            original_values = declared | {"bureau_obligations": str(bureau_obligations),
                                          "bank_emi_ecs": bank.get("emi_ecs_total")}
            assessed = dict(data.assessed_values) | {"monthly_income": str(income),
                "monthly_obligations": str(obligations), "foir_pct": str(foir) if foir is not None else None,
                "adjustment_reason": data.adjustment_reason}
            borrower_profile = dict(source.get("borrower", {}))
            for sensitive_key in ("aadhaar", "aadhaar_number", "aadhaar_no", "uid", "uid_number"):
                raw = str(borrower_profile.pop(sensitive_key, "") or "")
                digits = "".join(character for character in raw if character.isdigit())
                if digits:
                    borrower_profile["aadhaar_last4"] = "XXXX-XXXX-" + digits[-4:]
            memo = {"applicant_profile": borrower_profile, "income": assessed,
                "obligations": {"declared": data.assessed_values.get("declared_obligations"),
                    "bank_emi_ecs": bank.get("emi_ecs_total"), "bureau": str(bureau_obligations), "assessed_total": str(obligations)},
                "bureau": bureau, "bank_analysis": bank, "eligibility": eligibility,
                "applicant_remarks": (draft_payload.get("applicant") or {}).get("analyst_remarks", ""),
                "risks": data.risks, "mitigants": data.mitigants, "strengths": data.strengths,
                "product_name": record.get("product_name"), "application_number": record["application_number"],
                "recommendation": proposal,
                "reopen_reason": draft_payload.get("_reopen_reason"),
                "terms_quote": (draft_payload.get("proposed_terms") or {}).get("quote", {}),
                "analyst_bank_summary": draft_payload.get("bank_analysis", {})}
            credit_actors = branch_employees_by_roles(user, record["branch_id"], {"CREDIT_ANALYST", "CREDIT_MANAGER"})
            analyst = next((person for person in credit_actors if int(person.get("id", 0)) == int(user)), {})
            memo["analyst_name"] = analyst.get("full_name") or analyst.get("employee_code") or f"Employee {user}"
            memo["submitted_at"] = timestamp.isoformat()
            memo["employer_name"] = financial.get("employer_name") or financial.get("employer")
            memo["employment_since"] = financial.get("employment_since") or financial.get("employed_since")
            pdf_lines = [
                "AYODHYA FINANCE - CREDIT APPRAISAL MEMO",
                "Application: " + record["application_number"],
                "Version: " + str(version),
                "Reopened reason: " + str(memo.get("reopen_reason") or "First submission"),
                "Prepared by: " + str(memo["analyst_name"]),
                "Prepared at: " + str(memo["submitted_at"]),
                "Product: " + str(record.get("product_name") or record["product_code"]),
                "Applicant: " + str(memo["applicant_profile"].get("full_name") or ""),
                "Employer: " + str(memo["employer_name"] or "Not recorded"),
                "Employed since: " + str(memo["employment_since"] or "Not recorded"),
                "Analyst remarks: " + str(memo["applicant_remarks"]),
                "Monthly income: " + str(income),
                "Monthly obligations: " + str(obligations),
                "FOIR (%): " + str(foir),
                "Bureau score: " + str(bureau.get("score")),
                "Average bank balance: " + str(bank.get("average_balance")),
                "Salary credit count: " + str(bank.get("salary_credit_count", bank.get("salary_credit_months"))),
                "Average salary credit: " + str(bank.get("salary_credit_average")),
                "Monthly EMI debits: " + str(bank.get("emi_ecs_total")),
                "Bank bounces: " + str(bank.get("bounce_count")),
                "Proposed amount: " + str(proposed_amount),
                "Proposed tenure (months): " + str(proposed_tenure),
                "Proposed annual rate (%): " + str(proposed_rate),
                "Monthly EMI: " + str(memo["terms_quote"].get("emi")),
                "Net disbursal: " + str((memo["terms_quote"].get("fees") or {}).get("net_disbursal")),
                "Total fees: " + str((memo["terms_quote"].get("fees") or {}).get("total_fees")),
                "Risks: " + "; ".join(data.risks),
                "Mitigants: " + "; ".join(data.mitigants),
                "Strengths: " + "; ".join(data.strengths),
                "Eligibility: " + ("Pass" if eligibility.get("eligible") else "Refer / deviations recorded"),
            ]
            pdf_lines.extend([
                "Residence: " + str(borrower_profile.get("residential_address") or borrower_profile.get("address") or "Not recorded"),
                "Declared monthly salary: " + str(declared.get("monthly_salary")),
                "Assessed monthly salary: " + str(data.assessed_values.get("monthly_salary")),
                "Declared other income: " + str(declared.get("other_income")),
                "Assessed other income: " + str(data.assessed_values.get("other_income")),
                "Declared obligations: " + str(declared.get("declared_obligations")),
                "Assessed obligations: " + str(data.assessed_values.get("declared_obligations")),
                "Income assessment reason: " + str(data.adjustment_reason or "No change"),
                "Bank analysis: average balance " + str(bank.get("average_balance")) +
                    ", salary credits " + str(bank.get("salary_credit_months")) +
                    " months, bounces " + str(bank.get("bounce_count")),
            ])
            for rule in eligibility.get("rules", []):
                pdf_lines.append("Policy " + str(rule.get("rule_code")) + ": actual " +
                    str(rule.get("actual_value")) + " vs " + str(rule.get("threshold")) +
                    " · " + ("PASS" if rule.get("passed") else "FAIL"))
            for charge in memo["terms_quote"].get("fees", {}).get("charges", []):
                pdf_lines.append("Fee " + str(charge.get("name") or charge.get("charge_code")) +
                    ": " + str(charge.get("total", charge.get("amount"))))
            memo_pdf = _minimal_pdf(pdf_lines)
            memo_pdf_sha256 = hashlib.sha256(memo_pdf).hexdigest()
            result = connection.execute(appraisals.insert().values(application_id=application_id, version=version,
                original_values=original_values, assessed_values=assessed, bank_analysis=bank,
                bureau_summary=bureau, eligibility=eligibility,
                recommendation={**proposal, "maximum_eligible_amount": str(max_eligible),
                    "pricing_band": selected_band},
                credit_memo=memo, comments=data.comments, status="SUBMITTED", created_by=user,
                created_at=timestamp, memo_pdf=memo_pdf, memo_pdf_sha256=memo_pdf_sha256))
            appraisal_id = result.inserted_primary_key[0]
            for rule, requested, reason, route in pending_deviations:
                connection.execute(deviations.insert().values(application_id=application_id,
                    appraisal_id=appraisal_id, rule_code=rule.get("rule_code"),
                    deviation_type=requested.deviation_type, actual_value=rule.get("actual_value"),
                    policy_value=rule.get("threshold"), reason_code=reason["code"], mitigant=requested.mitigant,
                    approver_role=route["role"], status="PENDING", maker_id=user,
                    created_at=timestamp, updated_at=timestamp))
            current_state = state_row(connection, application_id)
            step_state = dict(current_state.get("step_state") or {})
            cam_step = record["sub_stage"]
            step_state[cam_step] = "Completed"
            step_state["CAM (Credit Appraisal Memo)"] = "Completed"
            step_state["Deviations"] = "In Progress" if pending_deviations else "Completed"
            step_state["Recommendation"] = "Pending" if pending_deviations else "In Progress"
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                step_state=step_state, updated_at=timestamp))
            next_step = "Deviations" if pending_deviations else "Recommendation"
            connection.execute(summary.update().where(summary.c.application_id == application_id).values(
                sub_stage=next_step, status="Pending Review"))
            history_row(connection, user, record, "CREDIT_APPRAISAL_SAVED", to_step=next_step,
                status="Pending Review", remarks="Credit appraisal submitted",
                details={"appraisal_id": appraisal_id, "version": version,
                         "eligibility": eligibility, "deviation_count": len(pending_deviations)})
        audit(user, record, "CREDIT_APPRAISAL_SAVED", new_value={"appraisal_version": version,
            "eligibility": eligibility, "maximum_eligible_amount": str(max_eligible)}, request=request)
        for entry in pending_deviations:
            notify(user, "CREDIT_DEVIATION_ROUTED", variables={"application_number": record["application_number"],
                "rule_code": entry[0].get("rule_code"), "approver_role": entry[3]["role"]})
        return {"appraisal_id": appraisal_id, "version": version, "eligibility": eligibility,
                "maximum_eligible_amount": str(max_eligible), "deviation_count": len(pending_deviations),
                "next_step": next_step,
                "memo_pdf_url": f"/api/los/credit/cases/{application_id}/memo.pdf",
                "memo_pdf_sha256": memo_pdf_sha256}

    @router.post("/cases/{application_id}/appraisal/reopen")
    def reopen_appraisal(application_id: int, data: ReopenAppraisalInput, request: Request,
                         user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT_MANAGER"}, write=True)
        stage_guard(record, "Credit")
        if record["sub_stage"] not in {"Deviations", "Recommendation"}:
            raise HTTPException(409, "CAM can only be reopened before a Credit decision")
        with database("los").begin() as connection:
            latest = latest_appraisal(connection, application_id)
            current_state = state_row(connection, application_id)
            prior_decisions = connection.execute(select(func.count()).select_from(decisions).where(
                decisions.c.application_id == application_id)).scalar_one()
            if not latest or latest.get("status") != "SUBMITTED":
                raise HTTPException(409, "There is no submitted CAM to reopen")
            if int(latest.get("created_by") or 0) == int(user):
                raise HTTPException(403, "The CAM submitter cannot approve its reopening")
            if prior_decisions:
                raise HTTPException(409, "CAM cannot be reopened after a Credit decision has been recorded")
            draft = connection.execute(select(appraisal_drafts).where(
                appraisal_drafts.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            payload = dict(draft["payload"] or {}) if draft else {}
            payload["_reopen_reason"] = data.reason.strip()
            if draft:
                connection.execute(appraisal_drafts.update().where(
                    appraisal_drafts.c.application_id == application_id).values(
                        payload=payload, completed_tabs=[], updated_by=user, updated_at=now()))
            else:
                connection.execute(appraisal_drafts.insert().values(application_id=application_id,
                    payload=payload, completed_tabs=[], updated_by=user, updated_at=now()))
            # Unacted deviation rows from the prior submitted version are retained
            # for audit but marked superseded; the next CAM creates fresh rows.
            connection.execute(deviations.update().where(deviations.c.application_id == application_id,
                deviations.c.appraisal_id == latest["id"], deviations.c.status == "PENDING").values(
                    status="SUPERSEDED", updated_at=now()))
            cam_step = cam_step_names(record)
            step_state = dict(current_state.get("step_state") or {})
            step_state[cam_step] = "In Progress"
            step_state["Deviations"] = "Pending"
            step_state["Recommendation"] = "Pending"
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                step_state=step_state, updated_at=now()))
            connection.execute(summary.update().where(summary.c.application_id == application_id).values(
                sub_stage=cam_step, status="Assigned"))
            history_row(connection, user, record, "CREDIT_APPRAISAL_REOPENED", to_step=cam_step,
                status="In Progress", remarks=data.reason.strip(), details={"prior_version": latest["version"]})
        audit(user, record, "CREDIT_APPRAISAL_REOPENED", new_value={"prior_version": latest["version"]},
            reason=data.reason.strip(), request=request)
        return {"status": "REOPENED", "step": cam_step, "prior_version": latest["version"]}

    @router.post("/cases/{application_id}/deviations/{deviation_id}/decision")
    def decide_deviation(application_id: int, deviation_id: int, data: ReviewDecisionInput,
                         request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"}, write=True)
        stage_guard(record, "Credit", "Deviations")
        with database("los").begin() as connection:
            deviation = connection.execute(select(deviations).where(deviations.c.id == deviation_id,
                deviations.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            if not deviation:
                raise HTTPException(404, "Deviation not found")
            if deviation["maker_id"] == user:
                raise HTTPException(403, "Deviation maker and checker must be different employees")
            if not record["roles"].intersection({deviation["approver_role"], "ADMIN", "SUPER_ADMIN"}):
                raise HTTPException(403, "This deviation is routed to another approval role")
            if deviation["status"] != "PENDING":
                raise HTTPException(409, "Deviation has already been decided")
            reason = get_reason_code(data.reason_code, "DEVIATION", "Credit") if data.decision == "REJECT" else None
            if data.decision == "REJECT" and not reason:
                raise HTTPException(422, "Select an active reason code to reject the deviation")
            new_status = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "SEND_BACK": "SENT_BACK"}[data.decision]
            connection.execute(deviations.update().where(deviations.c.id == deviation_id).values(
                status=new_status, checker_id=user, checker_comment=data.comment, updated_at=now()))
            pending_count = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(deviations).where(
                deviations.c.application_id == application_id, deviations.c.status == "PENDING"))
            rejected_count = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(deviations).where(
                deviations.c.application_id == application_id, deviations.c.status.in_(["REJECTED", "SENT_BACK"])))
            current_state = state_row(connection, application_id)
            step_state = dict(current_state.get("step_state") or {})
            if not pending_count and not rejected_count:
                step_state["Deviations"] = "Completed"
                step_state["Recommendation"] = "In Progress"
                next_step = "Recommendation"
            else:
                next_step = "Deviations"
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                step_state=step_state, updated_at=now()))
            history_row(connection, user, record, "DEVIATION_" + data.decision,
                to_step=next_step, status="Pending Review", remarks=data.comment,
                details={"deviation_id": deviation_id, "decision": data.decision})
        audit(user, record, "DEVIATION_" + data.decision, old_value={"status": deviation["status"]},
            new_value={"status": new_status, "deviation_id": deviation_id}, reason=data.comment, request=request)
        return {"id": deviation_id, "status": new_status, "next_step": next_step}

    @router.post("/cases/{application_id}/recommendation")
    def submit_recommendation(application_id: int, data: RecommendationInput, request: Request,
                              user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT"}, write=True)
        stage_guard(record, "Credit", "Recommendation")
        with database("los").connect() as connection:
            appraisal = latest_appraisal(connection, application_id)
            state_info = connection.execute(select(state).where(state.c.application_id == application_id)).mappings().one_or_none()
            pending = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(deviations).where(
                deviations.c.application_id == application_id, deviations.c.status == "PENDING"))
            bad = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(deviations).where(
                deviations.c.application_id == application_id, deviations.c.status.in_(["REJECTED", "SENT_BACK"])))
        if not appraisal or not state_info or state_info["assigned_analyst_id"] != user:
            raise HTTPException(409, "An appraisal by the allocated analyst is required")
        if pending or bad:
            raise HTTPException(409, "All deviations must be approved before recommendation")
        if data.decision == "REJECT":
            reason = get_reason_code(data.reason_code, "CREDIT_REJECTION", "Credit")
            if not reason:
                raise HTTPException(422, "Select an active Credit rejection reason")
        if data.decision in {"SEND_BACK", "MORE_INFORMATION"}:
            config = credit_config(record)
            roles_allowed = config.get("query_target_roles") or []
            if not data.assigned_role or data.assigned_role not in roles_allowed:
                raise HTTPException(422, "Choose a query target role configured for this product")
            if not data.query_subject or not data.query_text:
                raise HTTPException(422, "Query subject and details are required")
        stamp = now()
        with database("los").begin() as connection:
            current_version = connection.scalar(select(decisions.c.version).where(
                decisions.c.application_id == application_id, decisions.c.decision_type == "RECOMMENDATION")
                .order_by(decisions.c.version.desc()).limit(1)) or 0
            decision_status = "PENDING_CHECKER" if data.decision == "REJECT" else "APPROVED"
            inserted = connection.execute(decisions.insert().values(application_id=application_id,
                decision_type="RECOMMENDATION", version=current_version + 1, decision=data.decision,
                payload={"remarks": data.remarks, "appraisal_id": appraisal["id"]}, status=decision_status,
                maker_id=user, reason_code=data.reason_code, created_at=stamp))
            decision_id = inserted.inserted_primary_key[0]
            current_state = state_row(connection, application_id)
            step_state = dict(current_state.get("step_state") or {})
            if data.decision == "APPROVE":
                step_state["Recommendation"] = "Completed"
                step_state["Credit Approval"] = "In Progress"
                history_row(connection, user, record, "CREDIT_RECOMMENDATION_APPROVED",
                    to_stage="Credit", to_step="Credit Approval", status="Awaiting Credit Approval",
                    remarks=data.remarks, details={"decision_id": decision_id})
                connection.execute(state.update().where(state.c.application_id == application_id).values(
                    step_state=step_state, tat_started_at=stamp, tat_paused_at=None, updated_at=stamp))
            elif data.decision in {"SEND_BACK", "MORE_INFORMATION"}:
                inserted_query = connection.execute(queries.insert().values(application_id=application_id,
                    subject=data.query_subject, query_text=data.query_text, raised_by=user,
                    assigned_role=data.assigned_role, status="OPEN", created_at=stamp, updated_at=stamp))
                query_id = inserted_query.inserted_primary_key[0]
                connection.execute(state.update().where(state.c.application_id == application_id).values(
                    tat_paused_at=stamp, updated_at=stamp))
                step_state["Recommendation"] = "Query Raised"
                connection.execute(state.update().where(state.c.application_id == application_id).values(step_state=step_state))
                history_row(connection, user, record, "CREDIT_QUERY_RAISED", status="Query Raised",
                    remarks=data.remarks, details={"query_id": query_id, "assigned_role": data.assigned_role})
            elif data.decision == "REJECT":
                history_row(connection, user, record, "CREDIT_REJECTION_PENDING_CHECKER", status="Pending Checker",
                    remarks=data.remarks, details={"decision_id": decision_id})
        audit(user, record, "CREDIT_RECOMMENDATION_SUBMITTED", new_value={"decision": data.decision,
            "decision_id": decision_id}, reason=data.remarks, request=request)
        return {"decision_id": decision_id, "decision": data.decision, "status": decision_status,
                "stage": "Credit"}

    @router.post("/cases/{application_id}/recommendation/{decision_id}/decision")
    def decide_recommendation(application_id: int, decision_id: int, data: ReviewDecisionInput,
                              request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"}, write=True)
        with database("los").begin() as connection:
            decision = connection.execute(select(decisions).where(decisions.c.id == decision_id,
                decisions.c.application_id == application_id, decisions.c.decision_type == "RECOMMENDATION")
                .with_for_update()).mappings().one_or_none()
            if not decision or decision["status"] != "PENDING_CHECKER":
                raise HTTPException(409, "Recommendation is not awaiting a checker")
            if decision["maker_id"] == user:
                raise HTTPException(403, "Recommendation maker and checker must be different employees")
            if data.decision not in {"APPROVE", "SEND_BACK"}:
                raise HTTPException(422, "Choose approve or send back for the rejection recommendation")
            stamp = now()
            status = "REJECTED" if data.decision == "APPROVE" else "SENT_BACK"
            connection.execute(decisions.update().where(decisions.c.id == decision_id).values(
                status=status, checker_id=user, checker_comment=data.comment,
                approved_at=stamp if status == "REJECTED" else None))
            if status == "REJECTED":
                reason = get_reason_code(decision["reason_code"], "CREDIT_REJECTION", "Credit")
                if not reason:
                    raise HTTPException(409, "The saved rejection reason is no longer active")
                history_row(connection, user, record, "CREDIT_REJECTED", status="Rejected",
                    remarks=data.comment, details={"decision_id": decision_id, "reason_code": reason["code"]})
            else:
                history_row(connection, user, record, "CREDIT_REJECTION_SENT_BACK",
                    to_step="Recommendation", status="Rework",
                    remarks=data.comment, details={"decision_id": decision_id})
        audit(user, record, "CREDIT_REJECTED" if status == "REJECTED" else "CREDIT_REJECTION_SENT_BACK",
            new_value={"decision_id": decision_id, "status": status}, reason=data.comment, request=request)
        return {"status": status}

    @router.post("/cases/{application_id}/queries/{query_id}/respond")
    def respond_query(application_id: int, query_id: int, data: CommentInput, request: Request,
                      user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        roles = record["roles"]
        with database("los").begin() as connection:
            query = connection.execute(select(queries).where(queries.c.id == query_id,
                queries.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            if not query or query["status"] != "OPEN":
                raise HTTPException(404, "Open Credit query not found")
            if not roles.intersection({query["assigned_role"], "ADMIN", "SUPER_ADMIN"}):
                raise HTTPException(403, "Query is assigned to another role")
            stamp = now()
            connection.execute(queries.update().where(queries.c.id == query_id).values(
                status="RESPONDED", response_text=data.comment, responded_by=user, updated_at=stamp))
            current_state = connection.execute(select(state).where(state.c.application_id == application_id)
                .with_for_update()).mappings().one()
            paused_at = current_state["tat_paused_at"]
            due = current_state["tat_due_at"]
            if paused_at and due:
                due = due + (stamp - paused_at)
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                tat_paused_at=None, tat_due_at=due, updated_at=stamp))
            step_state = dict(current_state["step_state"] or {})
            step_state["Recommendation"] = "In Progress"
            connection.execute(state.update().where(state.c.application_id == application_id).values(step_state=step_state))
            history_row(connection, user, record, "CREDIT_QUERY_RESPONDED", to_step="Recommendation",
                status="Pending Review", remarks=data.comment, details={"query_id": query_id})
        audit(user, record, "CREDIT_QUERY_RESPONDED", new_value={"query_id": query_id}, reason=data.comment, request=request)
        return {"status": "RESPONDED", "tat_due_at": due.isoformat() if due else None}

    @router.get("/cases/{application_id}/memo.pdf")
    def credit_memo_pdf(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        authorize(user, record["branch_id"], {"CREDIT", "CREDIT_ANALYST", "PRESANCTION", "ADMIN", "SUPER_ADMIN"})
        with database("los").connect() as connection:
            appraisal = latest_appraisal(connection, application_id)
        if not appraisal:
            raise HTTPException(404, "Credit memo has not been prepared")
        body = appraisal.get("memo_pdf")
        if not body:
            # Previously submitted appraisal versions remain downloadable while
            # newer versions use the stored immutable PDF bytes.
            body = _minimal_pdf([record["application_number"],
                "Credit memo version " + str(appraisal["version"]),
                json.dumps(appraisal["credit_memo"], ensure_ascii=False, default=str)])
        return Response(body, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{record["application_number"]}-credit-memo-v{appraisal["version"]}.pdf"',
            **({"X-Content-SHA256": appraisal["memo_pdf_sha256"]} if appraisal.get("memo_pdf_sha256") else {})})

    @router.post("/cases/{application_id}/appraisal/comments")
    def add_appraisal_comment(application_id: int, data: CommentInput, request: Request,
                              user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT"}, write=True)
        with database("los").begin() as connection:
            appraisal = latest_appraisal(connection, application_id)
            if not appraisal:
                raise HTTPException(409, "Prepare an appraisal before adding comments")
            comments = list(appraisal.get("comments") or [])
            comments.append({"comment": data.comment, "actor_id": user, "created_at": now().isoformat()})
            connection.execute(appraisals.update().where(appraisals.c.id == appraisal["id"]).values(comments=comments))
            history_row(connection, user, record, "CREDIT_MEMO_COMMENTED", remarks=data.comment,
                details={"appraisal_version": appraisal["version"]})
        audit(user, record, "CREDIT_MEMO_COMMENTED", new_value={"comment": data.comment}, request=request)
        return {"comments": comments}

    @router.get("/cases/{application_id}/conditions/templates")
    def condition_templates(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        settings = credit_config(record)
        return {"items": list_workflow_templates(settings.get("condition_template_type", "CREDIT_CONDITION"), record["product_code"])}

    @router.post("/cases/{application_id}/conditions")
    def save_conditions(application_id: int, data: ConditionsInput, request: Request,
                        user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"PRESANCTION"}, write=True)
        stage_guard(record, "Pre-Sanction", "Conditions Review")
        if not data.items:
            raise HTTPException(422, "Add at least one sanction or pre-disbursal condition")
        settings = credit_config(record)
        configured_templates = list_workflow_templates(settings.get("condition_template_type", "CREDIT_CONDITION"), record["product_code"])
        templates_by_code = {row["code"]: row for row in configured_templates}
        normalized = []
        for item in data.items:
            template = templates_by_code.get(item.get("template_code")) if item.get("template_code") else None
            if item.get("template_code") and not template:
                raise HTTPException(422, "Choose a configured condition template")
            description = (template["description"] if template else str(item.get("description", "")).strip())
            condition_type = template["condition_type"] if template else str(item.get("condition_type", "")).upper()
            owner_role = template["owner_role"] if template else str(item.get("owner_role", "")).upper()
            due_stage = template["due_stage"] if template else str(item.get("due_stage", "")).strip()
            if not description or condition_type not in {"SANCTION", "PRE_DISBURSAL"} or not owner_role or not due_stage:
                raise HTTPException(422, "Each condition needs a type, description, owner role and due stage")
            normalized.append({"template_code": template["code"] if template else None,
                "description": description, "condition_type": condition_type,
                "owner_role": owner_role, "due_stage": due_stage})
        with database("los").begin() as connection:
            connection.execute(conditions.update().where(conditions.c.application_id == application_id,
                conditions.c.status == "OPEN").values(status="SUPERSEDED"))
            for item in normalized:
                connection.execute(conditions.insert().values(application_id=application_id,
                    condition_type=item["condition_type"], description=item["description"],
                    owner_role=item["owner_role"], due_stage=item["due_stage"],
                    source_template_code=item["template_code"], status="OPEN", created_by=user, created_at=now()))
            current_state = state_row(connection, application_id)
            step_state = dict(current_state.get("step_state") or {})
            step_state["Conditions Review"] = "Completed"
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                step_state=step_state, updated_at=now()))
            history_row(connection, user, record, "CONDITIONS_REVIEWED", to_stage="Sanction", to_step="Sanction Decision",
                status="Awaiting Sanction", remarks=data.remarks,
                details={"conditions": normalized})
        audit(user, record, "CONDITIONS_REVIEWED", new_value={"conditions": normalized}, reason=data.remarks, request=request)
        return {"count": len(normalized), "next_step": "Sanction Decision"}

    @router.post("/cases/{application_id}/final-approval")
    def final_credit_approval(application_id: int, data: FinalApprovalInput, request: Request,
                              user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"PRESANCTION", "CREDIT", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"}, write=True)
        stage_guard(record, "Credit", "Credit Approval")
        config = credit_config(record)
        matrix = policy_value(record, config.get("authority_matrix_policy_key", "credit_approval_authority_matrix"), required=True)
        if isinstance(matrix, dict) and "value" in matrix: matrix = matrix["value"]
        with database("los").connect() as connection:
            approved_rec = connection.execute(select(decisions).where(decisions.c.application_id == application_id,
                decisions.c.decision_type == "RECOMMENDATION", decisions.c.decision == "APPROVE",
                decisions.c.status == "APPROVED").order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
            assigned_state = connection.execute(select(state).where(state.c.application_id == application_id)).mappings().one_or_none()
            latest_credit = latest_appraisal(connection, application_id)
            pending = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(deviations).where(
                deviations.c.application_id == application_id, deviations.c.status == "PENDING"))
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
        authority = authority_for_amount(matrix, amount)
        if not authority:
            raise HTTPException(409, "Approved credit authority matrix does not cover the recommended amount")
        if authority["role"] not in record["roles"] and not record["roles"].intersection({"ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Final approval is routed to " + authority["role"])
        if approved_rec["maker_id"] == user:
            raise HTTPException(403, "Credit recommendation maker and final approver must be different employees")
        if latest_credit["created_by"] == user:
            raise HTTPException(403, "The employee who prepared the CAM cannot approve this case")
        if pending:
            raise HTTPException(409, "Resolve all deviations before final approval")
        if assigned_state and assigned_state["decision_locked_at"]:
            raise HTTPException(409, "Credit decision is already locked")
        timestamp = now()
        issued_number = None
        issued_number_created = False
        with database("los").begin() as connection:
            locked_state = connection.execute(select(state).where(
                state.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            if locked_state and locked_state["decision_locked_at"]:
                raise HTTPException(409, "Credit decision is already locked")
            latest = connection.scalar(select(decisions.c.version).where(decisions.c.application_id == application_id,
                decisions.c.decision_type == "FINAL_CREDIT_APPROVAL").order_by(decisions.c.version.desc()).limit(1)) or 0
            if data.decision != "APPROVE":
                reason = get_reason_code(data.reason_code, "CREDIT_REJECTION", "Credit")
                if not reason:
                    raise HTTPException(422, "Select an active reason for rejecting final approval")
                status = "REJECTED"
            else:
                status = "APPROVED"
                issued_number, issued_number_created = issue_loan_number(connection, record, user, config, timestamp)
            connection.execute(decisions.insert().values(application_id=application_id,
                decision_type="FINAL_CREDIT_APPROVAL", version=latest + 1, decision=data.decision,
                payload={"approved_amount": str(amount), "approved_tenure_months": tenure,
                    "annual_rate_pct": str(rate),
                    "conditions": "credit_conditions", "cam_version": latest_credit["version"],
                    "loan_number": issued_number["loan_number"] if issued_number else None,
                    "policy_versions": record["product"].get("policy_versions")},
                status=status, maker_id=approved_rec["maker_id"], checker_id=user,
                reason_code=data.reason_code, checker_comment=data.comment, created_at=timestamp,
                approved_at=timestamp if status == "APPROVED" else None))
            if data.decision == "APPROVE":
                step_state = dict((assigned_state or {}).get("step_state") or {})
                step_state["Credit Approval"] = "Completed"
                step_state["Conditions Review"] = "In Progress"
                connection.execute(state.update().where(state.c.application_id == application_id).values(
                    decision_locked_at=timestamp, step_state=step_state, updated_at=timestamp))
                history_row(connection, user, record, "FINAL_CREDIT_APPROVED", to_stage="Pre-Sanction",
                    to_step="Conditions Review", status="Awaiting Conditions Review", remarks=data.comment,
                    details={"authority_role": authority["role"], "loan_number": issued_number["loan_number"],
                        "policy_versions": record["product"].get("policy_versions")})
            else:
                history_row(connection, user, record, "FINAL_CREDIT_REJECTED", status="Rejected",
                    remarks=data.comment, details={"reason_code": data.reason_code})
        audit(user, record, "FINAL_CREDIT_" + data.decision, new_value={"authority_role": authority["role"],
            "decision": data.decision, "loan_number": issued_number["loan_number"] if issued_number else None},
            reason=data.comment, request=request)
        if issued_number and issued_number_created:
            event_bus.publish(LOAN_NUMBER_GENERATED, LOAN_NUMBER_GENERATED_VERSION, LoanNumberGeneratedV1(
                event_id=str(uuid.uuid4()),
                application_id=application_id, application_number=record["application_number"],
                loan_number=issued_number["loan_number"], branch_id=record["branch_id"],
                product_code=record["product_code"], generated_at=timestamp.isoformat(),
                approved_by=user,
            ))
        return {"status": status, "stage": "Pre-Sanction" if status == "APPROVED" else "Credit",
                "decision_locked": status == "APPROVED", "authority_role": authority["role"],
                "loan_number": issued_number["loan_number"] if issued_number else None}

    @router.get("/options")
    def options(user: int = Depends(actor_dependency)):
        return {"deviation_reasons": list_reason_codes("DEVIATION", "Credit"),
                "rejection_reasons": list_reason_codes("CREDIT_REJECTION", "Credit")}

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
