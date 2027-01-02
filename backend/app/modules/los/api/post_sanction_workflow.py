"""Configured Sanction through Disbursal APIs for Personal/Employee LOS cases."""
import base64
import hashlib
import json
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile, File, Form
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import NoSuchTableError, OperationalError, ProgrammingError

from app.modules.identity_org.public import (branch_access, los_branch_access, los_role_codes, branch_employees_by_roles,
    branch_snapshot, employee_snapshot, role_codes, sanction_permissions,
    allocation_stage_team, allocation_member_available)
from app.modules.integration_adapter.public import (
    create_esign_request, register_enach_mandate, submit_payout, verify_bank_account,
    request_estamp, signdesk_configuration, signdesk_uat_inputs, stamp_payload, sign_payload, mapped_sign_payload, signdesk_stamp, signdesk_sign,
)
from app.modules.documents.public import approved_kfs_stamp_amount, render_approved_sanction_documents, render_configured_sanction_documents, prepare_configured_postops, render_configured_postops, has_approved_postops_policy, render_post_disbursal, PDFRendererUnavailable
from app.modules.los.services.document_storage import put_private_object, get_private_object, get_application_document
from app.modules.los.services.sanction_execution import execution_pair, verify_source, verify_pdf_integrity, mock_stamp_pdf, mock_sign_pdf, mock_payout_pdf, validate_manual_copies, verify_signed_page_count
from app.modules.los.services.credit_rules import super_admin_decision_denied
from app.modules.los.services.application_queries import (
    count_blocking_queries, lock_query_case, require_no_blocking_queries, query_tat_rows, query_adjusted_tat,
)
from app.modules.masters.public import (
    add_working_hours, get_reason_code, is_working_day, list_reason_codes, list_workflow_templates, working_hours_between,
)
from app.modules.product_policy.public import (
    calculate_fee_breakup, calculate_schedule, fee_breakups_match, get_application_product, ProductUnavailable,
)
from app.shared.db import database, table
from app.modules.los.services import stage_move
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    ACCOUNTS_DISBURSEMENT_POSTED, ACCOUNTS_DISBURSEMENT_POSTED_VERSION,
    DISBURSEMENT_COMPLETED, DISBURSEMENT_COMPLETED_VERSION,
    LOAN_READY_FOR_BOARDING, LOAN_READY_FOR_BOARDING_VERSION,
    AccountsDisbursementPostedV1, DisbursementCompletedV1,
    LoanReadyForBoardingV1, NOTIFICATION_REQUESTED,
    NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1,
)
from app.modules.los.services.post_sanction_rules import (
    lock_issued_sanction_snapshot, require_different_employee, require_locked_fee_match, require_net_payout, sanction_approval_mode,
    issued_sanction_documents, sanction_document_manifest, sanction_documents_reviewed, sanction_workflow_owner_fix, agreement_verification_requirements,
)
from app.modules.los.services.loan_number_service import (
    get_loan_number, void_expired_sanction_number, void_loan_number_for_application,
)
from app.modules.audit.public import make_event as make_audit_event, publish_event as publish_audit_event


def create_post_sanction_router(actor_dependency):
    router = APIRouter(prefix="/api/los/post-sanction", tags=["Sanction, Post-Ops, QC and Disbursal"])

    class SanctionInput(BaseModel):
        single_approval: bool = False
        remarks: str = Field(min_length=2, max_length=1000)

    class CheckerInput(BaseModel):
        decision: str = Field(pattern="^(APPROVE|REJECT)$")
        comment: str = Field(min_length=2, max_length=1000)
        reason_code: str | None = None

    class SanctionDocumentReviewInput(BaseModel):
        documents: dict[str, str]
        remarks: str = Field(min_length=2, max_length=1000)

    class AcceptanceInput(BaseModel):
        mode: str = Field(pattern="^(ESIGN|OTP|SIGNED_COPY)$")
        accepted_at: datetime
        customer_reference: str | None = Field(default=None, max_length=160)
        document_language: str | None = Field(default=None, pattern="^(English|Telugu)$")
        confirm_mock: bool = False
        confirmed_mock_signers: list[str] = Field(default_factory=list)
        confirmed_manual_signers: list[str] = Field(default_factory=list)
        confirm_manual: bool = False
        verified_signed_documents: dict[str, str] = Field(default_factory=dict)

    class ConsolidatedIssueInput(BaseModel):
        document_language: str = Field(pattern="^(English|Telugu)$")
        separate_kfs: bool = False
        reissue_reason: str | None = Field(default=None, min_length=2, max_length=1000)

    class SignDeskStartInput(BaseModel):
        document_language: str = Field(pattern="^(English|Telugu)$")
        execution_state: str | None = Field(default=None, pattern="^[A-Z]{2}$")
        confirm_uat: bool = False

    class ChecklistInput(BaseModel):
        checks: dict[str, bool]
        remarks: str = Field(min_length=2, max_length=1000)

    class ESignInput(BaseModel):
        remarks: str = Field(min_length=2, max_length=500)
        confirm_mock: bool = False
        confirmed_signers: list[str] = Field(default_factory=list)

    class ENachInput(BaseModel):
        account_reference: str = Field(min_length=4, max_length=80)
        fallback_mode: str | None = Field(default=None, pattern="^(PDC|SI)$")
        fallback_details: dict = Field(default_factory=dict)
        remarks: str = Field(min_length=2, max_length=500)
        retry: bool = False

    class ENachRefreshInput(BaseModel):
        mandate_reference: str = Field(min_length=4, max_length=80)
        remarks: str = Field(min_length=2, max_length=500)

    class FallbackDecision(BaseModel):
        approve: bool
        remarks: str = Field(min_length=2, max_length=500)

    class ConditionInput(BaseModel):
        evidence_reference: str = Field(min_length=2, max_length=255)
        remarks: str = Field(min_length=2, max_length=500)

    class ClearanceInput(BaseModel):
        remarks: str = Field(min_length=2, max_length=1000)

    class QCInput(BaseModel):
        checks: dict[str, bool]
        failed_step: str | None = None
        reason_code: str | None = None
        remarks: str = Field(min_length=2, max_length=1000)

    class BankVerifyInput(BaseModel):
        beneficiary_name: str = Field(min_length=2, max_length=180)
        account_reference: str = Field(min_length=4, max_length=100)
        ifsc: str = Field(min_length=4, max_length=16)
        mock_account_name: str | None = None
        override_reason_code: str | None = None
        override_reason: str | None = None
        officer_decision: str = Field(default="VERIFIED", pattern="^(VERIFIED|MISMATCH|FAILED)$")

    class RequestPayoutInput(BaseModel):
        amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
        beneficiary_name: str = Field(min_length=2, max_length=180)
        account_reference: str = Field(min_length=4, max_length=100)
        ifsc: str = Field(min_length=4, max_length=16)
        payment_mode: str = Field(min_length=2, max_length=16)
        disbursement_date: date
        remarks: str = Field(min_length=2, max_length=1000)

    class PayoutInput(BaseModel):
        remarks: str = Field(min_length=2, max_length=500)

    def now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def role_set(user_id, branch_id):
        return los_role_codes(user_id, branch_id)

    def case_record(application_id, user_id):
        applications, requirements, summary, products = (table("los", name) for name in
            ("application_details", "loan_requirement", "los_summary", "product_versions"))
        stmt = select(applications, requirements, summary,
            products.c.product_code, products.c.sub_product_code, products.c.product_name,
            products.c.configuration.label("product_configuration")).select_from(
            applications.join(requirements, requirements.c.application_id == applications.c.id)
            .join(summary, summary.c.application_id == applications.c.id)
            .join(products, products.c.id == requirements.c.product_version_id)
        ).where(applications.c.id == application_id)
        with database("los").connect() as connection:
            row = connection.execute(stmt).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "Application not found")
        record = dict(row)
        borrower_sections = table("los", "application_sections")
        with database("los").connect() as connection:
            borrower = connection.execute(select(borrower_sections.c.payload).where(
                borrower_sections.c.application_id == application_id,
                borrower_sections.c.section_code == "borrower")).scalar_one_or_none() or {}
        record["customer_details"] = dict(borrower)
        roles = role_set(user_id, record["branch_id"])
        if not roles.intersection({"ADMIN", "SUPER_ADMIN"}):
            los_branch_access(user_id, record["branch_id"])
        record["roles"] = roles
        with database("los").connect() as connection:
            stage_move.require_case_visibility(user_id, record, connection, roles=roles)
            record["stage_move_open"] = bool(stage_move.open_move(connection, record["id"]))
        try:
            record["product"] = get_application_product(record["product_code"], record["sub_product_code"] or "STANDARD")
        except LookupError as exc:
            raise HTTPException(409, "Approved product and policy versions are required") from exc
        master = table("los", "workflow_master")
        with database("los").connect() as connection:
            config = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none() or {}
        record["workflow_config"] = config
        flow = sanction_workflow_owner_fix((config.get("products") or {}).get(record["product_code"], {}))
        record["flow"] = flow
        record["settings"] = flow.get("post_sanction_workflow") or {}
        if record["settings"].get("enabled") is not True:
            raise HTTPException(409, "Post-Sanction workflow is not enabled for this product")
        if void_expired_sanction_number(application_id):
            record["status"] = "Lapsed"
        return record

    def state_table():
        return table("los", "post_sanction_workflow_state")

    def read_state(application_id):
        state = state_table()
        with database("los").connect() as connection:
            row = connection.execute(select(state).where(state.c.application_id == application_id)).mappings().one_or_none()
        return dict(row) if row else None

    def stages(record):
        return record["flow"].get("stages", [])

    def stage_by_label(record, stage_label):
        return next((stage for stage in stages(record) if stage.get("label") == stage_label), None)

    def step_by_label(record, step_label):
        for stage in stages(record):
            for step in stage.get("steps", []):
                if step.get("label") == step_label:
                    return stage, step
        return None, None

    def guard(record, user_id, step_label, writable=True):
        if writable:
            with database("los").connect() as connection:
                stage_move.require_no_open_move(connection, record["id"])
        if record["status"] in {"Completed", "Rejected", "Cancelled", "Declined", "Lapsed", "Expired"}:
            raise HTTPException(423, "This case is closed and read-only")
        stage, step = step_by_label(record, step_label)
        if not stage or not step:
            raise HTTPException(409, f"{step_label} is not enabled by workflow master")
        if record["stage"] != stage["label"] or record["sub_stage"] != step_label:
            raise HTTPException(409, f"Application must be at {step_label}")
        owner = step.get("owner_role")
        owners = {str(owner).upper()} if isinstance(owner, str) else {str(item).upper() for item in (owner or [])}
        roles = record["roles"]
        if writable and super_admin_decision_denied(roles, owners):
            raise HTTPException(403, f"You can view this case. Decisions are made by {', '.join(sorted(owners))}")
        if not roles.intersection(owners | {"ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, f"Only {', '.join(sorted(owners))} or Admin may act on {step_label}")
        if writable and not roles.intersection({"ADMIN", "SUPER_ADMIN"}):
            los_branch_access(user_id, record["branch_id"], owners)
        if writable and step_label not in {"Sanction Decision", "Disbursement Approval", "QC Approval", "QC Checklist", "eNACH Mandate"} and record["stage"] in {"Sanction", "Post-Ops", "Disbursal"}:
            workflow_owner = ((read_state(record["id"]) or {}).get("sanction") or {}).get("workflow_owner_id")
            if not workflow_owner and record["stage"] == "Sanction":
                workflow_owner = record.get("assignee_user_id")
            if workflow_owner and (record.get("assignee_user_id") != workflow_owner or int(user_id) != int(workflow_owner)):
                raise HTTPException(403, "Only the assigned workflow owner may act. Ask your allocation manager to resolve owner access.")
        return stage, step

    def require_pinned_owner(record, user):
        pinned = ((read_state(record["id"]) or {}).get("sanction") or {}).get("workflow_owner_id")
        if pinned and (record.get("assignee_user_id") != pinned or int(user) != int(pinned)):
            raise HTTPException(403, "Only the assigned workflow owner may act.")

    def sanction_access(record, user_id, step_label="Sanction Decision"):
        _, step = step_by_label(record, step_label)
        owner = (step or {}).get("owner_role")
        owners = {str(owner).upper()} if isinstance(owner, str) else {str(item).upper() for item in (owner or [])}
        return sanction_permissions(user_id, record["branch_id"], owners)

    def require_sanction_permission(record, user_id, action, step_label="Sanction Decision"):
        access = sanction_access(record, user_id, step_label)
        if not access.get("los.sanction." + action, False):
            raise HTTPException(403, f"Sanction {action} permission required for this branch")
        return access

    def setting(record, key, required=True):
        value = (record["product"].get("policies") or {}).get(key)
        if isinstance(value, dict) and "value" in value:
            value = value["value"]
        if value is None and required:
            raise HTTPException(409, f"Approved policy '{key}' is required")
        return value

    def policy_setting(record, config_key, required=True):
        key = record["settings"].get(config_key)
        if not key:
            if required:
                raise HTTPException(409, f"Workflow policy mapping '{config_key}' is missing")
            return None
        return setting(record, key, required)

    def audit_action(user_id, record, action, request, old=None, new=None, reason=None):
        publish_audit_event(make_audit_event(event_id=str(uuid.uuid4()), actor_id=user_id,
            actor_name=f"Employee {user_id}", actor_role=",".join(sorted(record["roles"])),
            branch_id=record["branch_id"], occurred_at=now().isoformat(), module="los",
            entity="post_sanction_case", entity_id=str(record["id"]), action=action,
            old_value=old, new_value=new, reason=reason,
            ip_address=request.client.host if request and request.client else None,
            request_id=request.headers.get("X-Request-ID") if request else None))

    def notify_step(user_id, record, step_label):
        stage, step = step_by_label(record, step_label)
        if not stage or not step:
            return
        owner = step.get("owner_role")
        owners = [str(owner).upper()] if isinstance(owner, str) else [str(item).upper() for item in (owner or [])]
        templates = list_workflow_templates(record["settings"].get("notification_template_type", "POST_SANCTION_NOTIFICATION"),
                                            record["product_code"])
        pinned = ((read_state(record["id"]) or {}).get("sanction") or {}).get("workflow_owner_id")
        for employee in branch_employees_by_roles(user_id, record["branch_id"], owners):
            if pinned and step_label not in {"Sanction Decision","Disbursement Approval","QC Checklist","QC Approval"} and int(employee["id"]) != int(pinned):
                continue
            for code, language in (("EN_STEP_ASSIGNED", "English"), ("TE_STEP_ASSIGNED", "Telugu")):
                template = next((item for item in templates if item.get("code") == code), None)
                if not template:
                    continue
                event_bus.publish(NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION,
                    NotificationRequestedV1(event_id=str(uuid.uuid4()), event_name=code,
                        channel="IN_APP", language=language, recipient=str(employee["id"]),
                        variables={"application_number": record["application_number"],
                                   "step": step_label, "template": template.get("description", "")}))

    def init_step_state(record):
        return {step["label"]: "Pending" for stage in stages(record) for step in stage.get("steps", [])}

    def ensure_state(connection, record, user_id):
        state = state_table()
        current = connection.execute(select(state).where(state.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
        if current:
            return dict(current)
        timestamp = now()
        values = {"application_id": record["id"], "step_state": init_step_state(record),
            "documents": [], "conditions": [], "payout_attempts": 0, "updated_by": user_id, "updated_at": timestamp}
        connection.execute(state.insert().values(**values))
        return values

    def require_query_clearance(connection, record):
        application_id = record["id"]
        current = lock_query_case(connection, table("los", "los_summary"), application_id)
        if any(current[key] != record[key] for key in ("stage", "sub_stage", "status", "stage_entered_at", "assignee_user_id")):
            raise HTTPException(409, "Application workflow state changed; refresh and retry")
        stage_move.require_no_open_move(connection, application_id)
        require_no_blocking_queries(connection, table("los", "application_queries"), application_id)

    def transition(connection, record, user_id, to_stage, to_step, status, remarks):
        workflow = record["workflow_config"]
        edges = {(item.get("from"), item.get("to")) for item in workflow.get("allowed_stage_transitions", []) if isinstance(item, dict)}
        if to_stage != record["stage"] and (record["stage"], to_stage) not in edges:
            raise HTTPException(409, f"Workflow transition {record['stage']} → {to_stage} is not configured")
        summary, history = table("los", "los_summary"), table("los", "stage_history")
        timestamp = now()
        state = ensure_state(connection, record, user_id)
        require_query_clearance(connection, record)
        steps = dict(state.get("step_state") or {})
        current_label = record["sub_stage"]
        if current_label in steps and steps[current_label] not in {"Completed", "Rework"}:
            steps[current_label] = "Completed"
        if to_step in steps and status not in {"Completed", "Rejected", "Declined"}:
            steps[to_step] = "In Progress"
        sanction = dict(state.get("sanction") or {})
        pinned = sanction.get("workflow_owner_id")
        if not pinned and record["stage"] in {"Sanction", "Post-Ops"} and to_stage != record["stage"] and record.get("assignee_user_id"):
            pinned = record["assignee_user_id"]
            sanction["workflow_owner_id"] = pinned
            connection.execute(state_table().update().where(state_table().c.application_id == record["id"]).values(sanction=sanction))
        # Allocation outbox validates the pinned owner's effective target team/role,
        # and will leave the target unassigned instead of silently choosing someone else.
        result = connection.execute(summary.update().where(summary.c.application_id == record["id"],
            summary.c.stage == record["stage"], summary.c.status == record["status"],
            summary.c.stage_entered_at == record["stage_entered_at"]).values(stage=to_stage,
            sub_stage=to_step, status=status, stage_entered_at=timestamp, **({"assignee_user_id": None} if to_stage != record["stage"] else {})))
        if result.rowcount != 1:
            raise HTTPException(409, "Application workflow state changed; refresh and retry")
        history_values = {"application_id": record["id"], "actor_id": user_id, "from_stage": record["stage"],
            "to_stage": to_stage, "remarks": remarks, "elapsed_seconds": max(0, int((timestamp-record["stage_entered_at"]).total_seconds())),
            "created_at": timestamp}
        if "from_sub_stage" in history.c: history_values["from_sub_stage"] = current_label
        if "to_sub_stage" in history.c: history_values["to_sub_stage"] = to_step
        if "from_status" in history.c: history_values["from_status"] = record["status"]
        if "to_status" in history.c: history_values["to_status"] = status
        connection.execute(history.insert().values(**history_values))
        if to_stage != record["stage"] and to_stage in {"Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "Disbursal", "QC"}:
            allocation_events = table("los", "allocation_stage_events")
            event_key = f"{record['id']}:{to_stage}:{timestamp.isoformat()}"
            if not connection.scalar(select(allocation_events.c.id).where(allocation_events.c.event_key == event_key)):
                connection.execute(allocation_events.insert().values(event_key=event_key,
                    application_id=record["id"], stage_code=to_stage, source_stage=record["stage"],
                    created_at=timestamp, result="PENDING", details={"branch_id": record["branch_id"]}))
        stage_config = stage_by_label(record, to_stage) or {}
        tat_key = stage_config.get("tat_policy_key")
        tat_hours = setting(record, tat_key, required=False) if tat_key else None
        due_at = add_working_hours(timestamp, float(tat_hours), record["branch_id"]) if tat_hours is not None else None
        connection.execute(state_table().update().where(state_table().c.application_id == record["id"]).values(
            step_state=steps, tat_due_at=due_at, tat_breached=False, updated_by=user_id, updated_at=timestamp))
        stage_move.finish_reapproval(connection, record, user_id, to_stage, to_step, status)
        return state | {"step_state": steps}

    def fee_input(record, amount, tenure, rate):
        fields = record.get("product_fields") or {}
        return {"application_id": record["id"], "product_code": record["product_code"],
            "sub_product_code": record["sub_product_code"] or "STANDARD", "requested_amount": str(amount),
            "sanctioned_amount": str(amount), "tenure_months": tenure, "annual_interest_rate": str(rate),
            "selected_options": fields.get("selected_fee_options", []), "actuals": fields.get("fee_actuals", {}),
            "as_of_date": date.today().isoformat()}

    def approved_credit(record):
        decisions = table("los", "credit_decisions")
        with database("los").connect() as connection:
            row = connection.execute(select(decisions).where(decisions.c.application_id == record["id"],
                decisions.c.decision_type == "FINAL_CREDIT_APPROVAL", decisions.c.decision == "APPROVE",
                decisions.c.status == "APPROVED").order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
        if not row:
            raise HTTPException(409, "Approved Credit Approval is required before sanction")
        payload = dict(row["payload"] or {})
        try:
            amount = Decimal(str(payload["approved_amount"]))
            tenure = int(payload["approved_tenure_months"])
            rate = Decimal(str(payload["annual_rate_pct"]))
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise HTTPException(409, "Approved credit terms are incomplete") from exc
        return dict(row), {"amount": str(amount), "tenure_months": tenure, "annual_interest_rate": str(rate),
            "conditions": payload.get("conditions", [])}

    def current_state_or_default(record):
        saved = read_state(record["id"])
        if saved:
            return saved
        return {"step_state": init_step_state(record), "documents": [], "conditions": [], "payout_attempts": 0}

    def update_state(application_id, user_id, **values):
        state = state_table()
        with database("los").begin() as connection:
            current = connection.execute(select(state).where(state.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            if not current:
                raise HTTPException(409, "Post-Sanction workflow state has not been initialized")
            payload = dict(current)
            payload.update(values)
            payload["updated_by"], payload["updated_at"] = user_id, now()
            connection.execute(state.update().where(state.c.application_id == application_id).values(**values,
                updated_by=user_id, updated_at=now()))
        return payload

    def approval_table():
        return table("los", "post_sanction_approvals")

    def template_lines(template_type, record):
        rows = list_workflow_templates(template_type, record["product_code"])
        return [item["description"] for item in rows if item.get("code", "").endswith("_EN")]

    def projected_tat(row, branch_id, timestamp, query_rows):
        try:
            return query_adjusted_tat(row.get("tat_due_at"), row["stage_entered_at"], timestamp, query_rows,
                lambda start, end: working_hours_between(start, end, branch_id),
                lambda start, hours: add_working_hours(start, hours, branch_id))
        except (RuntimeError, ValueError, TypeError):
            return {"tat_due_at": None, "tat_paused_by_query": False, "tat_breached": False,
                    "tat_configuration_required": True}

    @router.get("/cases/{application_id}")
    def post_sanction_case(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        state = current_state_or_default(record)
        execution = (state.get("sanction") or {}).get("signdesk_execution")
        if execution:
            state["sanction"] = dict(state["sanction"], signdesk_execution=dict(execution,
                signers=[{k:v for k,v in signer.items() if k != "invitation_link"} for signer in execution.get("signers", [])]))

        conditions = table("los", "credit_conditions")
        documents = table("los", "application_documents")
        with database("los").connect() as connection:
            queries = table("los", "application_queries")
            open_queries = count_blocking_queries(connection, queries, application_id)
            timing = query_tat_rows(connection, queries, {application_id}).get(application_id, []) if open_queries or state.get("tat_due_at") else []
            condition_rows = connection.execute(select(conditions).where(conditions.c.application_id == application_id).order_by(conditions.c.id)).mappings().all()
            document_rows = connection.execute(select(documents.c.id, documents.c.category, documents.c.stage,
                documents.c.sub_stage, documents.c.file_name, documents.c.sha256, documents.c.review_status,
                documents.c.uploaded_at).where(documents.c.application_id == application_id).order_by(documents.c.id)).mappings().all()
            approval_rows = connection.execute(select(approval_table()).where(
                approval_table().c.application_id == application_id).order_by(approval_table().c.created_at.desc())).mappings().all()
        state.update(projected_tat({"tat_due_at": state.get("tat_due_at"), "stage_entered_at": record["stage_entered_at"]},
            record["branch_id"], now(), timing))
        credit_terms, credit_terms_error = None, None
        try:
            _, credit_terms = approved_credit(record)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            credit_terms_error = exc.detail
        requires_stamp = not issued_sanction_documents(state) or any(doc.get("estamp", doc["category"] == "KFS") for doc in issued_sanction_documents(state))
        sanction = state.get("sanction") or {}
        refresh_required = False
        if sanction.get("document_mode") == "CONSOLIDATED_PACK":
            from app.modules.los.public import current_revision
            refresh_required = sanction.get("pack_revision") != current_revision(application_id)

        return {"application_id": application_id, "application_number": record["application_number"],
            "branch_id": record["branch_id"], "actor_id": user,
            "product_code": record["product_code"], "product_name": record["product_name"],
            "approved_credit_terms": credit_terms, "approved_credit_error": credit_terms_error,
            "sanction_access": sanction_access(record, user, "Customer Acceptance" if record["sub_stage"] == "Customer Acceptance" else "Sanction Decision"),
            "stage": record["stage"], "sub_stage": record["sub_stage"], "status": record["status"], "stage_move_open": record.get("stage_move_open", False),
            "loan_number": get_loan_number(application_id),
            "flow": record["flow"], "settings": record["settings"],
            "agreement_verification_checks": agreement_verification_requirements(record["settings"], state.get("agreement") or {}), "roles": sorted(record["roles"]), "assignee_user_id": record.get("assignee_user_id"),
            "qc_checks": qc_requirements(record, state) if record["stage"] == "QC" else [],
            "open_query_count": open_queries,
            "state": state, "issued_sanction_documents": issued_sanction_documents(state),
            "sanction_documents_reviewed": sanction_documents_reviewed(state),
            "sanction_document_refresh_required": refresh_required,
            "sanction_execution_configuration": signdesk_configuration(record["product_code"], require_stamp=requires_stamp),
            "enach_configuration": {"mock_ready": enach_mock_enabled(), "live_ready": False,
                                    "bank": mandate_bank(record)}, "payout_configuration": {"mock_ready": payout_mock_ready()}, "conditions": [dict(row) for row in condition_rows],
            "approvals": [dict(row) for row in approval_rows],
            "documents": [dict(row) for row in document_rows],
            "templates": {key: list_workflow_templates(key, record["product_code"])
                for key in (record["settings"].get("sanction_order_template_type", "SANCTION_ORDER"),
                            record["settings"].get("kfs_template_type", "KFS"),
                            record["settings"].get("agreement_template_type", "AGREEMENT"),
                            record["settings"].get("qc_checklist_template_type", "QC_CHECKLIST"))}}

    @router.get("/tasks")
    def my_tasks(branch_id: int, user: int = Depends(actor_dependency)):
        los_branch_access(user, branch_id)
        roles = role_set(user, branch_id)
        applications, requirements, summary, state = (table("los", name) for name in
            ("application_details", "loan_requirement", "los_summary", "post_sanction_workflow_state"))
        with database("los").connect() as connection:
            rows = connection.execute(select(applications.c.id, applications.c.application_number,
                summary.c.stage, summary.c.sub_stage, summary.c.status, summary.c.stage_entered_at,
                summary.c.assignee_user_id, state.c.sanction,
                requirements.c.requested_amount, requirements.c.tenure_months, state.c.tat_due_at,
                state.c.tat_breached).select_from(applications.join(summary, summary.c.application_id == applications.c.id)
                .join(requirements, requirements.c.application_id == applications.c.id)
                .outerjoin(state, state.c.application_id == applications.c.id)).where(
                    applications.c.branch_id == branch_id,
                    summary.c.stage.in_(["Sanction", "Post-Ops", "QC", "Disbursal"]),
                    summary.c.status.notin_(["Completed", "Rejected", "Cancelled"]))).mappings().all()
            timings = query_tat_rows(connection, table("los", "application_queries"), {row["id"] for row in rows})
        timestamp = now()
        items = []
        for row in rows:
            record = case_record(row["id"], user)
            stage, step = step_by_label(record, row["sub_stage"])
            owner = step.get("owner_role") if step else None
            owners = {str(owner).upper()} if isinstance(owner, str) else {str(item).upper() for item in (owner or [])}
            pinned = (row.get("sanction") or {}).get("workflow_owner_id")
            if roles.intersection(stage_move.stage_roles(row["stage"]) | {"ADMIN", "SUPER_ADMIN"}):
                item = dict(row)
                item.pop("sanction", None)
                items.append(item | {"tat_age_hours": round((timestamp-row["stage_entered_at"]).total_seconds()/3600, 1)}
                    | projected_tat(row, branch_id, timestamp, timings.get(row["id"], [])))
        return {"items": items}

    @router.get("/cases/{application_id}/options")
    def workflow_options(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        return {"qc_reasons": list_reason_codes(record["settings"].get("qc_rework_reason_type", "QC_REWORK"), "QC"),
            "sanction_reasons": list_reason_codes("SANCTION", "Sanction"),
            "disbursement_reasons": list_reason_codes("DISBURSEMENT_REJECTION", "Disbursal"),
            "bank_verification_reasons": list_reason_codes("BANK_VERIFICATION_OVERRIDE", "Disbursal"),
            "sanction_validity_days": policy_setting(record, "sanction_validity_policy_key", required=False),
            "payment_mode_rules": policy_setting(record, "disbursement_payment_mode_policy_key", required=False)}

    @router.post("/cases/{application_id}/sanction")
    def submit_sanction(application_id: int, data: SanctionInput, request: Request,
                        user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Sanction Decision")
        if record.get("assignee_user_id") and int(record["assignee_user_id"]) != int(user):
            raise HTTPException(403, "Only the assigned sanction owner may submit.")
        access = require_sanction_permission(record, user, "submit")
        if data.single_approval and not access.get("los.sanction.single_approval"):
            raise HTTPException(403, "Single approval is not granted for this branch")
        _, proposed = approved_credit(record)
        existing_state = read_state(application_id) or {}
        if (existing_state.get("step_state") or {}).get("Sanction Decision") == "Pending Checker":
            raise HTTPException(409, "A sanction maker-checker decision is already pending")
        sanction_amount = setting(record, "sanction_amount_max", required=False)
        if sanction_amount is not None and Decimal(proposed["amount"]) > Decimal(str(sanction_amount)):
            raise HTTPException(422, "Approved credit amount exceeds configured sanction authority")
        approvals = approval_table()
        with database("los").begin() as connection:
            state = ensure_state(connection, record, user)
            # Serialize new requests on this case's state row.
            if (state.get("step_state") or {}).get("Sanction Decision") in {"Pending Checker", "Completed"}:
                raise HTTPException(409, "A sanction decision is already pending or completed")
            version = connection.scalar(select(func.max(approvals.c.version)).where(
                approvals.c.application_id == application_id, approvals.c.approval_type == "SANCTION")) or 0
            result = connection.execute(approvals.insert().values(application_id=application_id,
                approval_type="SANCTION", version=version+1, maker_id=user, proposed=proposed,
                status="PENDING", created_at=now()))
            steps = dict(state.get("step_state") or {}); steps["Sanction Decision"] = "Pending Checker"
            connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                step_state=steps, updated_by=user, updated_at=now()))
        audit_action(user, record, "SANCTION_DECISION_SUBMITTED", request,
            new={"approval_id": result.inserted_primary_key[0], "proposed": proposed,
                 "approval_mode": "SINGLE_APPROVAL" if data.single_approval else "MAKER_CHECKER"}, reason=data.remarks)
        if data.single_approval:
            return decide_sanction(application_id, result.inserted_primary_key[0],
                CheckerInput(decision="APPROVE", comment=data.remarks), request, user)
        return {"approval_id": result.inserted_primary_key[0], "status": "PENDING_CHECKER", "proposed": proposed}

    @router.post("/cases/{application_id}/sanction/{approval_id}/decision")
    def decide_sanction(application_id: int, approval_id: int, data: CheckerInput, request: Request,
                        user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Sanction Decision")
        access = require_sanction_permission(record, user, "approve")
        approvals = approval_table()
        with database("los").begin() as connection:
            row = connection.execute(select(approvals).where(approvals.c.id == approval_id,
                approvals.c.application_id == application_id, approvals.c.approval_type == "SANCTION").with_for_update()).mappings().one_or_none()
            if not row or row["status"] != "PENDING": raise HTTPException(409, "Sanction decision is not pending")
            try:
                approval_mode = sanction_approval_mode(row["maker_id"], user, data.decision,
                    access.get("los.sanction.single_approval", False))
            except ValueError as exc:
                raise HTTPException(403, str(exc)) from exc
            if data.decision == "REJECT":
                if not get_reason_code(data.reason_code, "SANCTION", "Sanction"):
                    raise HTTPException(422, "Select an active Sanction rejection reason")
                connection.execute(approvals.update().where(approvals.c.id == approval_id).values(
                    status="REJECTED", checker_id=user, reason_code=data.reason_code, comment=data.comment, decided_at=now()))
                current = ensure_state(connection, record, user)
                steps = dict(current.get("step_state") or {}); steps["Sanction Decision"] = "Rejected"
                connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(step_state=steps))
                transition(connection, record, user, "Sanction", record["sub_stage"], "Rejected", data.comment)
                audit_action(user, record, "SANCTION_DECISION_REJECTED", request,
                    old={"approval_id": approval_id, "status": "PENDING"},
                    new={"status": "REJECTED", "reason_code": data.reason_code}, reason=data.comment)
                void_loan_number_for_application(application_id,
                    f"Sanction rejected: {data.comment}", user, transaction=connection)
                return {"status": "REJECTED"}
            days = policy_setting(record, "sanction_validity_policy_key")
            if int(days) <= 0: raise HTTPException(409, "Sanction validity policy must be positive")
            proposed = dict(row["proposed"])
            _, current_credit = approved_credit(record)
            if proposed != current_credit:
                raise HTTPException(409, "Final Credit-approved terms changed; return to Credit and prepare a fresh sanction")
            sanction_amount = setting(record, "sanction_amount_max", required=False)
            if sanction_amount is not None and Decimal(proposed["amount"]) > Decimal(str(sanction_amount)):
                raise HTTPException(422, "Approved credit amount exceeds configured sanction authority")
            fee = calculate_fee_breakup(fee_input(record, proposed["amount"], proposed["tenure_months"], proposed["annual_interest_rate"]))
            schedule = calculate_schedule(proposed["amount"], proposed["annual_interest_rate"], proposed["tenure_months"],
                application=fee_input(record, proposed["amount"], proposed["tenure_months"], proposed["annual_interest_rate"]), actor_id=user)
            expiry = now() + timedelta(days=int(days))
            approved_at = now().isoformat()
            sanction = proposed | {"approved_by": user, "approved_at": approved_at, "approval_mode": approval_mode,
                "valid_until": expiry.date().isoformat(), "conditions": proposed.get("conditions", [])}
            order_docs, kfs_docs = [], []
            sanction["document_ids"] = []
            sanction["document_mode"] = "APPROVED_TEMPLATES"
            sanction["schedule"] = schedule
            connection.execute(approvals.update().where(approvals.c.id == approval_id).values(
                status="APPROVED", checker_id=user, comment=data.comment, decided_at=now()))
            current = ensure_state(connection, record, user)
            # The checker-issued sanction freezes the approved financial snapshot.
            # Pre-disbursal pack generation must be possible before Customer Acceptance.
            requirements = table("los", "loan_requirement")
            product_fields = connection.execute(select(requirements.c.product_fields).where(
                requirements.c.application_id == application_id).with_for_update()).scalar_one()
            locked_fields = lock_issued_sanction_snapshot(
                product_fields, sanction, fee, approved_at)
            connection.execute(requirements.update().where(
                requirements.c.application_id == application_id).values(product_fields=locked_fields))
            steps = dict(current.get("step_state") or {}); steps.update({"Sanction Decision":"Completed", "Sanction Order + KFS":"Pending Review", "Customer Acceptance":"In Progress"})
            connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                sanction=sanction, fee_breakup=fee, documents=[*(current.get("documents") or []), *order_docs, *kfs_docs],
                step_state=steps, updated_by=user, updated_at=now()))
            transition(connection, record, user, "Sanction", "Customer Acceptance", record["status"], data.comment)
        audit_action(user, record, "SANCTION_DECISION_APPROVED", request,
            old={"status":"PENDING"}, new={"sanction":sanction,"fee_breakup":fee,"documents":[*order_docs,*kfs_docs],
                 "approval_mode":approval_mode,"maker_id":row["maker_id"],"approver_id":user}, reason=data.comment)
        notify_step(user, record, "Customer Acceptance")
        return {"status":"APPROVED", "sanction":sanction, "fee_breakup":fee, "documents":[*order_docs,*kfs_docs]}

    def verify_manual_original(row, expected_hash):
        if not row or row["review_status"] not in {"PENDING", "VERIFIED"}:
            raise HTTPException(409, "Original reviewed PDF failed integrity verification: missing or rejected record. Re-issue approved documents.")
        if row["sha256"] != expected_hash:
            raise HTTPException(409, "Original reviewed PDF failed integrity verification: document record hash differs. Re-issue approved documents.")
        try:
            content, _ = get_application_document(row["storage_key"])
        except Exception:
            raise HTTPException(409, "Original reviewed PDF failed integrity verification: stored file unavailable. Re-issue approved documents.") from None
        try:
            verify_pdf_integrity(content, expected_hash)
        except ValueError as exc:
            raise HTTPException(409, f"Original reviewed PDF failed integrity verification: {exc}. Re-issue approved documents.") from None
        return content

    def require_consolidated_election(application_id, expected_id):
        from app.modules.insurance.public import get_application_election

        try:
            election = get_application_election(application_id)
        except (NoSuchTableError, OperationalError, ProgrammingError, RuntimeError) as exc:
            message = agreement_configuration_error(exc)
            if message is None:
                raise
            raise HTTPException(503, message) from exc
        if (election or {}).get("id") != expected_id:
            raise HTTPException(409, "Insurance election changed. Re-issue the current approved documents before signing or clearance.")

    def require_current_consolidated_issue(application_id, sanction):
        if sanction.get("document_mode") != "CONSOLIDATED_PACK":
            return
        from app.modules.los.public import current_revision

        if sanction.get("pack_revision") != current_revision(application_id):
            raise HTTPException(409, "Case data changed. Generate Sanction Order again before signing.")
        require_consolidated_election(application_id, sanction.get("pack_insurance_election_id"))

    def manual_pair(state, language):
        pair = execution_pair(state, language)
        if (state.get("sanction") or {}).get("document_mode") in {"CONFIGURED_TEMPLATES", "CONSOLIDATED_PACK"}:
            return [doc for doc in pair if doc.get("signing_method") != "NONE"]
        if len(pair) != 2 or {doc["category"] for doc in pair} != {"SANCTION_ORDER", "KFS"}:
            raise ValueError("Manual acceptance requires the approved Sanction Order and KFS. Re-issue approved documents.")
        return pair

    def save_issued_manifest(connection, record, current, sanction, issued, language, user,
                             reissue_reason, mode="APPROVED_TEMPLATES", external_reference=None):
        application_id = record["id"]
        documents = table("los", "application_documents")
        updated = dict(sanction, document_mode=mode, document_language=language,
                       document_ids=[doc["id"] for doc in issued])
        if mode != "CONSOLIDATED_PACK":
            for key in ("pack_revision", "separate_kfs", "insurance_included", "pack_insurance_election_id"):
                updated.pop(key, None)
        if mode == "CONFIGURED_TEMPLATES":
            updated["workflow_configuration_id"] = issued[0]["workflow_configuration_id"]
            updated["workflow_configuration_version"] = issued[0]["workflow_configuration_version"]
        else:
            updated.pop("workflow_configuration_id", None)
            updated.pop("workflow_configuration_version", None)
        if external_reference:
            updated["external_issue_reference"] = external_reference
        else:
            updated.pop("external_issue_reference", None)
        # Keep original rows and old signing artifacts; archive their exact bindings.
        if issued_sanction_documents(current):
            archive = list(sanction.get("document_issue_history") or [])
            archive.append({"documents": issued_sanction_documents(current),
                "document_review": sanction.get("document_review"),
                "manual_signed_documents": sanction.get("manual_signed_documents"),
                "superseded_by": user, "superseded_at": now().isoformat(),
                "reason": (reissue_reason or "Re-issued approved documents").strip()})
            updated["document_issue_history"] = archive
        for copy in (sanction.get("manual_signed_documents") or {}).values():
            connection.execute(documents.update().where(
                documents.c.id == copy["id"], documents.c.application_id == application_id,
                documents.c.category == "SANCTION_SIGNED_COPY", documents.c.review_status == "PENDING"
            ).values(review_status="REJECTED", reviewed_by=user, reviewed_at=now(),
                     review_remarks="Superseded by authorized sanction document re-issue"))
        updated.pop("manual_signed_documents", None)
        updated.pop("manual_document_language", None)
        updated.pop("document_review", None)
        steps = dict(current.get("step_state") or {}, **{"Sanction Order + KFS": "Pending Review"})
        connection.execute(state_table().update().where(state_table().c.application_id == application_id)
            .values(sanction=updated, documents=[*(current.get("documents") or []), *issued],
                    step_state=steps, updated_by=user, updated_at=now()))

    def require_approved_schedule(sanction, current_schedule):
        frozen = sanction.get("schedule") or {}
        try:
            emi = Decimal(str(frozen.get("emi") or 0))
            if not frozen.get("schedule") or not emi.is_finite() or emi <= 0:
                raise ValueError()
        except (ValueError, InvalidOperation):
            raise ValueError("A checker-approved repayment schedule is required.") from None
        if any(frozen.get(key) != (current_schedule or {}).get(key)
               for key in ("emi", "apr_pct", "schedule", "repayment_type")):
            raise ValueError("The repayment schedule changed since sanction approval. Request re-approval.")

    @router.get("/cases/{application_id}/sanction/documents/consolidated-readiness")
    def consolidated_readiness(application_id: int, document_language: str = "English",
                               separate_kfs: bool = False, user: int = Depends(actor_dependency)):
        from app.modules.documents.public import consolidated_sanction_readiness
        from app.modules.los.public import load_document_context
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        if document_language not in ("English", "Telugu"):
            raise HTTPException(422, "Select the customer document language.")
        state = read_state(application_id) or {}
        sanction = state.get("sanction") or {}
        if not sanction or sanction.get("customer_acceptance") or date.today() > date.fromisoformat(sanction["valid_until"]):
            return {"ready": False, "message": "An active, unaccepted sanction is required.", "execution_enabled": False}
        try:
            require_locked_fee_match(state.get("fee_breakup"), calculate_fee_breakup(
                fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
            context = load_document_context(application_id, user)
            result = consolidated_sanction_readiness(context,
                "EN" if document_language == "English" else "TE", separate_kfs=separate_kfs)
            blockers = list(result.get("execution_blockers") or [])
            try:
                require_approved_schedule(sanction, context.get("schedule"))
            except ValueError as exc:
                blockers.append(str(exc))
            with database("los").connect() as connection:
                if count_blocking_queries(connection, table("los", "application_queries"), application_id):
                    blockers.append("Clear all outstanding case queries in the Query tab before continuing.")
            enabled = bool(result.get("signing_requirements_complete") and not blockers)
            return result | {"execution_enabled": enabled, "execution_blockers": blockers,
                "message": "Approved sections and signing requirements are ready. Generate final originals for manual signing."
                if enabled else "Complete the listed readiness requirements before issuing final originals."}
        except ValueError as exc:
            return {"ready": False, "message": str(exc), "execution_enabled": False}
        except (NoSuchTableError, OperationalError, ProgrammingError, RuntimeError) as exc:
            message = agreement_configuration_error(exc)
            if message:
                return {"ready": False, "message": message, "execution_enabled": False}
            raise

    @router.get("/cases/{application_id}/sanction/documents/consolidated-preview")
    def consolidated_preview(application_id: int, response: Response, slot: str,
                             document_language: str = "English", separate_kfs: bool = False,
                             user: int = Depends(actor_dependency)):
        """Render a review copy only: no issued document IDs or workflow changes."""
        from app.modules.documents.public import consolidated_sanction_preview
        from app.modules.los.public import load_document_context
        response.headers["Cache-Control"] = "no-store"
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        if document_language not in ("English", "Telugu") or slot not in ("agreement", "insurance", "kfs"):
            raise HTTPException(422, "Choose a valid document and customer language.")
        state = read_state(application_id) or {}
        sanction = state.get("sanction") or {}
        if not sanction or sanction.get("customer_acceptance") or date.today() > date.fromisoformat(sanction["valid_until"]):
            raise HTTPException(409, "An active, unaccepted sanction is required.")
        try:
            require_locked_fee_match(state.get("fee_breakup"), calculate_fee_breakup(
                fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
            result = consolidated_sanction_preview(load_document_context(application_id, user),
                "EN" if document_language == "English" else "TE", slot, separate_kfs=separate_kfs)
            verify_pdf_integrity(result["pdf"], result["sha256"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except PDFRendererUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except (NoSuchTableError, OperationalError, ProgrammingError, RuntimeError) as exc:
            message = agreement_configuration_error(exc)
            if message:
                raise HTTPException(503, message) from exc
            raise
        if len(result["pdf"]) > 25 * 1024 * 1024:
            raise HTTPException(422, "The preview exceeds the 25 MB document limit.")
        guard(case_record(application_id, user), user, "Customer Acceptance")
        if (read_state(application_id) or {}).get("sanction") != sanction:
            raise HTTPException(409, "Sanction changed during rendering. Refresh and try again.")
        return {"pdf_base64": base64.b64encode(result["pdf"]).decode("ascii"),
                "sha256": result["sha256"], "page_count": result["page_count"],
                "file_name": f"REVIEW-ONLY-{slot}-{document_language}.pdf", "review_only": True}

    @router.post("/cases/{application_id}/sanction/documents/consolidated-issue")
    def issue_consolidated_sanction(application_id: int, data: ConsolidatedIssueInput, request: Request,
                                    user: int = Depends(actor_dependency)):
        from app.modules.documents.public import render_consolidated_sanction_for_issue
        from app.modules.los.public import current_revision, load_document_context

        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        state = read_state(application_id) or {}
        sanction = state.get("sanction") or {}
        if (not sanction or sanction.get("customer_acceptance") or sanction.get("signdesk_execution")
                or date.today() > date.fromisoformat(sanction["valid_until"])):
            raise HTTPException(409, "An active, unaccepted sanction without vendor activity is required.")
        if state.get("agreement") or state.get("esign") or state.get("enach"):
            raise HTTPException(409, "Resolve previous signing and mandate history through authorized rework before issuing.")
        reason = (data.reissue_reason or "").strip()
        if data.reissue_reason is not None and len(reason) < 2:
            raise HTTPException(422, "Enter a re-issue reason.")
        if issued_sanction_documents(state) and not reason:
            if (sanction.get("document_mode") == "CONSOLIDATED_PACK"
                    and sanction.get("document_language") == data.document_language
                    and sanction.get("separate_kfs") == data.separate_kfs
                    and sanction.get("pack_revision") == current_revision(application_id)):
                require_consolidated_election(application_id, sanction.get("pack_insurance_election_id"))
                with database("los").connect() as connection:
                    for doc in issued_sanction_documents(state):
                        docs = table("los", "application_documents")
                        row = connection.execute(select(docs).where(docs.c.id == doc["id"],
                            docs.c.application_id == application_id)).mappings().one_or_none()
                        verify_manual_original(row, doc["sha256"])
                return {"status": "ALREADY_ISSUED", "documents": issued_sanction_documents(state)}
            raise HTTPException(409, "Enter a reason before replacing previously issued originals.")
        try:
            require_locked_fee_match(state.get("fee_breakup"), calculate_fee_breakup(
                fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
            context = load_document_context(application_id, user)
            require_approved_schedule(sanction, context.get("schedule"))
            plan = render_consolidated_sanction_for_issue(context,
                "EN" if data.document_language == "English" else "TE", separate_kfs=data.separate_kfs)
            require_approved_schedule(sanction, plan.get("schedule"))
            if not isinstance(plan.get("revision"), int) or plan["revision"] != current_revision(application_id):
                raise ValueError("Case data changed during generation. Refresh and retry.")
            results = plan["documents"]
            require_consolidated_election(application_id, plan.get("insurance_election_id"))
            if len({doc["sha256"] for doc in results}) != len(results):
                raise ValueError("The generated PDFs are identical. Review the approved formats.")
            for doc in results:
                if len(doc["pdf"]) > 25 * 1024 * 1024:
                    raise ValueError("Each generated PDF must be at most 25 MB.")
                verify_source(doc["pdf"], doc["sha256"])
        except InvalidOperation:
            raise HTTPException(422, "A valid checker-approved EMI is required.") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except PDFRendererUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except (NoSuchTableError, OperationalError, ProgrammingError, RuntimeError, ProductUnavailable) as exc:
            message = agreement_configuration_error(exc)
            if message is None:
                raise
            raise HTTPException(503, message) from exc
        issued = []
        documents = table("los", "application_documents")
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            require_query_clearance(connection, record)
            if current.get("sanction") != sanction or current.get("fee_breakup") != state.get("fee_breakup"):
                raise HTTPException(409, "Sanction changed during generation. Refresh and retry.")
            if plan["revision"] != current_revision(application_id):
                raise HTTPException(409, "Case data changed during generation. Refresh and retry.")
            for result in results:
                slot = result["slot"]
                stamp = result["stamp_rule"]
                title = {"agreement": "Agreement pack", "kfs": "Key Facts Statement (KFS)",
                         "insurance": "Insurance"}[slot]
                category = "KFS" if slot == "kfs" else "SANCTION_TEMPLATE"
                filename = f"{record['application_number']}-{slot}-{data.document_language}-{result['sha256'][:10]}.pdf"
                key = put_private_object(f"application/{application_id}/generated/{uuid.uuid4().hex}.pdf",
                                         result["pdf"], "application/pdf")
                inserted = connection.execute(documents.insert().values(application_id=application_id,
                    stage=record["stage"], sub_stage=record["sub_stage"], category=category,
                    file_name=filename, storage_key=key, mime_type="application/pdf",
                    size_bytes=len(result["pdf"]), sha256=result["sha256"], review_status="PENDING",
                    uploaded_by=user, uploaded_at=now()))
                issued.append({"id": inserted.inserted_primary_key[0], "category": category, "slot": slot,
                    "title": title, "file_name": filename, "sha256": result["sha256"], "language": data.document_language,
                    "sections": result["sections"], "page_count": result["page_count"], "signers": result["signers"],
                    "signer_roles": [person["key"] for person in result["signers"]], "signing_method": "MANUAL",
                    "stamp_rule": stamp, "estamp": bool(stamp and stamp["required"])})
            updated = dict(sanction, pack_revision=plan["revision"], separate_kfs=data.separate_kfs,
                           insurance_included=any(doc["slot"] == "insurance" for doc in issued),
                           pack_insurance_election_id=plan.get("insurance_election_id"))
            try:
                sanction_document_manifest({"sanction": dict(updated, document_mode="CONSOLIDATED_PACK",
                    document_language=data.document_language, document_ids=[doc["id"] for doc in issued]), "documents": issued})
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            save_issued_manifest(connection, record, current, updated, issued, data.document_language, user,
                                 reason, mode="CONSOLIDATED_PACK")
        audit_action(user, record, "CONSOLIDATED_SANCTION_ISSUED", request,
            old={"documents": issued_sanction_documents(state)}, new={"documents": issued}, reason=reason or None)
        return {"status": "PENDING_REVIEW", "documents": issued}

    @router.post("/cases/{application_id}/sanction/documents/generate")
    def generate_sanction_documents(application_id: int, data: dict, request: Request,
                                   user: int = Depends(actor_dependency)):
        from app.modules.los.public import load_document_context
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        language = data.get("document_language")
        if language not in ("English", "Telugu"):
            raise HTTPException(422, "Select the customer document language")
        state = read_state(application_id) or {}
        sanction = state.get("sanction") or {}
        if sanction.get("document_mode") == "CONSOLIDATED_PACK":
            raise HTTPException(409, "Re-issue the consolidated pack using its own generation action.")
        reissue_reason = data.get("reissue_reason")
        if reissue_reason is not None and (not isinstance(reissue_reason, str) or not 2 <= len(reissue_reason.strip()) <= 1000):
            raise HTTPException(422, "Enter a re-issue reason (2–1000 characters)")
        if (not sanction or sanction.get("customer_acceptance") or sanction.get("signdesk_execution")
                or (sanction.get("manual_signed_documents") and not reissue_reason) or date.today() > date.fromisoformat(sanction["valid_until"])):
            raise HTTPException(409, "An active sanction without signing activity is required")
        if sanction.get("document_mode") == "CONFIGURED_TEMPLATES" and issued_sanction_documents(state) and not reissue_reason:
            if language != sanction.get("document_language"):
                raise HTTPException(409, "Enter a re-issue reason to change the issued document language.")
            with database("los").connect() as connection:
                docs = table("los", "application_documents")
                for doc in issued_sanction_documents(state):
                    row = connection.execute(select(docs).where(docs.c.id == doc["id"],
                        docs.c.application_id == application_id)).mappings().one_or_none()
                    verify_manual_original(row, doc["sha256"])
            return {"documents": issued_sanction_documents(state), "status": "ALREADY_ISSUED"}
        try:
            require_locked_fee_match(state.get("fee_breakup"), calculate_fee_breakup(
                fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
            rendered = render_configured_sanction_documents(load_document_context(application_id, user),
                "EN" if language == "English" else "TE")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except PDFRendererUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        if not rendered or len({hashlib.sha256(content).hexdigest() for _, content in rendered}) != len(rendered):
            raise HTTPException(422, "Configured documents contain duplicate PDF content; review the approved templates.")
        documents = table("los", "application_documents")
        issued = []
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            if current.get("sanction") != sanction:
                raise HTTPException(409, "Sanction changed; refresh before issuing documents")
            for template, content in rendered:
                digest = hashlib.sha256(content).hexdigest()
                verify_pdf_integrity(content, digest)
                filename = f"{record['application_number']}-{template['doc_code'].replace('/', '-')}-{language}-v{template['version']}.pdf"
                key = put_private_object(f"application/{application_id}/generated/{uuid.uuid4().hex}_{filename}", content, "application/pdf")
                category = "KFS" if template["doc_code"] == "ABFPL/PL/LD-02" else "SANCTION_ORDER" if template["doc_code"] == "ABFPL/PL/LD-01" else "SANCTION_TEMPLATE"
                inserted = connection.execute(documents.insert().values(application_id=application_id,
                    stage=record["stage"], sub_stage=record["sub_stage"], category=category, file_name=filename,
                    storage_key=key, mime_type="application/pdf", size_bytes=len(content), sha256=digest,
                    review_status="VERIFIED", uploaded_by=user, uploaded_at=now(), reviewed_by=user,
                    reviewed_at=now(), review_remarks="Generated from approved template version"))
                issued.append({"id": inserted.inserted_primary_key[0], "category": category, "file_name": filename,
                    "sha256": digest, "doc_code": template["doc_code"], "title": template["title"],
                    "template_version_id": template["id"], "version": template["version"],
                    "language": language, "signer_roles": template["signers"],
                    "signing_method": template["signing_method"], "estamp": template["estamp"],
                    "requirement": template["requirement"], "workflow_configuration_id": template["workflow_configuration_id"],
                    "workflow_configuration_version": template["workflow_configuration_version"]})
            save_issued_manifest(connection, record, current, sanction, issued, language, user, reissue_reason,
                                 mode="CONFIGURED_TEMPLATES")
        audit_action(user, record, "SANCTION_DOCUMENTS_ISSUED", request, old={"documents": issued_sanction_documents(state), "manual_signed_documents": sanction.get("manual_signed_documents")},
                     new={"documents": issued}, reason=reissue_reason)
        return {"documents": issued}

    @router.post("/cases/{application_id}/sanction/documents/{source_id}/restore-original")
    def restore_sanction_original(application_id: int, source_id: int, request: Request,
                                  file: UploadFile = File(...), reason: str = Form(min_length=2, max_length=1000),
                                  user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        content = file.file.read(25 * 1024 * 1024 + 1)
        if len(content) > 25 * 1024 * 1024:
            raise HTTPException(413, "Original PDF must be at most 25 MB")
        if len(reason.strip()) < 2:
            raise HTTPException(422, "Enter a restoration reason")
        documents = table("los", "application_documents")
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            sanction = dict(current.get("sanction") or {})
            if (not sanction or sanction.get("customer_acceptance") or sanction.get("signdesk_execution")
                    or date.today() > date.fromisoformat(sanction["valid_until"])):
                raise HTTPException(409, "An active unaccepted sanction without vendor activity is required")
            if sanction.get("document_mode") == "CONFIGURED_TEMPLATES" or not issued_sanction_documents(current):
                raise HTTPException(409, "External pair import is only available to recover earlier issued legacy sanctions. Generate the configured approved documents.")

            source = next((doc for doc in issued_sanction_documents(current) if doc["id"] == source_id), None)
            row = connection.execute(select(documents).where(documents.c.id == source_id,
                documents.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            if (not source or not row or row["review_status"] not in {"PENDING", "VERIFIED"}
                    or source["sha256"] != row["sha256"]):
                raise HTTPException(409, "Original document record is not eligible for restoration")
            try:
                verify_pdf_integrity(content, source["sha256"])
            except ValueError:
                raise HTTPException(422, "Backup must be the exact original reviewed PDF (same SHA-256). Use re-issue for different content.") from None
            try:
                existing, _ = get_application_document(row["storage_key"])
                verify_pdf_integrity(existing, source["sha256"])
            except (OSError, ValueError):
                pass
            else:
                raise HTTPException(409, "Original is already available and valid; restoration is unnecessary")
            recovered_key = put_private_object(f"application/{application_id}/restored/{uuid.uuid4().hex}.pdf",
                                               content, "application/pdf")
            recovery = {"document_id": source_id, "sha256": source["sha256"],
                        "prior_storage_key_sha256": hashlib.sha256(row["storage_key"].encode()).hexdigest(),
                        "restored_by": user, "restored_at": now().isoformat(),
                        "reason": reason.strip()}
            # Preserve exact document identity, review, and signed-copy bindings.
            connection.execute(documents.update().where(documents.c.id == source_id).values(storage_key=recovered_key))
            sanction["original_restore_history"] = [*(sanction.get("original_restore_history") or []), recovery]
            connection.execute(state_table().update().where(state_table().c.application_id == application_id)
                .values(sanction=sanction, updated_by=user, updated_at=now()))
        audit_action(user, record, "SANCTION_ORIGINAL_RESTORED", request, new={"document_id":source_id,
                     "sha256":source["sha256"]}, reason=reason.strip())
        return {"status":"RESTORED", "document_id":source_id, "sha256":source["sha256"]}

    @router.post("/cases/{application_id}/sanction/documents/import-originals")
    def import_sanction_originals(application_id: int, request: Request,
                                  sanction_order: UploadFile = File(...), kfs: UploadFile = File(...),
                                  document_language: str = Form(pattern="^(English|Telugu)$"),
                                  approval_reference: str = Form(min_length=2, max_length=500),
                                  reason: str = Form(min_length=2, max_length=1000),
                                  confirm_approved: bool = Form(default=False),
                                  user: int = Depends(actor_dependency)):
        """Issue an externally approved, application-specific unsigned PDF pair for physical signing."""
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        if not confirm_approved or len(approval_reference.strip()) < 2 or len(reason.strip()) < 2:
            raise HTTPException(422, "Confirm the company-approved original formats, current sanction terms and approval reference")
        prepared = []
        for category, upload in (("SANCTION_ORDER", sanction_order), ("KFS", kfs)):
            content = upload.file.read(25 * 1024 * 1024 + 1)
            if len(content) > 25 * 1024 * 1024:
                raise HTTPException(413, "Each original PDF must be at most 25 MB")
            digest = hashlib.sha256(content).hexdigest()
            try:
                verify_pdf_integrity(content, digest)
            except ValueError as exc:
                raise HTTPException(422, f"{category}: {exc}") from None
            prepared.append((category, content, digest))
        if prepared[0][2] == prepared[1][2]:
            raise HTTPException(422, "Separate Sanction Order and KFS PDFs are required")
        documents = table("los", "application_documents")
        issued = []
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            sanction = current.get("sanction") or {}
            if sanction.get("document_mode") == "CONSOLIDATED_PACK":
                raise HTTPException(409, "Re-issue the consolidated pack using its own generation action.")
            if (not sanction or sanction.get("customer_acceptance") or sanction.get("signdesk_execution")
                    or date.today() > date.fromisoformat(sanction["valid_until"])):
                raise HTTPException(409, "An active unaccepted sanction without vendor activity is required")
            try:
                require_locked_fee_match(current.get("fee_breakup"), calculate_fee_breakup(
                    fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
            except ValueError:
                raise HTTPException(409, "Sanction fees changed; obtain re-approval before importing original PDFs") from None
            # Never reuse a prior signed copy as the new unsigned source, including superseded uploads.
            signed_hashes = set(connection.execute(select(documents.c.sha256).where(
                documents.c.application_id == application_id, documents.c.category == "SANCTION_SIGNED_COPY")).scalars())
            if any(digest in signed_hashes for _, _, digest in prepared):
                raise HTTPException(422, "Upload the original unsigned company-approved PDFs, not previous signed copies")
            for category, content, digest in prepared:
                filename = f"{record['application_number']}-{category}-{document_language}.pdf"
                key = put_private_object(f"application/{application_id}/external/{uuid.uuid4().hex}.pdf", content, "application/pdf")
                inserted = connection.execute(documents.insert().values(application_id=application_id,
                    stage=record["stage"], sub_stage=record["sub_stage"], category=category, file_name=filename,
                    storage_key=key, mime_type="application/pdf", size_bytes=len(content), sha256=digest,
                    review_status="PENDING", uploaded_by=user, uploaded_at=now()))
                issued.append({"id":inserted.inserted_primary_key[0], "category":category, "file_name":filename,
                    "sha256":digest, "title":"Sanction Order" if category=="SANCTION_ORDER" else "Key Facts Statement (KFS)",
                    "language":document_language, "source":"EXTERNAL_APPROVED_PDF",
                    "approval_reference":approval_reference.strip()})
            save_issued_manifest(connection, record, current, sanction, issued, document_language, user,
                                 reason, mode="EXTERNAL_APPROVED_PDFS", external_reference=approval_reference.strip())
        audit_action(user, record, "SANCTION_EXTERNAL_ORIGINALS_ISSUED", request,
                     new={"documents":issued,"approval_reference":approval_reference.strip()}, reason=reason.strip())
        return {"documents":issued, "status":"PENDING_REVIEW"}

    @router.post("/cases/{application_id}/sanction/documents/{source_id}/signed-copy")
    def upload_sanction_signed_copy(application_id: int, source_id: int, request: Request,
                                   file: UploadFile = File(...), document_language: str | None = None,
                                   confirm_upload: bool = Form(False), original_sha256: str | None = Form(None),
                                   stamp_reference: str | None = Form(None, max_length=160),
                                   user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        content = file.file.read(25 * 1024 * 1024 + 1)
        if len(content) > 25 * 1024 * 1024:
            raise HTTPException(413, "Signed PDF must be at most 25 MB")
        digest = hashlib.sha256(content).hexdigest()
        try:
            verify_pdf_integrity(content, digest)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        documents = table("los", "application_documents")
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            sanction = dict(current.get("sanction") or {})
            if (not sanction or sanction.get("customer_acceptance") or sanction.get("signdesk_execution")
                    or not sanction_documents_reviewed(current) or date.today() > date.fromisoformat(sanction["valid_until"])):
                raise HTTPException(409, "Active reviewed sanction without a vendor request is required")
            require_current_consolidated_issue(application_id, sanction)
            language = sanction.get("manual_document_language") or sanction.get("document_language") or document_language
            if document_language and document_language != language:
                raise HTTPException(409, "Manual signing language is already locked")
            try:
                pair = manual_pair(current, language)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            source = next((doc for doc in pair if doc["id"] == source_id), None)
            prior_original_hashes = {doc.get("sha256") for doc in current.get("documents") or []
                                     if doc.get("category") in {"SANCTION_ORDER", "KFS", "SANCTION_TEMPLATE"}}
            if source and source.get("signing_method") not in (None, "MANUAL", "BOTH"):
                raise HTTPException(409, "This document is configured for digital signing only.")
            if sanction.get("document_mode") == "CONSOLIDATED_PACK" and source:
                if not confirm_upload:
                    raise HTTPException(422, "Confirm all required signatures and stamp evidence before the upload.")
                if source["estamp"] and not (stamp_reference or "").strip():
                    raise HTTPException(422, "Enter the verified physical stamp reference for this agreement.")
            if not source or digest in prior_original_hashes:
                raise HTTPException(422, "Upload a signed version of a current reviewed PDF, not the original")
            superseded_hashes = {copy.get("sha256") for entry in sanction.get("document_issue_history") or []
                                 for copy in (entry.get("manual_signed_documents") or {}).values()}
            retired = connection.execute(select(documents.c.id).where(
                documents.c.application_id == application_id,
                documents.c.category.in_(("SANCTION_SIGNED_COPY", "SANCTION_ORDER", "KFS", "SANCTION_TEMPLATE")),
                documents.c.sha256 == digest,
                documents.c.review_status.in_(("SUPERSEDED", "REJECTED"))).limit(1)).first()
            if digest in superseded_hashes or retired:
                raise HTTPException(422, "This PDF belongs to a superseded or rejected issue; sign the current reviewed PDF")
            original = connection.execute(select(documents).where(
                documents.c.id == source_id, documents.c.application_id == application_id
            ).with_for_update()).mappings().one_or_none()
            original_content = verify_manual_original(original, source["sha256"])
            try:
                page_count = verify_signed_page_count(original_content, content,
                    stamp_required=source.get("estamp", source["category"] == "KFS"))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            if confirm_upload and original_sha256 != source["sha256"]:
                raise HTTPException(409, "The reviewed original changed. Download and compare the current PDF before uploading.")
            copies = dict(sanction.get("manual_signed_documents") or {})
            if any(key != str(source_id) and item["sha256"] == digest for key, item in copies.items()):
                raise HTTPException(422, "Each reviewed document requires its own signed PDF")
            filename = f"{record['application_number']}-signed-{source_id}-{digest[:10]}.pdf"
            key = put_private_object(f"application/{application_id}/signed/{uuid.uuid4().hex}_{filename}", content, "application/pdf")
            inserted = connection.execute(documents.insert().values(application_id=application_id,
                stage=record["stage"], sub_stage=record["sub_stage"], category="SANCTION_SIGNED_COPY",
                file_name=filename, storage_key=key, mime_type="application/pdf", size_bytes=len(content),
                sha256=digest, review_status="PENDING", uploaded_by=user, uploaded_at=now()))
            copy = {"id": inserted.inserted_primary_key[0], "category": "SANCTION_SIGNED_COPY",
                    "file_name": filename, "sha256": digest, "source_document_id": source_id,
                    "source_sha256": source["sha256"], "title": source.get("title", source["category"]),
                    "page_count": page_count}
            if sanction.get("document_mode") == "CONSOLIDATED_PACK" and source["estamp"]:
                copy["stamp_reference"] = stamp_reference.strip()
            if confirm_upload:
                copy["uploader_attestation"] = {"actor_id": user, "at": now().isoformat(),
                    "source_sha256": source["sha256"], "signed_sha256": digest,
                    "all_required_signatures_and_stamp_verified": True}
            previous = copies.get(str(source_id))
            if previous:
                connection.execute(documents.update().where(
                    documents.c.id == previous["id"], documents.c.application_id == application_id,
                    documents.c.category == "SANCTION_SIGNED_COPY").values(
                    review_status="REJECTED", reviewed_by=user, reviewed_at=now(),
                    review_remarks="Superseded by a newer signed-copy upload"))
            copies[str(source_id)] = copy
            sanction["manual_signed_documents"] = copies
            sanction["manual_document_language"] = language
            connection.execute(state_table().update().where(state_table().c.application_id == application_id)
                .values(sanction=sanction, updated_by=user, updated_at=now()))
        audit_action(user, record, "SANCTION_SIGNED_COPY_UPLOADED", request, new=copy)
        # Reuse the independent acceptance gate, including all original hashes,
        # fee lock, blocking queries and stage ownership. Legacy clients may
        # continue to upload then explicitly verify later.
        if confirm_upload and set(copies) == {str(doc["id"]) for doc in pair} and all(
                (item.get("uploader_attestation") or {}).get("actor_id") == user
                and item["uploader_attestation"].get("source_sha256") == item.get("source_sha256")
                and item["uploader_attestation"].get("signed_sha256") == item.get("sha256")
                and item["uploader_attestation"].get("all_required_signatures_and_stamp_verified") is True
                for item in copies.values()):
            try:
                accepted = customer_acceptance(application_id, AcceptanceInput(
                    mode="SIGNED_COPY", accepted_at=now(), document_language=language,
                    confirm_manual=True, verified_signed_documents={str(item["id"]): item["sha256"] for item in copies.values()},
                    confirmed_manual_signers=[f"{doc['id']}:{role}" for doc in pair for role in doc.get("signer_roles", [])]),
                    request, user)
                return copy | accepted
            except HTTPException as exc:
                # Upload is committed; do not report that the stage moved when
                # a separate acceptance gate blocked the transition.
                return copy | {"status": "UPLOADED_ACCEPTANCE_BLOCKED",
                    "message": exc.detail if isinstance(exc.detail, str) else
                    "Signed files saved. Review the acceptance requirements and retry."}
        return copy

    @router.post("/cases/{application_id}/sanction/documents/review")
    def review_sanction_documents(application_id: int, data: SanctionDocumentReviewInput, request: Request,
                                  user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            sanction = dict(current.get("sanction") or {})
            if sanction.get("customer_acceptance"):
                raise HTTPException(409, "Customer acceptance is already recorded")
            require_current_consolidated_issue(application_id, sanction)
            try:
                manifest = sanction_document_manifest(current)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            if manifest != data.documents:
                raise HTTPException(409, "Document versions changed or review is incomplete; refresh and review the issued PDFs")
            documents = table("los", "application_documents")
            rows = connection.execute(select(documents).where(
                documents.c.application_id == application_id,
                documents.c.id.in_([int(doc_id) for doc_id in manifest]))).mappings().all()
            if len(rows) != len(manifest):
                raise HTTPException(409, "An issued document record is missing")
            for row in rows:
                verify_manual_original(row, manifest[str(row["id"])])
                if row["review_status"] == "PENDING":
                    connection.execute(documents.update().where(documents.c.id == row["id"]).values(
                        review_status="VERIFIED", reviewed_by=user, reviewed_at=now(),
                        review_remarks="Officer verified issued PDF and sanction terms"))
            review = {"documents": manifest, "reviewed_by": user, "reviewed_at": now().isoformat(),
                      "remarks": data.remarks}
            sanction["document_review"] = review
            steps = dict(current.get("step_state") or {})
            steps["Sanction Order + KFS"] = "Completed"
            connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                sanction=sanction, step_state=steps, updated_by=user, updated_at=now()))
        audit_action(user, record, "SANCTION_DOCUMENTS_REVIEWED", request, new=review, reason=data.remarks)
        return {"status": "VERIFIED", "review": review}

    @router.post("/cases/{application_id}/sanction/reapproval")
    def request_sanction_reapproval(application_id: int, data: SanctionInput, request: Request,
                                    user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        state = read_state(application_id) or {}
        sanction = state.get("sanction") or {}
        if not sanction.get("valid_until") or date.today() <= date.fromisoformat(sanction["valid_until"]):
            raise HTTPException(409, "Only an expired sanction can be sent for re-approval")
        void_expired_sanction_number(application_id)
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            steps = dict(current.get("step_state") or {})
            steps["Customer Acceptance"] = "Pending"
            steps["Sanction Decision"] = "In Progress"
            connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                step_state=steps, updated_by=user, updated_at=now()))
            transition(connection, record, user, "Sanction", "Sanction Decision", "Sanction Re-Approval Required", data.remarks)
        audit_action(user, record, "SANCTION_REAPPROVAL_REQUESTED", request,
            old={"valid_until": sanction["valid_until"]}, new={"stage": "Sanction", "step": "Sanction Decision"}, reason=data.remarks)
        notify_step(user, record, "Sanction Decision")
        return {"status": "REAPPROVAL_REQUIRED", "stage": "Sanction", "step": "Sanction Decision"}

    @router.post("/cases/{application_id}/sanction/signdesk/start")
    def start_signdesk(application_id: int, data: SignDeskStartInput, request: Request,
                       user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        state = read_state(application_id) or {}
        sanction = state.get("sanction") or {}
        if sanction.get("document_mode") in {"EXTERNAL_APPROVED_PDFS", "CONSOLIDATED_PACK"}:
            raise HTTPException(409, "These issued originals require manual signing")
        requires_stamp = not issued_sanction_documents(state) or any(doc.get("estamp", doc["category"] == "KFS") for doc in issued_sanction_documents(state))
        config = signdesk_configuration(record["product_code"], require_stamp=requires_stamp)
        if not config["start_ready"]:
            blockers = [check["name"] + " (" + check["status"] + ")"
                        for check in config["configuration_checks"] if check["status"] != "CONFIGURED"]
            raise HTTPException(409, "SignDesk UAT not ready: " + (", ".join(blockers) or config["message"]))
        if not data.confirm_uat:
            raise HTTPException(409, "Explicitly confirm sandbox execution with test customer data")
        if requires_stamp and data.execution_state not in config["configured_execution_states"]:
            raise HTTPException(422, "No approved KFS vendor category configured for this state and product")
        if not sanction or sanction.get("customer_acceptance") or date.today() > date.fromisoformat(sanction["valid_until"]):
            raise HTTPException(409, "An active unaccepted sanction is required")
        try:
            pair = manual_pair(state, data.document_language)
            require_locked_fee_match(state.get("fee_breakup"), calculate_fee_breakup(
                fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
            if sanction.get("manual_signed_documents"):
                raise ValueError("Manual signing already started")
            configured = sanction.get("document_mode") == "CONFIGURED_TEMPLATES"
            if configured and (not pair or any(doc.get("signing_method") not in ("DIGITAL", "BOTH") for doc in pair)):
                raise ValueError("One or more documents require manual signing.")
            if configured and requires_stamp:
                raise ValueError("Configured Sanction eStamp requires a documented document-specific stamp workflow.")
            mapped = sanction.get("document_mode") in ("APPROVED_TEMPLATES", "CONFIGURED_TEMPLATES")
            from app.modules.los.public import load_document_context
            people = load_document_context(application_id, user)["signers"] if mapped else []
            sources = {}
            docs = table("los", "application_documents")
            with database("los").connect() as connection:
                for doc in pair:
                    row = connection.execute(select(docs).where(docs.c.id == doc["id"],
                        docs.c.application_id == application_id)).mappings().one_or_none()
                    if not row or row["review_status"] != "VERIFIED" or row["sha256"] != doc["sha256"]:
                        raise ValueError("Reviewed document unavailable")
                    content, _ = get_application_document(row["storage_key"])
                    verify_source(content, doc["sha256"])
                    sources[f"DOC-{doc['id']}" if mapped else doc["category"]] = content
            company, category, position = signdesk_uat_inputs(record["product_code"], data.execution_state, require_stamp=requires_stamp)
            borrower = record["customer_details"]
            reference = "AYO-" + hashlib.sha256(f"{application_id}:{sanction['approved_at']}".encode()).hexdigest()[:32]
            kfs = [doc for doc in pair if doc["category"] == "KFS"]
            if len(kfs) > 1:
                raise ValueError("Multiple KFS sources")
            kfs_key = (f"DOC-{kfs[0]['id']}" if mapped else "KFS") if kfs else None
            stamp = None
            if kfs_key and requires_stamp:
                amount = approved_kfs_stamp_amount(data.execution_state, sanction["amount"])
                stamp = stamp_payload(reference+"-STAMP", sources[kfs_key], borrower, data.execution_state,
                                      amount, category, sanction["amount"], company)
            def build_sign():
                if mapped:
                    return mapped_sign_payload(reference+"-SIGN", sources, pair, people, position)
                return sign_payload(reference+"-SIGN", sources, borrower, position)
            sign = build_sign()
            individual_payloads = [mapped_sign_payload(reference+f"-D{doc['id']}", sources, [doc], people, position)
                                   for doc in pair] if configured else []
            payload_hash = hashlib.sha256(json.dumps({"stamp":stamp,"sign":sign}, sort_keys=True).encode()).hexdigest()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except (KeyError, TypeError, OSError, ArithmeticError):
            raise HTTPException(422, "Check approved stamp rules, signer email/mobile, signature coordinates and reviewed PDFs") from None

        def checkpoint(expected, updated):
            with database("los").begin() as connection:
                current = ensure_state(connection, record, user)
                current_sanction = dict(current.get("sanction") or {})
                if current_sanction.get("customer_acceptance") or current_sanction.get("signdesk_execution") != expected:
                    raise HTTPException(409, "Execution changed; reload before continuing")
                if {k:v for k,v in current_sanction.items() if k != "signdesk_execution"} != {k:v for k,v in sanction.items() if k != "signdesk_execution"}:
                    raise HTTPException(409, "Sanction changed; reconcile with SignDesk")
                current_sanction["signdesk_execution"] = updated
                connection.execute(state_table().update().where(state_table().c.application_id == application_id)
                    .values(sanction=current_sanction, updated_by=user, updated_at=now()))

        if configured:
            if sanction.get("signdesk_execution"):
                raise HTTPException(409, "Existing requests must be reconciled; duplicate requests are blocked.")
            progress = {"provider": "SIGNDESK", "environment": "UAT", "status": "SIGN_SUBMITTING",
                "reference": reference, "language": data.document_language,
                "source_document_ids": [doc["id"] for doc in pair], "requests": [], "signers": []}
            checkpoint(None, progress)
            for doc, payload in zip(pair, individual_payloads):
                try:
                    result = signdesk_sign(payload)
                except (ValueError, RuntimeError):
                    checkpoint(progress, dict(progress, status="SIGN_RECONCILE",
                        reconciliation_reference=payload["reference_id"]))
                    raise HTTPException(409, "A document request was not confirmed. Reconcile its reference; do not resend blindly.") from None
                updated = dict(progress, requests=[*progress["requests"], {
                    "source_document_id": doc["id"], "reference": payload["reference_id"],
                    "docket_id": result["docket_id"], "status": "SIGNING_PENDING"}],
                    signers=[*progress["signers"], *result["signers"]])
                checkpoint(progress, updated)
                progress = updated
            checkpoint(progress, dict(progress, status="SIGNING_PENDING"))
            audit_action(user, record, "SIGNDESK_UAT_REQUESTED", request,
                         new={"reference": reference, "requests": progress["requests"]})
            return {"status": "SIGNING_PENDING", "requests": progress["requests"]}

        existing = sanction.get("signdesk_execution")
        if existing:
            if existing.get("status") != "STAMP_PENDING" or existing.get("payload_hash") != payload_hash:
                raise HTTPException(409, "Existing SignDesk request must be reconciled; duplicate request blocked")
        progress = {"provider": "SIGNDESK", "environment": "UAT", "status": "STAMP_SUBMITTING" if stamp else "SIGN_SUBMITTING",
                    "reference": reference, "language": data.document_language,
                    "execution_state": data.execution_state, "payload_hash": payload_hash,
                    "source_document_ids": [d["id"] for d in pair]}
        if stamp:
            progress.update(stamp_reference=stamp["reference_id"], stamp_amount=str(stamp["stamp_amount"]))
        checkpoint(existing, progress)
        if stamp:
            try:
                result = signdesk_stamp(stamp)
            except (ValueError, RuntimeError):
                checkpoint(progress, dict(progress, status="STAMP_RECONCILE"))
                raise HTTPException(409, "Stamp request not confirmed. Reconcile the reference in SignDesk; do not create another request.") from None
            if result["status"] == "STAMP_PENDING":
                checkpoint(progress, dict(progress, status="STAMP_PENDING", provider_code=result["code"]))
                return {"status": "STAMP_PENDING"}
            try:
                stamped = result.pop("pdf")
                key = put_private_object(f"application/{application_id}/signdesk/{reference}-stamped-kfs.pdf", stamped, "application/pdf")
                sources[kfs_key] = stamped
                sign = build_sign()
            except Exception:
                checkpoint(progress, dict(progress, status="STAMP_RECONCILE"))
                raise HTTPException(409, "Stamp issued but local processing failed; reconcile before signing") from None
            pending = dict(progress, status="SIGN_SUBMITTING", stamp_transaction_id=result["transaction_id"],
                           stamp_paper_number=result["stamp_paper_number"], stamped_storage_key=key,
                           stamped_sha256=hashlib.sha256(stamped).hexdigest(), sign_reference=sign["reference_id"])
        else:
            pending = dict(progress, sign_reference=sign["reference_id"])
        checkpoint(progress, pending)
        try:
            signed = signdesk_sign(sign)
        except (ValueError, RuntimeError):
            checkpoint(pending, dict(pending, status="SIGN_RECONCILE"))
            raise HTTPException(409, "Signing request not confirmed. Reconcile the reference in SignDesk; no duplicate request was sent.") from None
        updated = dict(pending, status="SIGNING_PENDING", docket_id=signed["docket_id"], signers=signed["signers"])
        checkpoint(pending, updated)
        audit_action(user, record, "SIGNDESK_UAT_REQUESTED", request, new={"reference": reference,
            "status": "SIGNING_PENDING", "docket_id": signed["docket_id"]})
        return {"status": "SIGNING_PENDING", "docket_id": signed["docket_id"]}

    @router.get("/cases/{application_id}/sanction/signdesk/invitations")
    def signdesk_invitations(application_id: int, response: Response, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        response.headers["Cache-Control"] = "no-store"
        execution = ((read_state(application_id) or {}).get("sanction") or {}).get("signdesk_execution") or {}
        return {"status": execution.get("status"), "signers": execution.get("signers", []),
                "message": "Provider status and signed PDF retrieval require the documented authenticated API; no completion inferred."}

    @router.get("/cases/{application_id}/sanction/signdesk/stamped-kfs")
    def download_signdesk_stamped_kfs(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        execution = ((read_state(application_id) or {}).get("sanction") or {}).get("signdesk_execution") or {}
        if not execution.get("stamped_storage_key"):
            raise HTTPException(404, "Stamped KFS not yet available")
        try:
            content, _ = get_private_object(execution["stamped_storage_key"])
            verify_source(content, execution["stamped_sha256"])
        except Exception:
            raise HTTPException(409, "Stored stamped PDF failed integrity checks") from None
        return Response(content, media_type="application/pdf",
                        headers={"Content-Disposition": "attachment; filename=uat-stamped-kfs.pdf",
                                 "Cache-Control": "no-store"})

    @router.post("/cases/{application_id}/acceptance")
    def customer_acceptance(application_id: int, data: AcceptanceInput, request: Request,
                            user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "Customer Acceptance")
        require_sanction_permission(record, user, "acceptance", "Customer Acceptance")
        state = read_state(application_id)
        sanction = (state or {}).get("sanction") or {}
        if not sanction: raise HTTPException(409, "Approved sanction order is required")
        if sanction.get("signdesk_execution"):
            raise HTTPException(409, "SignDesk request is pending verification; acceptance is blocked until signed PDFs are verified")
        if not sanction_documents_reviewed(state):
            raise HTTPException(409, "Review and verify the issued Sanction Order and KFS before customer acceptance")
        if date.today() > date.fromisoformat(sanction["valid_until"]):
            void_expired_sanction_number(application_id)
            raise HTTPException(409, "Sanction has expired; return it for fresh maker-checker re-approval")
        if data.accepted_at.date() > date.today(): raise HTTPException(422, "Acceptance date cannot be in the future")
        if sanction.get("document_mode") == "CONSOLIDATED_PACK":
            require_consolidated_election(application_id, sanction.get("pack_insurance_election_id"))
        acceptance = {"mode": data.mode, "accepted_at": data.accepted_at.isoformat(), "recorded_by": user,
            "customer_reference": data.customer_reference}
        execution_outputs = []
        if data.mode == "ESIGN":
            if sanction.get("document_mode") in {"EXTERNAL_APPROVED_PDFS", "CONSOLIDATED_PACK"}:
                raise HTTPException(409, "These issued originals require manual signing")
            if sanction.get("manual_signed_documents"):
                raise HTTPException(409, "Manual signing already started")
            config = signdesk_configuration(record["product_code"], require_stamp=any(
                doc.get("estamp", doc["category"] == "KFS") for doc in issued_sanction_documents(state)))
            if not config["ready"]:
                raise HTTPException(409, config["message"])
            if not data.confirm_mock:
                raise HTTPException(422, "Explicit confirmation of test-only simulation is required")
            try:
                pair = manual_pair(state, data.document_language)
                if not pair or any(doc.get("signing_method") not in (None, "DIGITAL", "BOTH") for doc in pair):
                    raise ValueError("One or more documents require manual signing.")
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            if sanction.get("document_mode") in {"CONFIGURED_TEMPLATES", "CONSOLIDATED_PACK"}:
                expected = {f"{doc['id']}:{role}" for doc in pair for role in doc["signer_roles"]}
                if not expected or set(data.confirmed_mock_signers) != expected:
                    raise HTTPException(422, "Confirm the test simulation for every required signer.")
                acceptance["confirmed_test_signers"] = sorted(expected)
            # Read and verify original, immutable reviewed PDFs before any execution.
            docs = table("los", "application_documents")
            sources = []
            with database("los").connect() as connection:
                for doc in pair:
                    row = connection.execute(select(docs).where(docs.c.id == doc["id"],
                        docs.c.application_id == application_id)).mappings().one_or_none()
                    if not row or row["sha256"] != doc["sha256"] or row["review_status"] != "VERIFIED":
                        raise HTTPException(409, "Reviewed source document is not verified")
                    try:
                        content, _ = get_application_document(row["storage_key"])
                        verify_source(content, doc["sha256"])
                    except Exception:
                        raise HTTPException(409, "Reviewed source PDF failed integrity checks") from None
                    sources.append((doc, content))
            outcomes = record["product_configuration"].get("integration_mock") or {}
            execution_ref = f"{application_id}:sanction:{sanction.get('approved_at')}:{data.document_language}"
            try:
                for doc, content in sources:
                    stamp_reference = None
                    if doc.get("estamp", doc["category"] == "KFS"):
                        stamp = request_estamp({"idempotency_key": f"{execution_ref}:{doc['sha256']}:stamp",
                            "document_type": "KFS"}, outcome=outcomes.get("estamp", "success"))
                        if stamp["status"] != "SUCCESS":
                            raise HTTPException(409, "Mock e-stamp did not complete; no acceptance recorded")
                        stamp_reference = stamp["reference"]
                        content = mock_stamp_pdf(content, stamp_reference)
                    signing_hash = hashlib.sha256(content).hexdigest()
                    signed = create_esign_request({"idempotency_key": f"{execution_ref}:{doc['sha256']}:esign",
                        "document_sha256": signing_hash}, outcome=outcomes.get("esign", "success"))
                    if signed["status"] != "SUCCESS":
                        raise HTTPException(409, "Mock e-sign did not complete for both PDFs; no acceptance recorded")
                    content = mock_sign_pdf(content, signed["reference"])
                    execution_outputs.append((doc, content, stamp_reference, signed["reference"], signing_hash))
            except (ValueError, RuntimeError):
                raise HTTPException(409, "Test execution failed; check integration configuration") from None
            acceptance.update(provider="MOCK", simulated=True, document_language=data.document_language)
        elif data.mode == "OTP":
            raise HTTPException(422, "OTP alone is not signed-document evidence")
        else:
            if not data.confirm_manual:
                raise HTTPException(422, "Confirm verification of all required signatures and applicable stamps")
            try:
                pair = manual_pair(state, data.document_language)
                if any(doc.get("signing_method") not in (None, "MANUAL", "BOTH") for doc in pair):
                    raise ValueError("One or more documents require digital signing.")
                manual_copies = validate_manual_copies(pair, sanction.get("manual_signed_documents") or {})
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            if sanction.get("document_mode") in {"CONFIGURED_TEMPLATES", "CONSOLIDATED_PACK"}:
                expected = {f"{doc['id']}:{role}" for doc in pair for role in doc["signer_roles"]}
                if not expected or set(data.confirmed_manual_signers) != expected:
                    raise HTTPException(422, "Verify every required signer against the signed PDFs.")
                acceptance["verified_signers"] = sorted(expected)
                if sanction.get("document_mode") == "CONSOLIDATED_PACK":
                    for source in pair:
                        copy = (sanction.get("manual_signed_documents") or {})[str(source["id"])]
                        attest = copy.get("uploader_attestation") or {}
                        if (attest.get("source_sha256") != source["sha256"] or attest.get("signed_sha256") != copy["sha256"]
                                or attest.get("all_required_signatures_and_stamp_verified") is not True
                                or (source["estamp"] and not copy.get("stamp_reference"))):
                            raise HTTPException(409, "Complete the uploader attestation and applicable stamp evidence.")
            if data.verified_signed_documents != {str(copy["id"]): copy["sha256"] for copy in manual_copies}:
                raise HTTPException(409, "Signed copies changed or were not individually verified; reload and review each PDF")
            acceptance.update(document_language=data.document_language, verified_by=user,
                              verified_at=now().isoformat(), signed_documents=manual_copies)
        proposed_fee = calculate_fee_breakup(fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"]))
        preview = state.get("fee_breakup") or {}
        try:
            require_locked_fee_match(preview, proposed_fee)
        except ValueError:
            raise HTTPException(409, {"message":"KFS fee breakup changed. Request maker-checker approval and re-issue the KFS before customer acceptance.",
                "kfs_fee_breakup":preview,"current_fee_breakup":proposed_fee})
        requirements = table("los", "loan_requirement")
        with database("los").begin() as connection:
            row = connection.execute(select(requirements.c.product_fields).where(requirements.c.application_id == application_id).with_for_update()).scalar_one()
            fields = dict(row or {})
            fields.update({"sanctioned_amount": sanction["amount"], "annual_interest_rate": sanction["annual_interest_rate"],
                "sanctioned_tenure_months": sanction["tenure_months"], "sanction_fee_breakup": proposed_fee,
                "sanction_fee_breakup_locked_at": now().isoformat(), "sanction_fee_breakup_kfs_reissue_required": False})
            connection.execute(requirements.update().where(requirements.c.application_id == application_id).values(product_fields=fields))
            current = ensure_state(connection, record, user)
            current_sanction = current.get("sanction") or {}
            if current_sanction.get("customer_acceptance"):
                raise HTTPException(409, "Customer acceptance already recorded")
            if current_sanction != sanction or not sanction_documents_reviewed(current):
                raise HTTPException(409, "Sanction or review changed; refresh before acceptance")
            saved_documents = []
            if sanction.get("document_mode") in {"CONFIGURED_TEMPLATES", "CONSOLIDATED_PACK"}:
                documents = table("los", "application_documents")
                for doc in issued_sanction_documents(current):
                    original = connection.execute(select(documents).where(documents.c.id == doc["id"],
                        documents.c.application_id == application_id).with_for_update()).mappings().one_or_none()
                    verify_manual_original(original, doc["sha256"])
            if data.mode == "SIGNED_COPY":
                documents = table("los", "application_documents")
                for source in pair:
                    original = connection.execute(select(documents).where(
                        documents.c.id == source["id"], documents.c.application_id == application_id).with_for_update()).mappings().one_or_none()
                    verify_manual_original(original, source["sha256"])
                    # Older reviews recorded the exact manifest without promoting the row.
                    # The current authorized officer verifies that reviewed original again.
                    if original["review_status"] == "PENDING":
                        connection.execute(documents.update().where(documents.c.id == source["id"]).values(
                            review_status="VERIFIED", reviewed_by=user, reviewed_at=now(),
                            review_remarks="Reverified legacy reviewed original during manual acceptance"))
                for copy in manual_copies:
                    row = connection.execute(select(documents).where(
                        documents.c.id == copy["id"], documents.c.application_id == application_id,
                        documents.c.category == "SANCTION_SIGNED_COPY").with_for_update()).mappings().one_or_none()
                    try:
                        if not row or row["sha256"] != copy["sha256"] or row["review_status"] != "PENDING":
                            raise ValueError("Signed copy unavailable")
                        content, _ = get_application_document(row["storage_key"])
                        verify_pdf_integrity(content, copy["sha256"])
                    except Exception as exc:
                        raise HTTPException(409, "Signed copy failed integrity verification") from exc
                    connection.execute(documents.update().where(documents.c.id == copy["id"]).values(
                        review_status="VERIFIED", reviewed_by=user, reviewed_at=now(),
                        review_remarks="Officer verified all required signatures and applicable stamp evidence"))
                saved_documents.extend(manual_copies)
            if execution_outputs:
                documents = table("los", "application_documents")
                for source, content, stamp_reference, sign_reference, signing_hash in execution_outputs:
                    digest = hashlib.sha256(content).hexdigest()
                    label = f"{source['category']}_MOCK_SIGNED"
                    filename = f"{record['application_number']}-{label.lower()}-{digest[:10]}.pdf"
                    key = put_private_object(f"application/{application_id}/mock-execution/{uuid.uuid4().hex}_{filename}",
                                             content, "application/pdf")
                    inserted = connection.execute(documents.insert().values(application_id=application_id,
                        stage=record["stage"], sub_stage=record["sub_stage"], category=label, file_name=filename,
                        storage_key=key, mime_type="application/pdf", size_bytes=len(content), sha256=digest,
                        review_status="PENDING", uploaded_by=user, uploaded_at=now(),
                        review_remarks="MOCK only - not legally stamped or signed"))
                    saved_documents.append({"id": inserted.inserted_primary_key[0], "category": label,
                        "file_name": filename, "sha256": digest, "source_document_id": source["id"],
                        "source_sha256": source["sha256"], "esign_input_sha256": signing_hash,
                        "stamp_reference": stamp_reference, "sign_reference": sign_reference, "mode": "MOCK"})
                acceptance["execution_documents"] = saved_documents
                acceptance["provider_reference"] = saved_documents[0]["sign_reference"]
            steps = dict(current.get("step_state") or {})
            steps["Customer Acceptance"] = "Completed"
            next_step = "Agreement Generation"
            handoff = {}
            if sanction.get("document_mode") == "CONSOLIDATED_PACK":
                from app.modules.los.public import current_revision
                if sanction.get("pack_revision") != current_revision(application_id):
                    raise HTTPException(409, "Case data changed. Re-issue and sign the current pack.")
                target_stage, target_step = step_by_label(record, "eNACH Mandate")
                if not target_step or target_stage.get("label") != "Post-Ops":
                    raise HTTPException(409, "Enable the Post-Ops mandate step before accepting the pack.")
                if current.get("agreement") or current.get("esign") or current.get("enach"):
                    raise HTTPException(409, "Resolve earlier agreement and mandate evidence before accepting the new pack.")
                frozen_schedule = sanction.get("schedule") or {}
                if not frozen_schedule.get("schedule"):
                    raise HTTPException(409, "Approved repayment schedule is required.")
                next_step = "eNACH Mandate"
                for label in ("Agreement Generation", "Agreement Verification", "eSign"):
                    steps[label] = "Completed"
                steps[next_step] = "In Progress"
                handoff = {"agreement": {"mode": "CONSOLIDATED_SANCTION", "schedule": frozen_schedule,
                    "verified_by": user, "verified_at": now().isoformat(), "source_document_ids": sanction["document_ids"]},
                    "esign": {"status": "SUCCESS", "mode": "MANUAL", "source": "CONSOLIDATED_SANCTION"},
                    "postops_maker_id": user}
            else:
                steps[next_step] = "In Progress"
            connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                sanction=dict(sanction, customer_acceptance=acceptance), fee_breakup=proposed_fee,
                documents=[*(current.get("documents") or []), *saved_documents], step_state=steps, updated_by=user, updated_at=now(), **handoff))
            transition(connection, record, user, "Post-Ops", next_step, "In Progress", "Customer acceptance recorded")
        audit_action(user, record, "CUSTOMER_ACCEPTANCE_RECORDED", request, new={"acceptance":acceptance,
            "fee_breakup_hash":hashlib.sha256(json.dumps(proposed_fee,sort_keys=True).encode()).hexdigest()}, reason=data.customer_reference)
        notify_step(user, record, next_step)
        return {"accepted":True,"mode":data.mode,"fee_breakup_locked":True,"next_stage":"Post-Ops","next_step":next_step}

    def agreement_configuration_error(exc):
        # Distinguish missing/outdated schema from business readiness. Never expose
        # SQL, connection strings, file paths, or credentials in the case UI.
        if isinstance(exc, NoSuchTableError) or (
                isinstance(exc, (OperationalError, ProgrammingError))
                and getattr(exc.orig, "args", ()) and exc.orig.args[0] in (1054, 1146)):
            return "Document or policy database schema is outdated. Ask the administrator to apply the repository migrations, then refresh."
        if isinstance(exc, RuntimeError) and str(exc).endswith("_DATABASE_URL is not configured"):
            return "A required database connection is not configured. Ask the administrator to check the local backend environment."
        if isinstance(exc, ProductUnavailable):
            return "An effective approved product policy is required. Ask the product administrator to review the configuration."
        return None

    @router.get("/cases/{application_id}/agreement/readiness")
    def agreement_readiness(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        state = read_state(application_id) or {}
        if record["stage"] == "Post-Ops" and record["sub_stage"] == "Agreement Generation":
            with database("los").connect() as connection:
                open_queries = count_blocking_queries(connection, table("los", "application_queries"), application_id)
            if open_queries:
                return {"ready": False, "message": "Clear all outstanding case queries in the Query tab before continuing.",
                        "templates": [], "code": "OPEN_QUERIES"}
        if state.get("agreement"):
            return {"ready": False, "message": "An agreement already exists. Review the issued documents or use authorized rework.", "templates": []}
        language = ((state.get("sanction") or {}).get("customer_acceptance") or {}).get("document_language")
        if language not in ("English", "Telugu"):
            return {"ready": False, "message": "Customer acceptance and document language must be recorded first", "templates": []}
        from app.modules.los.public import load_document_context
        from app.modules.documents.public import prepare_workflow_documents
        try:
            context = load_document_context(application_id, user)
            lang = "EN" if language == "English" else "TE"
            if (state.get("sanction") or {}).get("document_mode") == "CONFIGURED_TEMPLATES" or context.get("product_code") == "PERSONAL_EMPLOYEE" or has_approved_postops_policy(context, lang):
                sanction = state["sanction"]
                require_locked_fee_match(state.get("fee_breakup"), calculate_fee_breakup(
                    fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
                _, templates = prepare_configured_postops(context, lang)
            else:
                _, templates = prepare_workflow_documents(context, lang, "POST_OPS")
        except ValueError as exc:
            return {"ready": False, "message": str(exc), "templates": [], "language": language,
                    "product_code": record["product_code"]}
        except (NoSuchTableError, OperationalError, ProgrammingError, RuntimeError, ProductUnavailable) as exc:
            message = agreement_configuration_error(exc)
            if message is None:
                raise
            return {"ready": False, "message": message, "templates": [], "language": language,
                    "product_code": record["product_code"], "code": "CONFIGURATION_UNAVAILABLE"}
        return {"ready": True, "language": language, "product_code": record["product_code"],
                "templates": [{"id": row["id"], "title": row["title"], "doc_code": row["doc_code"],
                    "version": row["version"], "mapping_revision_id": row.get("mapping_revision_id")} for row in templates]}

    @router.post("/cases/{application_id}/agreement/generate")
    def generate_agreement(application_id: int, request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user); guard(record, user, "Agreement Generation")
        state = read_state(application_id) or {}
        sanction = state.get("sanction") or {}
        if not sanction.get("customer_acceptance"): raise HTTPException(409, "Customer acceptance is required")
        if state.get("agreement"):
            raise HTTPException(409, "An agreement already exists. Preserve its history and use the authorized rework process.")
        from app.modules.los.public import load_document_context
        from io import BytesIO
        from pypdf import PdfReader, PdfWriter
        language = sanction["customer_acceptance"].get("document_language")
        if language not in ("English", "Telugu"):
            raise HTTPException(409, "Accepted customer document language is missing")
        try:
            context = load_document_context(application_id, user)
            configured = (sanction.get("document_mode") == "CONFIGURED_TEMPLATES" or context.get("product_code") == "PERSONAL_EMPLOYEE"
                          or has_approved_postops_policy(context, "EN" if language == "English" else "TE"))
            if configured:
                require_locked_fee_match(state.get("fee_breakup"), calculate_fee_breakup(
                    fee_input(record, sanction["amount"], sanction["tenure_months"], sanction["annual_interest_rate"])))
                rendered = render_configured_postops(context, "EN" if language == "English" else "TE")
            else:
                rendered = render_approved_sanction_documents(context, "EN" if language == "English" else "TE",
                                                             execution_stage="POST_OPS")
        except ValueError as exc:
            raise HTTPException(422, "Post-Ops document readiness: " + str(exc)) from exc
        except PDFRendererUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except (NoSuchTableError, OperationalError, ProgrammingError, RuntimeError, ProductUnavailable) as exc:
            message = agreement_configuration_error(exc)
            if message is None:
                raise
            raise HTTPException(503, message) from exc
        if not rendered:
            raise HTTPException(409, "No approved Post-Ops agreement templates")
        if configured:
            if len({hashlib.sha256(content).hexdigest() for _, content in rendered}) != len(rendered):
                raise HTTPException(422, "Configured Post-Ops documents contain identical PDFs; review the approved templates.")
            if state.get("agreement"):
                raise HTTPException(409, "An agreement already exists. Preserve its history and use the authorized rework process.")
            issued = []
            documents = table("los", "application_documents")
            with database("los").begin() as connection:
                current = ensure_state(connection, record, user)
                require_query_clearance(connection, record)
                if current.get("sanction") != sanction or current.get("agreement") != state.get("agreement"):
                    raise HTTPException(409, "Agreement inputs changed; reload")
                for template, content in rendered:
                    digest = hashlib.sha256(content).hexdigest()
                    try:
                        verify_source(content, digest)
                    except ValueError as exc:
                        raise HTTPException(422, "The generated Post-Ops PDF is not suitable for signing.") from exc
                    filename = f"{record['application_number']}-{template['doc_code'].replace('/', '-')}-{language}-{digest[:10]}.pdf"
                    key = put_private_object(f"application/{application_id}/generated/{uuid.uuid4().hex}_{filename}", content, "application/pdf")
                    inserted = connection.execute(documents.insert().values(application_id=application_id, stage=record["stage"],
                        sub_stage=record["sub_stage"], category="AGREEMENT", file_name=filename, storage_key=key,
                        mime_type="application/pdf", size_bytes=len(content), sha256=digest, review_status="VERIFIED",
                        uploaded_by=user, uploaded_at=now(), reviewed_by=user, reviewed_at=now(),
                        review_remarks="Generated from approved Post-Ops document configuration"))
                    issued.append({"id": inserted.inserted_primary_key[0], "category": "AGREEMENT", "file_name": filename,
                        "sha256": digest, "language": language, "title": template["title"], "doc_code": template["doc_code"],
                        "template_version_id": template["id"], "version": template["version"],
                        "signers": template["signers"], "signing_method": template["signing_method"], "estamp": template["estamp"],
                        "workflow_configuration_id": template["workflow_configuration_id"],
                        "workflow_configuration_version": template["workflow_configuration_version"]})
                steps = dict(current.get("step_state") or {})
                steps.update({"Agreement Generation": "Completed", "Agreement Verification": "In Progress"})
                connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                    agreement={"document": issued[0], "configured_documents": issued, "schedule": context["schedule"],
                        "generated_at": now().isoformat()}, documents=[*(current.get("documents") or []), *issued],
                    step_state=steps, postops_maker_id=user, updated_by=user, updated_at=now(), esign=None))
                transition(connection, record, user, "Post-Ops", "Agreement Verification", "In Progress", "Configured agreements generated")
            audit_action(user, record, "AGREEMENT_GENERATED", request, new={"documents": issued})
            notify_step(user, record, "Agreement Verification")
            return {"documents": issued, "schedule": context["schedule"]}
        writer = PdfWriter()
        template_manifest = []
        for template, content in rendered:
            verify_source(content, hashlib.sha256(content).hexdigest())
            writer.append(PdfReader(BytesIO(content)), outline_item=template["title"])
            template_manifest.append({"id":template["id"], "doc_code":template["doc_code"],
                                      "title":template["title"], "signers":template["signers"],
                                      "mapping_revision_id":template.get("mapping_revision_id")})
        buffer = BytesIO()
        writer.write(buffer)
        content = buffer.getvalue()
        digest = hashlib.sha256(content).hexdigest()
        filename = f"{record['application_number']}-agreement-{language}-{digest[:10]}.pdf"
        documents = table("los", "application_documents")
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            require_query_clearance(connection, record)
            if current.get("sanction") != sanction or current.get("agreement") != state.get("agreement"):
                raise HTTPException(409, "Agreement inputs changed; reload")
            key = put_private_object(f"application/{application_id}/generated/{uuid.uuid4().hex}_{filename}", content, "application/pdf")
            inserted = connection.execute(documents.insert().values(application_id=application_id, stage=record["stage"],
                sub_stage=record["sub_stage"], category="AGREEMENT", file_name=filename, storage_key=key,
                mime_type="application/pdf", size_bytes=len(content), sha256=digest, review_status="VERIFIED",
                uploaded_by=user, uploaded_at=now(), reviewed_by=user, reviewed_at=now(),
                review_remarks="Generated from approved Post-Ops templates"))
            doc = {"id":inserted.inserted_primary_key[0], "category":"AGREEMENT", "sha256":digest,
                   "file_name":filename, "language":language, "templates":template_manifest}
            steps = dict(current.get("step_state") or {})
            steps["Agreement Generation"] = "Completed"; steps["Agreement Verification"] = "In Progress"
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                agreement={"document":doc,"schedule":context["schedule"],"generated_at":now().isoformat()},
                documents=[*(current.get("documents") or []),doc],step_state=steps,postops_maker_id=user,
                updated_by=user,updated_at=now(),esign=None))
            transition(connection,record,user,"Post-Ops","Agreement Verification","In Progress","Agreement generated")
        audit_action(user,record,"AGREEMENT_GENERATED",request,new={"documents":[doc]})
        notify_step(user,record,"Agreement Verification")
        return {"documents":[doc],"schedule":context["schedule"]}

    def agreement_source(connection, application_id, agreement):
        doc = agreement.get("document") or {}
        documents = table("los", "application_documents")
        row = connection.execute(select(documents).where(documents.c.id==doc.get("id"),
            documents.c.application_id==application_id, documents.c.category=="AGREEMENT")).mappings().one_or_none()
        try:
            if not row or row["review_status"] != "VERIFIED" or row["sha256"] != doc.get("sha256"):
                raise ValueError("Agreement source is not verified")
            content, _ = get_private_object(row["storage_key"])
            verify_source(content, doc["sha256"])
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "Generated agreement PDF is missing or has changed") from exc
        return content

    @router.post("/cases/{application_id}/agreement/verify")
    def verify_agreement(application_id: int, data: ChecklistInput, request: Request, user: int = Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"Agreement Verification")
        state=read_state(application_id) or {};agreement=dict(state.get("agreement") or {})
        configured=agreement_verification_requirements(record["settings"], agreement)
        # Historical checklists are not rewritten. New verification must confirm
        # the actual Sanction acceptance, not claim an as-yet unsigned agreement.
        if not (state.get("sanction") or {}).get("customer_acceptance"):
            raise HTTPException(409, "Customer acceptance must be recorded before agreement verification.")
        missing=[key for key in configured if data.checks.get(key) is not True]
        if missing:raise HTTPException(422,{"message":"Agreement verification checks are incomplete","missing":missing})
        agreement.update({"verified_source_sha256":(agreement.get("document") or {}).get("sha256"),"verified_by":user,"verified_at":now().isoformat(),"checks":data.checks,"remarks":data.remarks})
        steps=dict(state.get("step_state") or {});steps["Agreement Verification"]="Completed";steps["eSign"]="In Progress"
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            if current.get("agreement") != state.get("agreement"):
                raise HTTPException(409, "Agreement changed; refresh")
            for doc in agreement.get("configured_documents") or [agreement.get("document")]:
                agreement_source(connection, application_id, {"document": doc})
            if agreement.get("configured_documents"):
                agreement["verified_documents"] = {str(doc["id"]): doc["sha256"] for doc in agreement["configured_documents"]}
            transition(connection,record,user,"Post-Ops","eSign","In Progress",data.remarks)
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                agreement=agreement,step_state=steps,updated_by=user,updated_at=now()))
        audit_action(user,record,"AGREEMENT_VERIFIED",request,new={"checks":data.checks},reason=data.remarks)
        notify_step(user,record,"eSign");return {"status":"VERIFIED"}

    def finish_agreement_signing(record, user, agreement, content, mode, reference, remarks):
        application_id = record["id"]
        doc = agreement.get("document") or {}
        digest = hashlib.sha256(content).hexdigest()
        try:
            verify_source(content, digest)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if digest == doc.get("sha256"):
            raise HTTPException(422, "Upload the signed agreement, not the original")
        filename = f"{record['application_number']}-agreement-{mode.lower()}-{digest[:10]}.pdf"
        documents = table("los", "application_documents")
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            if current.get("agreement") != agreement or not agreement.get("verified_by") or agreement.get("verified_source_sha256") != doc.get("sha256"):
                raise HTTPException(409, "Verify the current agreement before signing")
            agreement_source(connection, application_id, agreement)
            key = put_private_object(f"application/{application_id}/signed/{uuid.uuid4().hex}_{filename}", content, "application/pdf")
            inserted = connection.execute(documents.insert().values(application_id=application_id,stage=record["stage"],
                sub_stage=record["sub_stage"],category="AGREEMENT_SIGNED" if mode=="MANUAL" else "AGREEMENT_MOCK_SIGNED",
                file_name=filename,storage_key=key,mime_type="application/pdf",size_bytes=len(content),sha256=digest,
                review_status="VERIFIED" if mode=="MANUAL" else "PENDING",uploaded_by=user,uploaded_at=now(),
                reviewed_by=user if mode=="MANUAL" else None,reviewed_at=now() if mode=="MANUAL" else None,
                review_remarks="Officer verified signed agreement" if mode=="MANUAL" else "MOCK only - not legally signed"))
            saved = {"id":inserted.inserted_primary_key[0],"category":"AGREEMENT_SIGNED" if mode=="MANUAL" else "AGREEMENT_MOCK_SIGNED",
                     "file_name":filename,"sha256":digest,"source_document_id":doc["id"],"source_sha256":doc["sha256"],"mode":mode}
            result = {"status":"SUCCESS","mode":mode,"reference":reference,"signed_document_sha256":digest}
            steps = dict(current.get("step_state") or {})
            steps["eSign"]="Completed"; steps["eNACH Mandate"]="In Progress"
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                esign=result,agreement=dict(agreement,signed_document=saved,signed_document_sha256=digest),
                documents=[*(current.get("documents") or []),saved],step_state=steps,updated_by=user,updated_at=now()))
            transition(connection,record,user,"Post-Ops","eNACH Mandate","In Progress",remarks)
        notify_step(user,record,"eNACH Mandate")
        return result

    @router.post("/cases/{application_id}/agreement/signed-copy")
    def manual_agreement_signed_copy(application_id:int, request:Request, source_sha256:str,
                                     confirm_manual:bool=False, file:UploadFile=File(...), user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"eSign")
        if not confirm_manual:
            raise HTTPException(422,"Confirm that all required signatures and stamps were verified")
        agreement=(read_state(application_id) or {}).get("agreement") or {}
        if agreement.get("configured_documents"):
            raise HTTPException(409, "Use the individual configured-document signing controls.")
        if source_sha256 != (agreement.get("document") or {}).get("sha256"):
            raise HTTPException(409,"Agreement changed; refresh and verify current PDF")
        content=file.file.read(25*1024*1024+1)
        if len(content)>25*1024*1024:
            raise HTTPException(413,"Signed PDF must be at most 25 MB")
        result=finish_agreement_signing(record,user,agreement,content,"MANUAL",None,"Manual signed agreement verified")
        audit_action(user,record,"AGREEMENT_MANUALLY_SIGNED",request,new=result)
        return result

    @router.post("/cases/{application_id}/esign")
    def e_sign(application_id: int, data: ESignInput, request: Request, user: int = Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"eSign")
        if not signdesk_configuration(require_stamp=False)["ready"] or not data.confirm_mock:
            raise HTTPException(409,"Agreement eSign simulation requires explicitly configured non-production MOCK mode and confirmation. Use manual signed copy otherwise.")
        state=read_state(application_id) or {};agreement=state.get("agreement") or {}
        if agreement.get("configured_documents"):
            raise HTTPException(409, "Use the individual configured-document signing controls.")
        doc=agreement.get("document") or {}
        if not agreement.get("verified_by") or agreement.get("verified_source_sha256") != doc.get("sha256"):
            raise HTTPException(409,"Verify the current agreement before signing")
        with database("los").connect() as connection:
            original=agreement_source(connection,application_id,agreement)
        outcome=(record["product_configuration"].get("integration_mock") or {}).get("esign","success")
        result=create_esign_request({"idempotency_key":f"{application_id}:agreement:{doc['sha256']}","document_sha256":doc["sha256"]},outcome=outcome)
        clean={key:value for key,value in result.items() if key!="signed_document"}
        if result["status"]=="SUCCESS":
            clean=finish_agreement_signing(record,user,agreement,mock_sign_pdf(original,result["reference"]),"MOCK",result["reference"],data.remarks)
        else:
            update_state(application_id,user,esign=clean)
        audit_action(user,record,"ESIGN_"+clean["status"],request,new={"status":clean["status"],"reference":clean["reference"]},reason=data.remarks)
        return clean

    def configured_source(agreement, source_id):
        doc = next((item for item in agreement.get("configured_documents", []) if item["id"] == source_id), None)
        if not doc or (agreement.get("verified_documents") or {}).get(str(source_id)) != doc["sha256"]:
            raise HTTPException(409, "Verify the current configured document before signing.")
        if doc["signing_method"] == "NONE":
            raise HTTPException(422, "This document does not require signing.")
        return doc

    def store_configured_evidence(connection, record, user, agreement, doc, content, mode, reference, stamp_reference):
        digest = hashlib.sha256(content).hexdigest()
        verify_source(content, digest)
        if digest in {item["sha256"] for item in agreement["configured_documents"]}:
            raise HTTPException(422, "Upload the signed PDF, not an original issued document.")
        docs = table("los", "application_documents")
        current = ensure_state(connection, record, user)
        if current.get("agreement") != agreement:
            raise HTTPException(409, "Agreement changed; refresh.")
        agreement_source(connection, record["id"], {"document": doc})
        completed = dict(agreement.get("signed_documents") or {})
        if str(doc["id"]) in completed:
            raise HTTPException(409, "This document has already been signed.")
        if any(item["sha256"] == digest for item in completed.values()):
            raise HTTPException(422, "The same signed PDF cannot be used for different documents.")
        filename = f"{record['application_number']}-{doc['id']}-{mode.lower()}-{digest[:10]}.pdf"
        key = put_private_object(f"application/{record['id']}/signed/{uuid.uuid4().hex}_{filename}", content, "application/pdf")
        category = "AGREEMENT_SIGNED" if mode == "MANUAL" else "AGREEMENT_MOCK_SIGNED"
        inserted = connection.execute(docs.insert().values(application_id=record["id"], stage=record["stage"],
            sub_stage=record["sub_stage"], category=category, file_name=filename, storage_key=key,
            mime_type="application/pdf", size_bytes=len(content), sha256=digest,
            review_status="VERIFIED" if mode == "MANUAL" else "PENDING", uploaded_by=user, uploaded_at=now(),
            reviewed_by=user if mode == "MANUAL" else None, reviewed_at=now() if mode == "MANUAL" else None,
            review_remarks="Officer verified required signatures and physical stamp evidence" if mode == "MANUAL" else "MOCK only - not legally signed or stamped"))
        evidence = {"id": inserted.inserted_primary_key[0], "category": category, "file_name": filename,
            "sha256": digest, "source_document_id": doc["id"], "source_sha256": doc["sha256"],
            "mode": mode, "signers": doc["signers"], "stamp_reference": stamp_reference, "reference": reference}
        completed[str(doc["id"])] = evidence
        required = {str(item["id"]) for item in agreement["configured_documents"] if item["signing_method"] != "NONE"}
        finished = set(completed) == required
        updated = dict(agreement, signed_documents=completed)
        result = {"status": "SUCCESS" if finished else "SIGNING_PENDING",
                  "mode": "MOCK" if any(item["mode"] == "MOCK" for item in completed.values()) else "MANUAL"}
        steps = dict(current.get("step_state") or {})
        if finished:
            steps.update({"eSign": "Completed", "eNACH Mandate": "In Progress"})
            transition(connection, record, user, "Post-Ops", "eNACH Mandate", "In Progress", "All required agreement signatures verified")
        connection.execute(state_table().update().where(state_table().c.application_id == record["id"]).values(
            agreement=updated, esign=result, documents=[*(current.get("documents") or []), evidence],
            step_state=steps, updated_by=user, updated_at=now()))
        return result

    @router.post("/cases/{application_id}/agreement/documents/{source_id}/manual")
    def configured_manual(application_id: int, source_id: int, request: Request, file: UploadFile = File(...),
                          confirmed_signers: list[str] = Form(...), confirm_stamp: bool = Form(False),
                          user: int = Depends(actor_dependency)):
        record = case_record(application_id, user); guard(record, user, "eSign")
        agreement = (read_state(application_id) or {}).get("agreement") or {}
        doc = configured_source(agreement, source_id)
        if doc["signing_method"] not in ("MANUAL", "BOTH"):
            raise HTTPException(422, "The approved policy does not allow manual signing for this document.")
        if set(confirmed_signers) != set(doc["signers"]) or (doc["estamp"] and not confirm_stamp):
            raise HTTPException(422, "Verify every required signer and physical stamp evidence before uploading.")
        content = file.file.read(25 * 1024 * 1024 + 1)
        if len(content) > 25 * 1024 * 1024:
            raise HTTPException(413, "Signed PDF must be at most 25 MB.")
        try:
            with database("los").begin() as connection:
                result = store_configured_evidence(connection, record, user, agreement, doc, content,
                    "MANUAL", None, "OFFICER_VERIFIED" if doc["estamp"] else None)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        audit_action(user, record, "AGREEMENT_DOCUMENT_MANUALLY_SIGNED", request, new={"source_id": source_id, "result": result})
        if result["status"] == "SUCCESS":
            notify_step(user, record, "eNACH Mandate")
        return result

    @router.post("/cases/{application_id}/agreement/documents/{source_id}/mock")
    def configured_mock(application_id: int, source_id: int, data: ESignInput, request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user); guard(record, user, "eSign")
        if not data.confirm_mock or not signdesk_configuration(require_stamp=False)["ready"]:
            raise HTTPException(409, "Explicit non-production MOCK configuration and confirmation are required.")
        agreement = (read_state(application_id) or {}).get("agreement") or {}
        doc = configured_source(agreement, source_id)
        if doc["signing_method"] not in ("DIGITAL", "BOTH") or set(data.confirmed_signers) != set(doc["signers"]):
            raise HTTPException(422, "Confirm every required signer and use a permitted signing method.")
        with database("los").connect() as connection:
            original = agreement_source(connection, application_id, {"document": doc})
        if str(source_id) in (agreement.get("signed_documents") or {}):
            raise HTTPException(409, "This document has already been signed.")
        ref = None
        config = record["product_configuration"].get("integration_mock") or {}
        if doc["estamp"]:
            stamp = request_estamp({"idempotency_key": f"{application_id}:{source_id}:stamp:{doc['sha256']}"}, outcome=config.get("estamp", "success"))
            if stamp["status"] != "SUCCESS":
                audit_action(user, record, "AGREEMENT_MOCK_STAMP_FAILED", request, new={"source_id": source_id, "status": stamp["status"]})
                raise HTTPException(409, "Test stamp did not complete; retry after resolving the mock outcome.")
            ref = stamp["reference"]
            original = mock_stamp_pdf(original, ref)
        signed = create_esign_request({"idempotency_key": f"{application_id}:{source_id}:esign:{hashlib.sha256(original).hexdigest()}",
            "document_sha256": hashlib.sha256(original).hexdigest()}, outcome=config.get("esign", "success"))
        if signed["status"] != "SUCCESS":
            audit_action(user, record, "AGREEMENT_MOCK_SIGN_FAILED", request, new={"source_id": source_id, "status": signed["status"]})
            raise HTTPException(409, "Test signing did not complete; retry after resolving the mock outcome.")
        with database("los").begin() as connection:
            result = store_configured_evidence(connection, record, user, agreement, doc, mock_sign_pdf(original, signed["reference"]),
                "MOCK", signed["reference"], ref)
        audit_action(user, record, "AGREEMENT_DOCUMENT_MOCK_SIGNED", request, new={"source_id": source_id, "result": result})
        if result["status"] == "SUCCESS":
            notify_step(user, record, "eNACH Mandate")
        return result

    def enach_mock_enabled():
        return os.getenv("ENVIRONMENT", "").lower() in ("local", "development", "test", "uat") and os.getenv("EASEBUZZ_MODE", "").upper() == "MOCK"

    def mandate_bank(record):
        verified = (record.get("customer_details") or {}).get("kyc_verified") or {}
        last_four = str(verified.get("account_last_four") or "")
        return {"name": str(verified.get("bank_name") or ""),
                "last_four": last_four if len(last_four) == 4 and last_four.isascii() and last_four.isdigit() else ""}

    def mandate_terms(state):
        schedule = (state.get("agreement") or {}).get("schedule") or {}
        try:
            emi = Decimal(str(schedule.get("emi")))
            if not emi.is_finite() or emi <= 0 or (state.get("esign") or {}).get("status") != "SUCCESS":
                raise ValueError()
        except (InvalidOperation, ValueError):
            raise HTTPException(409, "A verified signed agreement with approved EMI is required.") from None
        digest = hashlib.sha256(json.dumps(schedule, sort_keys=True, default=str).encode()).hexdigest()
        return emi, digest

    def require_mandate_owner(record, user, state):
        # Older cases may not carry a pinned Sanction workflow owner.
        # Such cases still require an actual current assignment.
        owner = (state.get("sanction") or {}).get("workflow_owner_id") or record.get("assignee_user_id")
        if not owner or record.get("assignee_user_id") != owner or int(user) != int(owner):
            raise HTTPException(403, "Only the assigned workflow owner may act.")

    def failed_mandate_binding(record, state):
        mandate = state.get("enach") or {}
        emi, schedule_hash = mandate_terms(state)
        bank = mandate_bank(record)
        if (mandate.get("status") != "FAILED" or mandate.get("mode") != "MOCK"
                or not mandate.get("mandate_reference") or mandate.get("schedule_hash") != schedule_hash
                or mandate.get("approved_emi") != str(emi)
                or (bank["last_four"] and mandate.get("account_last4") != bank["last_four"])):
            raise HTTPException(409, "Failed mandate evidence is outdated. Request correction before continuing.")
        return {"mandate_reference": mandate["mandate_reference"], "schedule_hash": schedule_hash,
                "approved_emi": str(emi), "account_last4": mandate.get("account_last4")}

    def advance_mandate(connection, record, user, state, mandate, fallback, remarks):
        steps = dict(state.get("step_state") or {})
        steps.update({"eNACH Mandate": "Completed", "Pre-disbursement Clearance": "In Progress"})
        transition(connection, record, user, "Post-Ops", "Pre-disbursement Clearance", "In Progress", remarks)
        connection.execute(state_table().update().where(state_table().c.application_id == record["id"]).values(
            enach=mandate, fallback_payment=fallback, step_state=steps, updated_by=user, updated_at=now()))

    @router.post("/cases/{application_id}/enach")
    def create_enach(application_id: int, data: ENachInput, request: Request, user: int = Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"eNACH Mandate")
        require_mandate_owner(record, user, read_state(application_id) or {})
        if not enach_mock_enabled():
            raise HTTPException(409, "Easebuzz live transport is not configured. Use explicitly enabled MOCK only with test cases.")
        if data.fallback_mode:
            raise HTTPException(422, "Submit a separate fallback request for independent approval.")
        state = read_state(application_id) or {}
        if (state.get("fallback_payment") or {}).get("status") == "PENDING":
            raise HTTPException(409, "Resolve the pending fallback approval before retrying.")
        emi, schedule_hash = mandate_terms(state)
        bank = mandate_bank(record)
        account_reference = data.account_reference.strip()
        if not account_reference or len(account_reference) < 4:
            raise HTTPException(422, "Enter a test account reference.")
        if bank["last_four"] and not account_reference.endswith(bank["last_four"]):
            raise HTTPException(422, "The test reference must end with the verified KYC account digits.")
        old = state.get("enach") or {}
        attempts = list(old.get("attempts") or [])
        if old.get("status") == "PENDING":
            raise HTTPException(409, "A test mandate is pending. Check its status before starting another.")
        if old.get("status") == "FAILED" and not data.retry:
            raise HTTPException(409, "The test mandate failed. Use Retry to start a new test attempt.")
        if old.get("status") == "SUCCESS":
            raise HTTPException(409, "A successful mandate already exists.")
        if data.retry and old.get("status") not in ("FAILED",):
            raise HTTPException(409, "Only failed test mandates can be retried; pending attempts must be reconciled.")
        attempt_no = len(attempts) + 1
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            if any(current.get(key) != state.get(key) for key in ("enach", "fallback_payment", "agreement", "esign")):
                raise HTTPException(409, "Mandate or agreement changed; refresh before retrying.")
            require_query_clearance(connection, record)
            require_mandate_owner(record, user, current)
            result = register_enach_mandate({"idempotency_key": f"{application_id}:nach:{attempt_no}:{uuid.uuid4().hex}",
                "account_reference": "TEST-" + account_reference[-4:], "approved_emi": str(emi)}, outcome="pending")
            timestamp = now().isoformat()
            attempt = {**result, "attempt": attempt_no, "approved_emi": str(emi), "recorded_at": timestamp,
                       "account_last4": account_reference[-4:], "remarks": data.remarks,
                       "schedule_hash": schedule_hash,
                       "timeline": [{"status": "PENDING", "recorded_at": timestamp}]}
            result = dict(attempt, attempts=[*attempts, attempt], provider="EASEBUZZ_MOCK")
            connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                enach=result, updated_by=user, updated_at=now()))
        audit_action(user, record, "ENACH_PENDING", request, new=result, reason=data.remarks)
        return result

    @router.post("/cases/{application_id}/enach/refresh")
    def refresh_enach(application_id: int, data: ENachRefreshInput, request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user)
        guard(record, user, "eNACH Mandate")
        require_mandate_owner(record, user, read_state(application_id) or {})
        if not enach_mock_enabled():
            raise HTTPException(409, "Easebuzz status retrieval is not configured. No live request was sent.")
        with database("los").begin() as connection:
            state = ensure_state(connection, record, user)
            require_query_clearance(connection, record)
            require_mandate_owner(record, user, state)
            old = state.get("enach") or {}
            if old.get("mode") != "MOCK" or old.get("mandate_reference") != data.mandate_reference:
                raise HTTPException(409, "The test attempt changed. Refresh the case before checking status.")
            if old.get("status") != "PENDING":
                raise HTTPException(409, "Only a pending test attempt can be reconciled.")
            if (state.get("fallback_payment") or {}).get("status") == "PENDING":
                raise HTTPException(409, "Resolve the pending fallback approval first.")
            emi, schedule_hash = mandate_terms(state)
            bank = mandate_bank(record)
            if (old.get("approved_emi") != str(emi) or old.get("schedule_hash", schedule_hash) != schedule_hash
                    or (bank["last_four"] and old.get("account_last4") != bank["last_four"])):
                raise HTTPException(409, "Approved terms or bank details changed. Request correction before continuing.")
            attempts = list(old.get("attempts") or [])
            if not attempts or attempts[-1].get("mandate_reference") != data.mandate_reference:
                raise HTTPException(409, "The attempt history is incomplete. Ask an administrator to reconcile it.")
            outcome = str((record["product_configuration"].get("integration_mock") or {}).get("enach", "success")).upper()
            if outcome not in {"PENDING", "FAILED", "SUCCESS"}:
                raise HTTPException(409, "The configured test mandate outcome is invalid.")
            if outcome == "PENDING":
                return old
            timestamp = now().isoformat()
            attempt = dict(attempts[-1], status=outcome, resolved_at=timestamp, schedule_hash=schedule_hash,
                timeline=[*(attempts[-1].get("timeline") or [{"status": "PENDING", "recorded_at": old.get("recorded_at")}]),
                          {"status": outcome, "recorded_at": timestamp}])
            result = dict(attempt, attempts=[*attempts[:-1], attempt], provider="EASEBUZZ_MOCK")
            if outcome == "SUCCESS":
                advance_mandate(connection, record, user, state, result, None, data.remarks)
            else:
                connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                    enach=result, updated_by=user, updated_at=now()))
        audit_action(user, record, "ENACH_" + outcome, request, new=result, reason=data.remarks)
        if outcome == "SUCCESS":
            notify_step(user, record, "Pre-disbursement Clearance")
        return result

    @router.post("/cases/{application_id}/enach/fallback")
    def request_enach_fallback(application_id: int, data: ENachInput, request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user); guard(record, user, "eNACH Mandate")
        require_mandate_owner(record, user, read_state(application_id) or {})
        if not enach_mock_enabled():
            raise HTTPException(409, "Fallback testing requires an explicitly enabled MOCK environment.")
        evidence = str(data.fallback_details.get("evidence_reference") or "").strip()
        if not data.fallback_mode or not 2 <= len(evidence) <= 255:
            raise HTTPException(422, "Choose a fallback method and enter its evidence reference.")
        with database("los").begin() as connection:
            state = ensure_state(connection, record, user)
            require_query_clearance(connection, record)
            require_mandate_owner(record, user, state)
            if (state.get("enach") or {}).get("status") != "FAILED":
                raise HTTPException(409, "A failed mandate is required before requesting fallback.")
            binding = failed_mandate_binding(record, state)
            if data.account_reference.strip()[-4:] != binding["account_last4"]:
                raise HTTPException(422, "The fallback reference must match the failed mandate account digits.")
            previous = state.get("fallback_payment") or {}
            if previous.get("status") == "PENDING":
                raise HTTPException(409, "A fallback approval is already pending.")
            fallback = {"mode": data.fallback_mode, "status": "PENDING", "evidence_reference": evidence,
                        "maker_id": user, "remarks": data.remarks, "requested_at": now().isoformat(),
                        "mandate_binding": binding, "previous": previous or None}
            connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                fallback_payment=fallback, updated_by=user, updated_at=now()))
        audit_action(user, record, "ENACH_FALLBACK_REQUESTED", request, new=fallback)
        return fallback

    @router.post("/cases/{application_id}/enach/fallback/decision")
    def decide_enach_fallback(application_id: int, data: FallbackDecision, request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user); _, step = guard(record, user, "eNACH Mandate")
        owner = step.get("owner_role")
        owners = {owner.upper()} if isinstance(owner, str) else {str(role).upper() for role in (owner or [])}
        if not enach_mock_enabled() or not record["roles"].intersection(owners) or record["roles"].intersection({"SUPER_ADMIN"}):
            raise HTTPException(403, "Only an independent authorized officer can decide a test fallback.")
        los_branch_access(user, record["branch_id"], owners)
        with database("los").begin() as connection:
            state = ensure_state(connection, record, user)
            fallback = state.get("fallback_payment") or {}
            if fallback.get("status") != "PENDING" or (state.get("enach") or {}).get("status") != "FAILED":
                raise HTTPException(409, "No current fallback request is pending.")
            if fallback["maker_id"] == user:
                raise HTTPException(403, "The fallback maker cannot approve or reject their own request.")
            fallback = dict(fallback, status="APPROVED" if data.approve else "REJECTED", checker_id=user,
                            checked_at=now().isoformat(), checker_remarks=data.remarks)
            if data.approve:
                if fallback.get("mandate_binding") != failed_mandate_binding(record, state):
                    raise HTTPException(409, "Fallback evidence changed or is incomplete. Reject and submit a new request after correction.")
                advance_mandate(connection, record, user, state, state["enach"], fallback, data.remarks)
            else:
                current = lock_query_case(connection, table("los", "los_summary"), application_id)
                if any(current[key] != record[key] for key in ("stage", "sub_stage", "status", "stage_entered_at", "assignee_user_id")):
                    raise HTTPException(409, "Application workflow state changed; refresh and retry")
                connection.execute(state_table().update().where(state_table().c.application_id == application_id).values(
                    fallback_payment=fallback, updated_by=user, updated_at=now()))
        audit_action(user, record, "ENACH_FALLBACK_" + fallback["status"], request, new=fallback)
        if data.approve:
            notify_step(user, record, "Pre-disbursement Clearance")
        return fallback

    @router.post("/cases/{application_id}/conditions/{condition_id}/complete")
    def complete_condition(application_id: int, condition_id: int, data: ConditionInput, request: Request,
                           user: int = Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"Pre-disbursement Clearance")
        conditions=table("los","credit_conditions")
        with database("los").begin() as connection:
            condition=connection.execute(select(conditions).where(conditions.c.id==condition_id,
                conditions.c.application_id==application_id).with_for_update()).mappings().one_or_none()
            if not condition or condition["status"]!="OPEN":raise HTTPException(409,"Open credit condition not found")
            if condition["owner_role"] not in record["roles"] and not record["roles"].intersection({"ADMIN","SUPER_ADMIN"}):
                raise HTTPException(403,"Only the condition owner or Admin may complete this condition")
            connection.execute(conditions.update().where(conditions.c.id==condition_id).values(status="SATISFIED"))
            state=ensure_state(connection,record,user); items=list(state.get("conditions") or [])
            items.append({"condition_id":condition_id,"evidence_reference":data.evidence_reference,
                "completed_by":user,"completed_at":now().isoformat(),"remarks":data.remarks})
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                conditions=items,updated_by=user,updated_at=now()))
        audit_action(user,record,"PRE_DISBURSAL_CONDITION_COMPLETED",request,new={"condition_id":condition_id,"evidence_reference":data.evidence_reference},reason=data.remarks)
        return {"condition_id":condition_id,"status":"SATISFIED"}

    def require_current_consolidated_acceptance(connection, application_id, state):
        """Recheck the actual accepted pack, not just the cached QC state."""
        docs = table("los", "application_documents")
        agreement = state.get("agreement") or {}
        signing = state.get("esign") or {}
        sanction = state["sanction"]
        acceptance = sanction.get("customer_acceptance") or {}
        require_consolidated_election(application_id, sanction.get("pack_insurance_election_id"))
        from app.modules.los.public import current_revision
        if (agreement.get("mode") != "CONSOLIDATED_SANCTION" or agreement.get("schedule") != sanction.get("schedule")
                or agreement.get("source_document_ids") != sanction.get("document_ids")
                or signing.get("source") != "CONSOLIDATED_SANCTION" or signing.get("status") != "SUCCESS"
                or signing.get("mode") != "MANUAL" or acceptance.get("mode") != "SIGNED_COPY"
                or not sanction_documents_reviewed(state) or sanction.get("pack_revision") != current_revision(application_id)):
            raise HTTPException(409, "Current accepted consolidated agreement evidence is required.")
        originals = issued_sanction_documents(state)
        evidence = acceptance.get("signed_documents") or []
        copies = {str(copy.get("source_document_id")): copy for copy in evidence}
        try:
            if len(evidence) != len(copies):
                raise ValueError("Duplicate consolidated signing evidence.")
            validate_manual_copies(originals, copies)
            if set(acceptance.get("verified_signers") or []) != {f"{doc['id']}:{role}" for doc in originals for role in doc["signer_roles"]}:
                raise ValueError("Required signers are missing")
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        for doc in originals:
            original = connection.execute(select(docs).where(docs.c.id == doc["id"],
                docs.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            original_content = verify_manual_original(original, doc["sha256"])
            copy = copies[str(doc["id"])]
            row = connection.execute(select(docs).where(docs.c.id == copy["id"], docs.c.application_id == application_id,
                docs.c.category == "SANCTION_SIGNED_COPY").with_for_update()).mappings().one_or_none()
            try:
                if (original["review_status"] != "VERIFIED" or not row or row["review_status"] != "VERIFIED"
                        or row["sha256"] != copy["sha256"] or (doc["estamp"] and not copy.get("stamp_reference"))):
                    raise ValueError("Stale signed evidence")
                try:
                    content = get_application_document(row["storage_key"])[0]
                except Exception:  # noqa: BLE001 - storage adapters can raise provider-specific errors
                    raise HTTPException(409, "A signed consolidated PDF is unavailable. Ask an administrator to restore the exact signed file.") from None
                verify_pdf_integrity(content, copy["sha256"])
                verify_signed_page_count(original_content, content, stamp_required=doc["estamp"])
            except (OSError, ValueError) as exc:
                raise HTTPException(409, "A signed consolidated PDF is missing or has changed.") from exc

    @router.post("/cases/{application_id}/pre-disbursement-clearance")
    def pre_disbursement_clearance(application_id:int,data:ClearanceInput,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"Pre-disbursement Clearance")
        conditions=table("los","credit_conditions");docs=table("los","application_documents")
        with database("los").connect() as connection:
            open_conditions=connection.execute(select(conditions.c.id,conditions.c.description).where(
                conditions.c.application_id==application_id,conditions.c.condition_type=="PRE_DISBURSAL",
                conditions.c.status.not_in(("SATISFIED", "SUPERSEDED")))).mappings().all()
            verified={item[0] for item in connection.execute(select(docs.c.category).where(
                docs.c.application_id==application_id,docs.c.review_status=="VERIFIED")).all()}
        state=read_state(application_id) or {}
        if open_conditions:raise HTTPException(409,{"message":"Credit pre-disbursal conditions remain open","conditions":[dict(row) for row in open_conditions]})
        signing = state.get("esign") or {}
        if signing.get("status") != "SUCCESS":
            raise HTTPException(409,"Verified signed agreement is required")
        if signing.get("mode") != "MANUAL" and not signdesk_configuration(require_stamp=False)["ready"]:
            raise HTTPException(409,"A test-only signed agreement cannot clear a non-MOCK case")
        if (state.get("sanction") or {}).get("customer_acceptance", {}).get("simulated") and not signdesk_configuration(require_stamp=False)["ready"]:
            raise HTTPException(409,"Test-only sanction acceptance cannot clear a non-MOCK case")
        agreement = state.get("agreement") or {}
        consolidated = (state.get("sanction") or {}).get("document_mode") == "CONSOLIDATED_PACK"
        if consolidated:
            with database("los").connect() as connection:
                require_current_consolidated_acceptance(connection, application_id, state)
        elif agreement.get("configured_documents"):
            completed = agreement.get("signed_documents") or {}
            required = {str(doc["id"]) for doc in agreement["configured_documents"] if doc["signing_method"] != "NONE"}
            if set(completed) != required:
                raise HTTPException(409, "All configured required documents must be signed.")
            with database("los").connect() as connection:
                for doc in agreement["configured_documents"]:
                    agreement_source(connection, application_id, {"document": doc})
                    if doc["signing_method"] == "NONE":
                        continue
                    evidence = completed[str(doc["id"])]
                    row = connection.execute(select(docs).where(docs.c.id == evidence["id"], docs.c.application_id == application_id)).mappings().one_or_none()
                    try:
                        if (not row or row["sha256"] != evidence["sha256"] or evidence["source_sha256"] != doc["sha256"]
                                or evidence["source_document_id"] != doc["id"] or set(evidence["signers"]) != set(doc["signers"])
                                or (doc["estamp"] and not evidence.get("stamp_reference"))
                                or (evidence["mode"] == "MANUAL" and row["review_status"] != "VERIFIED")):
                            raise ValueError("Missing or stale signing evidence")
                        verify_source(get_private_object(row["storage_key"])[0], evidence["sha256"])
                    except (OSError, ValueError) as exc:
                        raise HTTPException(409, "A signed Post-Ops document is missing or has changed.") from exc
        elif signing.get("mode") == "MANUAL":
            agreement = state.get("agreement") or {}
            signed = agreement.get("signed_document") or {}
            original = agreement.get("document") or {}
            with database("los").connect() as connection:
                row = connection.execute(select(docs).where(docs.c.id==signed.get("id"),
                    docs.c.application_id==application_id, docs.c.category=="AGREEMENT_SIGNED")).mappings().one_or_none()
                agreement_source(connection, application_id, agreement)
            try:
                if (not row or row["review_status"] != "VERIFIED" or row["sha256"] != signed.get("sha256")
                        or signing.get("signed_document_sha256") != signed.get("sha256")
                        or signed.get("source_document_id") != original.get("id")
                        or signed.get("source_sha256") != original.get("sha256")):
                    raise ValueError("Signed agreement evidence is stale")
                content, _ = get_private_object(row["storage_key"])
                verify_source(content, signed["sha256"])
            except (OSError, ValueError) as exc:
                raise HTTPException(409,"Verified signed agreement PDF is missing or has changed") from exc
        mandate = state.get("enach") or {}
        fallback = state.get("fallback_payment") or {}
        if mandate.get("mode") == "MOCK" and not enach_mock_enabled():
            raise HTTPException(409, "Test-only mandate cannot clear a non-MOCK case.")
        if mandate.get("schedule_hash"):
            emi, schedule_hash = mandate_terms(state)
            bank = mandate_bank(record)
            if (mandate["schedule_hash"] != schedule_hash or mandate.get("approved_emi") != str(emi)
                    or (bank["last_four"] and mandate.get("account_last4") != bank["last_four"])):
                raise HTTPException(409, "Mandate evidence is outdated. Request correction before clearance.")
        if mandate.get("status") != "SUCCESS" and fallback.get("status") != "APPROVED":
            raise HTTPException(409, "Complete eNACH or obtain independent approval for the PDC/SI fallback.")
        if not consolidated and not {"AGREEMENT","KFS"}.issubset(verified):raise HTTPException(409,"Verified Agreement and KFS are required")
        if (state.get("sanction") or {}).get("document_mode") == "CONFIGURED_TEMPLATES":
            sanction = state["sanction"]
            acceptance = sanction.get("customer_acceptance") or {}
            originals = issued_sanction_documents(state)
            required = {doc["id"]: doc for doc in originals if doc.get("signing_method") != "NONE"}
            evidence = acceptance.get("signed_documents") or acceptance.get("execution_documents") or []
            if not required or {item["source_document_id"] for item in evidence} != set(required):
                raise HTTPException(409, "Current Sanction signing evidence is incomplete.")
            with database("los").connect() as connection:
                for doc in originals:
                    row = connection.execute(select(docs).where(docs.c.id == doc["id"], docs.c.application_id == application_id)).mappings().one_or_none()
                    verify_manual_original(row, doc["sha256"])
                    if row["review_status"] != "VERIFIED":
                        raise HTTPException(409, "Current Sanction documents including KFS must be verified.")
                for item in evidence:
                    row = connection.execute(select(docs).where(docs.c.id == item["id"], docs.c.application_id == application_id)).mappings().one_or_none()
                    try:
                        if not row or row["sha256"] != item["sha256"] or item["source_sha256"] != required[item["source_document_id"]]["sha256"] or (not acceptance.get("simulated") and row["review_status"] != "VERIFIED"):
                            raise ValueError("Stale Sanction signature")
                        verify_pdf_integrity(get_application_document(row["storage_key"])[0], item["sha256"])
                    except (OSError, ValueError) as exc:
                        raise HTTPException(409, "A signed Sanction PDF is missing or has changed.") from exc
        steps=dict(state.get("step_state") or {});steps["Pre-disbursement Clearance"]="Completed";steps["QC Checklist"]="In Progress"
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            if any(current.get(key) != state.get(key) for key in ("agreement", "esign", "enach", "fallback_payment", "sanction")):
                raise HTTPException(409, "Clearance evidence changed; refresh and verify again.")
            transition(connection,record,user,"QC","QC Checklist","Pending QC",data.remarks)
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                step_state=steps,postops_maker_id=state.get("postops_maker_id") or user,updated_by=user,updated_at=now()))
        audit_action(user,record,"PRE_DISBURSEMENT_CLEARED",request,new={"verified_documents":sorted(verified)},reason=data.remarks)
        notify_step(user,record,"QC Checklist");return {"status":"PENDING_QC","stage":"QC"}

    def qc_requirements(record, state):
        rows = list_workflow_templates(record["settings"].get("qc_checklist_template_type", "QC_CHECKLIST"), record["product_code"])
        if not rows:
            return []
        result = [{"code": row["code"], "title": row["title"]} for row in rows]
        signing_roles = {role for doc in (state.get("agreement") or {}).get("configured_documents", [])
                         if doc.get("signing_method") != "NONE" for role in doc.get("signers", [])}
        signing_roles.update(role for doc in issued_sanction_documents(state)
                             if doc.get("signing_method") != "NONE" for role in doc.get("signer_roles", []))
        sections = table("los", "application_sections")
        with database("los").connect() as connection:
            party_rows = connection.execute(select(sections.c.section_code, sections.c.payload).where(
                sections.c.application_id == record["id"], sections.c.section_code.in_(("borrower", "co_borrower", "guarantor")))).all()
        parties = {"borrower", *[role for role, payload in party_rows if payload]}
        signer_labels = {person["key"]: f"{person['role']}: {person['name']}"
                         for doc in issued_sanction_documents(state) for person in doc.get("signers", [])
                         if isinstance(person, dict) and person.get("key") and person.get("name")}
        if (state.get("sanction") or {}).get("document_mode") == "CONSOLIDATED_PACK":
            parties = {role for role in parties if role not in {"co_borrower", "guarantor"}} | set(signer_labels) - {"company"}
        for role in sorted(parties | signing_roles):
            label = signer_labels.get(role, role.replace("_", " ").title())
            if role != "company":
                result.append({"code": f"PARTY_{role}_DOCUMENTS", "title": f"{label}: verify identity and required documents"})
            if role in signing_roles:
                result.append({"code": f"PARTY_{role}_SIGNATURES", "title": f"{label}: verify required signatures"})
        return result

    def clearance_snapshot(state):
        return hashlib.sha256(json.dumps({key: state.get(key) for key in (
            "sanction", "fee_breakup", "agreement", "esign", "enach", "fallback_payment", "conditions")
            }, sort_keys=True, default=str).encode()).hexdigest()

    @router.post("/cases/{application_id}/qc/checklist")
    def qc_checklist(application_id:int,data:QCInput,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"QC Checklist")
        state=read_state(application_id) or {};steps=dict(state.get("step_state") or {})
        pinned = (state.get("sanction") or {}).get("workflow_owner_id")
        if pinned and int(pinned) == user:
            raise HTTPException(403, "QC must be performed by a different employee from the workflow owner.")
        required={item["code"] for item in qc_requirements(record, state)}
        if not required:raise HTTPException(409,"QC checklist templates are not configured")
        if steps.get("Pre-disbursement Clearance") != "Completed":
            raise HTTPException(409, "Post-Ops clearance must be completed before QC.")
        missing=sorted(code for code in required if data.checks.get(code) is not True)
        if missing:
            reason=get_reason_code(data.reason_code,record["settings"].get("qc_rework_reason_type","QC_REWORK"),"QC")
            if not reason:raise HTTPException(422,"Select an active QC rework reason")
            _,target=step_by_label(record,data.failed_step or "")
            postops=stage_by_label(record,"Post-Ops")
            if not target or not postops or target not in postops.get("steps",[]):raise HTTPException(422,"Select a configured Post-Ops step to rework")
            steps["QC Checklist"]="Rework";steps["Rework"]="Completed";steps[data.failed_step]="Rework"
            order = ["Agreement Generation", "Agreement Verification", "eSign", "eNACH Mandate", "Pre-disbursement Clearance"]
            if data.failed_step not in order:
                raise HTTPException(422, "Select a supported Post-Ops rework step.")
            rank = order.index(data.failed_step)
            if rank <= 2 and (state.get("sanction") or {}).get("document_mode") == "CONSOLIDATED_PACK":
                raise HTTPException(409, "The agreement was signed in Sanction. Request a case-data correction or fresh sanction for document rework; do not regenerate it in Post-Ops.")
            for label in order[rank+1:]:
                steps[label] = "Pending"
            steps["QC Approval"] = "Pending"
            snapshot = {key: state.get(key) for key in ("agreement", "esign", "enach", "fallback_payment")}
            if rank <= 3 and (snapshot["enach"] or {}).get("status") == "SUCCESS" and (snapshot["enach"] or {}).get("mode") != "MOCK":
                raise HTTPException(409, "A live mandate must be reconciled before this rework.")
            sanction = dict(state.get("sanction") or {})
            sanction["postops_rework_history"] = [*(sanction.get("postops_rework_history") or []),
                {"prior": snapshot, "step": data.failed_step, "reason": data.remarks, "actor": user, "at": now().isoformat()}]
            reset = {}
            if rank == 0:
                reset["agreement"] = None
            elif rank <= 2:
                agreement = dict(snapshot["agreement"] or {})
                for key in ("signed_documents", "signed_document", "signed_document_sha256"):
                    agreement.pop(key, None)
                if rank == 1:
                    for key in ("verified_by", "verified_at", "verified_documents", "verified_source_sha256", "checks", "remarks"):
                        agreement.pop(key, None)
                reset["agreement"] = agreement
            if rank <= 2:
                reset["esign"] = None
            if rank <= 3:
                reset.update(enach=None, fallback_payment=None)
            with database("los").begin() as connection:
                current = ensure_state(connection,record,user)
                if clearance_snapshot(current) != clearance_snapshot(state):
                    raise HTTPException(409, "QC evidence changed; refresh.")
                transition(connection,record,user,"Post-Ops",data.failed_step,"Rework Required",data.remarks)
                connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                    sanction=sanction, **reset, qc={"status":"REWORK","checks":data.checks,"failed_step":data.failed_step,
                        "reason_code":reason["code"],"remarks":data.remarks,"maker_id":user,"created_at":now().isoformat()},
                    qc_maker_id=user,step_state=steps,updated_by=user,updated_at=now()))
            audit_action(user,record,"QC_REWORK_REQUESTED",request,new={"checks":data.checks,"failed_step":data.failed_step,"reason_code":reason["code"]},reason=data.remarks)
            notify_step(user,record,data.failed_step);return {"status":"REWORK_REQUIRED","stage":"Post-Ops","step":data.failed_step}
        steps["QC Checklist"]="Completed";steps["QC Approval"]="In Progress"
        with database("los").begin() as connection:
            current = ensure_state(connection,record,user)
            if clearance_snapshot(current) != clearance_snapshot(state):
                raise HTTPException(409, "QC evidence changed; refresh.")
            transition(connection,record,user,"QC","QC Approval","Pending QC Approval",data.remarks)
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                qc={"status":"PASSED","checks":data.checks,"evidence_hash":clearance_snapshot(state),"remarks":data.remarks,"maker_id":user,"created_at":now().isoformat()},
                qc_maker_id=user,step_state=steps,updated_by=user,updated_at=now()))
        audit_action(user,record,"QC_CHECKLIST_PASSED",request,new={"checks":data.checks},reason=data.remarks)
        notify_step(user,record,"QC Approval");return {"status":"PASSED"}

    @router.post("/cases/{application_id}/qc/approval")
    def approve_qc(application_id:int,data:ClearanceInput,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"QC Approval")
        state=read_state(application_id) or {}
        if (state.get("qc") or {}).get("status")!="PASSED":raise HTTPException(409,"QC checklist must pass first")
        if state["qc"].get("evidence_hash") != clearance_snapshot(state):
            raise HTTPException(409, "QC evidence changed or predates the current checklist. Repeat QC review.")
        if "SUPER_ADMIN" in record["roles"]:
            raise HTTPException(403, "Super Admin cannot approve QC.")
        try:
            require_different_employee((state.get("sanction") or {}).get("workflow_owner_id"), user, "QC checker and workflow owner")
            require_different_employee(state.get("postops_maker_id"), user, "QC checker and Post-Ops maker")
            require_different_employee(state.get("qc_maker_id"), user, "QC checker and checklist maker")
        except ValueError as exc:
            raise HTTPException(403, str(exc)) from exc
        steps=dict(state.get("step_state") or {});steps["QC Approval"]="Completed";steps["Bank Verification"]="In Progress"
        with database("los").begin() as connection:
            current = ensure_state(connection,record,user)
            if current.get("qc") != state.get("qc") or clearance_snapshot(current) != clearance_snapshot(state):
                raise HTTPException(409, "QC evidence changed; refresh.")
            transition(connection,record,user,"Disbursal","Bank Verification","Ready for Bank Verification",data.remarks)
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                qc=dict(state["qc"],approved_by=user,approved_at=now().isoformat()),step_state=steps,updated_by=user,updated_at=now()))
        audit_action(user,record,"QC_APPROVED",request,new={"checker_id":user},reason=data.remarks)
        notify_step(user,record,"Bank Verification");return {"status":"APPROVED","stage":"Disbursal"}

    def payout_mock_ready():
        return os.getenv("ENVIRONMENT", "").strip().lower() in {"local", "development", "test", "uat"} and os.getenv("INTEGRATION_PAYOUT_MODE", "").upper() == "MOCK"

    def require_qc_approval(state):
        qc = state.get("qc") or {}
        if qc.get("status") != "PASSED" or not qc.get("approved_by") or qc.get("evidence_hash") != clearance_snapshot(state):
            raise HTTPException(409, "Current evidence must pass independent QC approval before Disbursal.")

    def check_payout_terms(record, state, proposal):
        require_qc_approval(state)
        locked = state.get("fee_breakup") or {}
        accepted = (record.get("product_fields") or {}).get("sanction_fee_breakup") or {}
        if not locked or not accepted or not fee_breakups_match(accepted, locked) or not fee_breakups_match(proposal.get("fee_breakup") or {}, locked):
            raise HTTPException(409, "Accepted fee breakup is missing or changed.")
        try:
            require_net_payout(locked, proposal["amount"])
        except (ValueError, KeyError, InvalidOperation) as exc:
            raise HTTPException(409, "Payout amount must match the locked net disbursal.") from exc
        bank = state.get("bank_verification") or {}
        if not bank.get("verified_by") or any(bank.get(key) != proposal.get(key) for key in ("beneficiary_name", "account_reference", "ifsc")):
            raise HTTPException(409, "Approved beneficiary must match verified bank details.")
        if bank.get("result", {}).get("mode") == "MOCK" and not payout_mock_ready():
            raise HTTPException(409, "Test bank verification is not valid in this environment.")

    @router.post("/cases/{application_id}/bank-verification")
    def bank_verification(application_id:int,data:BankVerifyInput,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"Bank Verification")
        if not payout_mock_ready() or os.getenv("INTEGRATION_BANK_ACCOUNT_MODE", "").upper() != "MOCK":
            raise HTTPException(409, "Bank verification is available only in explicitly configured non-production MOCK mode.")
        require_qc_approval(read_state(application_id) or {})
        result=verify_bank_account({"beneficiary_name":data.beneficiary_name,"account_reference":data.account_reference,
            "mock_account_name":None},outcome=(record["product_configuration"].get("integration_mock") or {}).get("penny_drop","success"))
        threshold=Decimal(str(setting(record,"penny_drop_min_name_match_score")))
        override=None
        if data.officer_decision != "VERIFIED" or result["status"]!="SUCCESS" or Decimal(result["name_match_score"])<threshold:
            reason=get_reason_code(data.override_reason_code,"BANK_VERIFICATION_OVERRIDE","Disbursal")
            if not reason or not data.override_reason:raise HTTPException(422,"A valid reason code and override reason are required")
            override={"reason_code":reason["code"],"reason":data.override_reason,
                "officer_decision":data.officer_decision,"approved_by":user}
        verify={"result":result,"override":override,"beneficiary_name":data.beneficiary_name,
            "account_reference":data.account_reference,"ifsc":data.ifsc,"verified_by":user,"verified_at":now().isoformat()}
        state=read_state(application_id) or {};steps=dict(state.get("step_state") or {})
        steps["Bank Verification"]="Completed";steps["Disbursement Request"]="In Progress"
        with database("los").begin() as connection:
            transition(connection,record,user,"Disbursal","Disbursement Request","Ready for Disbursement Request","Bank verified")
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                bank_verification=verify,step_state=steps,updated_by=user,updated_at=now()))
        audit_action(user,record,"BANK_VERIFIED",request,new=verify,reason=data.override_reason)
        notify_step(user,record,"Disbursement Request");return verify

    @router.post("/cases/{application_id}/disbursement-request")
    def disbursement_request(application_id:int,data:RequestPayoutInput,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"Disbursement Request")
        state=read_state(application_id) or {};locked=(state.get("fee_breakup") or {})
        require_qc_approval(state)
        if not payout_mock_ready():
            raise HTTPException(409, "Test payout mode must be explicitly enabled in a non-production environment.")
        product_fields=record.get("product_fields") or {};accepted=product_fields.get("sanction_fee_breakup")
        if not accepted or not fee_breakups_match(accepted,locked):raise HTTPException(409,"Accepted sanction fee breakup is missing or changed")
        try:require_net_payout(locked,data.amount)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc
        payment_rules=policy_setting(record,"disbursement_payment_mode_policy_key")
        bands=payment_rules.get("bands",payment_rules) if isinstance(payment_rules,dict) else payment_rules
        band=next((item for item in (bands or []) if
            (item.get("min_amount") is None or data.amount>=Decimal(str(item["min_amount"]))) and
            (item.get("max_amount") is None or data.amount<=Decimal(str(item["max_amount"])))),None)
        if not band or data.payment_mode not in band.get("modes",[]):raise HTTPException(422,"Payment mode is outside the approved amount rules")
        if not is_working_day(data.disbursement_date,record["branch_id"]):raise HTTPException(422,"Disbursement date is a branch holiday or weekly off")
        verified=state.get("bank_verification") or {}
        if verified.get("account_reference")!=data.account_reference or verified.get("ifsc")!=data.ifsc or verified.get("beneficiary_name")!=data.beneficiary_name:
            raise HTTPException(409,"Beneficiary details must match the verified penny-drop details")
        limits=policy_setting(record,"disbursement_approval_policy_key")
        from app.modules.los.services.credit_rules import authority_for_amount
        authority=authority_for_amount(limits,data.amount)
        if not authority:raise HTTPException(409,"Approved disbursement authority policy does not cover this amount")
        approval=approval_table();stamp=now();key=uuid.uuid4().hex
        proposal={"amount":str(data.amount),"beneficiary_name":data.beneficiary_name,"account_reference":data.account_reference,
            "ifsc":data.ifsc,"payment_mode":data.payment_mode,"disbursement_date":data.disbursement_date.isoformat(),
            "fee_breakup":locked,"authority_role":authority["role"],"idempotency_key":key,"remarks":data.remarks}
        with database("los").begin() as connection:
            state_current=ensure_state(connection,record,user)
            check_payout_terms(record, state_current, proposal)
            if (state_current.get("payout") or {}).get("status") in {"SUCCESS","PENDING","TIMEOUT"}:
                raise HTTPException(409, "Existing payout is successful or uncertain. Reconcile it before requesting another payout.")
            version=connection.scalar(select(func.max(approval.c.version)).where(approval.c.application_id==application_id,
                approval.c.approval_type=="DISBURSEMENT")) or 0
            result=connection.execute(approval.insert().values(application_id=application_id,approval_type="DISBURSEMENT",
                version=version+1,maker_id=user,proposed=proposal,status="PENDING",created_at=stamp))
            steps=dict(state_current.get("step_state") or {});steps["Disbursement Request"]="Completed";steps["Disbursement Approval"]="In Progress"
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                disbursement_request=proposal,payout_idempotency_key=key,step_state=steps,updated_by=user,updated_at=stamp))
            transition(connection,record,user,"Disbursal","Disbursement Approval","Pending Disbursement Approval",data.remarks)
        audit_action(user,record,"DISBURSEMENT_REQUESTED",request,new={"approval_id":result.inserted_primary_key[0],**proposal},reason=data.remarks)
        notify_step(user,record,"Disbursement Approval");return {"approval_id":result.inserted_primary_key[0],"status":"PENDING_CHECKER","request":proposal}

    @router.post("/cases/{application_id}/disbursement-approval/{approval_id}")
    def disbursement_approval(application_id:int,approval_id:int,data:CheckerInput,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);guard(record,user,"Disbursement Approval")
        if "SUPER_ADMIN" in record["roles"]:
            raise HTTPException(403, "Super Admin cannot approve or reject disbursement.")
        approvals=approval_table()
        with database("los").begin() as connection:
            approval=connection.execute(select(approvals).where(approvals.c.id==approval_id,
                approvals.c.application_id==application_id,approvals.c.approval_type=="DISBURSEMENT").with_for_update()).mappings().one_or_none()
            if not approval or approval["status"]!="PENDING":raise HTTPException(409,"Disbursement request is not pending")
            try:require_different_employee(approval["maker_id"],user,"Disbursement maker and checker")
            except ValueError as exc:raise HTTPException(403,str(exc)) from exc
            proposal=dict(approval["proposed"])
            from app.modules.los.services.credit_rules import authority_for_amount
            authority=authority_for_amount(policy_setting(record,"disbursement_approval_policy_key"),proposal["amount"])
            if not authority or authority["role"] not in record["roles"] or authority["role"] != proposal.get("authority_role"):
                raise HTTPException(403,"Disbursement approval is routed to another authority")
            los_branch_access(user, record["branch_id"], {authority["role"]})
            checker_team = allocation_stage_team("Disbursal", branch_id=record["branch_id"])
            if not checker_team:
                raise HTTPException(409, "Configure the approved Disbursal team before checker review.")
            current = ensure_state(connection,record,user)
            require_query_clearance(connection, record)
            assignment = table("los", "allocation_assignments")
            assigned_team = connection.scalar(select(assignment.c.team_id).where(
                assignment.c.application_id == application_id, assignment.c.stage_code == "Disbursal",
                assignment.c.status == "OPEN", assignment.c.assigned_user_id == record.get("assignee_user_id"),
            ).order_by(assignment.c.id.desc()).limit(1))
            if assigned_team != checker_team["team_id"]:
                raise HTTPException(409, "Restore the case owner's assignment to the approved Disbursal team before checker review.")
            if not allocation_member_available(assigned_team, user, branch_id=record["branch_id"]):
                raise HTTPException(403, "Disbursement checker must be an active member of the approved Disbursal team.")
            if proposal != current.get("disbursement_request"):
                raise HTTPException(409, "The requested disbursement has changed; refresh.")
            check_payout_terms(record,current,proposal)
            if data.decision=="REJECT":
                reason=get_reason_code(data.reason_code,"DISBURSEMENT_REJECTION","Disbursal")
                if not reason:raise HTTPException(422,"Select an active disbursement rejection reason")
                connection.execute(approvals.update().where(approvals.c.id==approval_id).values(status="REJECTED",
                    checker_id=user,comment=data.comment,reason_code=reason["code"],decided_at=now()))
                state=ensure_state(connection,record,user);steps=dict(state.get("step_state") or {})
                steps["Disbursement Approval"]="Rejected";steps["Disbursement Request"]="In Progress"
                connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                    step_state=steps,disbursement_approval={"status":"REJECTED","reason":data.comment},updated_by=user,updated_at=now()))
                transition(connection,record,user,"Disbursal","Disbursement Request","Payout Rejected",data.comment)
            else:
                connection.execute(approvals.update().where(approvals.c.id==approval_id).values(status="APPROVED",
                    checker_id=user,comment=data.comment,decided_at=now()))
                state=ensure_state(connection,record,user);steps=dict(state.get("step_state") or {})
                steps["Disbursement Approval"]="Completed";steps["Payout (UTR)"]="In Progress"
                connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                    disbursement_approval={"status":"APPROVED","approval_id":approval_id,"maker_id":approval["maker_id"],"checker_id":user,"approved_at":now().isoformat(),"proposal_hash":hashlib.sha256(json.dumps(proposal,sort_keys=True).encode()).hexdigest()},
                    step_state=steps,updated_by=user,updated_at=now()))
                transition(connection,record,user,"Disbursal","Payout (UTR)","Ready for Payout",data.comment)
        audit_action(user,record,"DISBURSEMENT_"+data.decision,request,new={"approval_id":approval_id,"decision":data.decision},reason=data.comment)
        if data.decision=="APPROVE":notify_step(user,record,"Payout (UTR)")
        return {"status":"APPROVED" if data.decision=="APPROVE" else "REJECTED"}

    def require_payout_read_access(record, user):
        _, step = step_by_label(record, "Payout (UTR)")
        role = (step or {}).get("owner_role")
        roles = {role.upper()} if isinstance(role, str) else {str(item).upper() for item in (role or [])}
        if not roles.intersection(record["roles"]) or "SUPER_ADMIN" in record["roles"]:
            raise HTTPException(403, "Only an authorized payout officer may access payout execution.")
        los_branch_access(user, record["branch_id"], roles)
        require_pinned_owner(record, user)

    def build_payout_events(record, user, state, proposal, result, schedule, context):
        fee = proposal["fee_breakup"]
        stamp = now().isoformat()
        base = {"application_id": record["id"], "application_number": record["application_number"],
                "branch_id": record["branch_id"], "occurred_at": stamp, "simulated": True}
        gross = str(fee["gross_sanctioned_amount"])
        net = str(fee["net_disbursal"])
        gst = str(sum((Decimal(str(line.get("gst",0))) for line in fee.get("charges",[])),Decimal("0.00")))
        product = {"product_code": record["product_code"], "sub_product_code": record["sub_product_code"] or "STANDARD"}
        if (state.get("sanction") or {}).get("document_mode") == "CONSOLIDATED_PACK":
            # The accepted agreement manifest contains every individual party;
            # the older context signers list can contain only one legacy party.
            role_names = {"Borrower": "borrower", "Co-applicant": "co_borrower", "Guarantor": "guarantor"}
            agreement = next(doc for doc in issued_sanction_documents(state) if doc.get("slot") == "agreement")
            parties = [{"role": role_names[person["role"]], "name": person["name"], "party_key": person["key"]}
                       for person in agreement["signers"] if person.get("role") in role_names]
        else:
            parties = [{"role": item["role"], "name": item["name"]} for item in context.get("signers", [])
                       if item.get("role") in {"borrower","co_borrower","guarantor"} and item.get("name")]
        mandate = state.get("enach") or {}
        fallback = state.get("fallback_payment") or {}
        mandate_summary = {"status": mandate.get("status"), "mode": mandate.get("mode"),
            "reference": mandate.get("mandate_reference"), "umrn": mandate.get("umrn"),
            "fallback": fallback.get("mode") if fallback.get("status") == "APPROVED" else None}
        # Do not invent UMRN for a test mandate.
        if mandate.get("mode") == "MOCK":
            mandate_summary["umrn"] = None
        source_id = record.get("sourcing_employee_id") or record.get("sourced_by_user_id")
        source = employee_snapshot(user,record["branch_id"],source_id) if source_id else None
        branch = branch_snapshot(user,record["branch_id"])
        suffix = result["idempotency_key"]
        accounts = AccountsDisbursementPostedV1(**base,event_id=f"{suffix}:accounts",
            gross_sanctioned_amount=gross, fee_lines=fee.get("charges",[]),
            total_fees=str(fee.get("total_fees",fee.get("total_charges"))),total_gst=gst,
            net_disbursal=net,utr=result["utr"])
        completed=DisbursementCompletedV1(**base,**product,event_id=f"{suffix}:disbursement",
            branch_name=(branch or {}).get("name"), sourcing_employee_id=source_id,
            sourcing_employee_name=(source or {}).get("full_name"),
            sourcing_employee_role=",".join(sorted(role_codes(source_id,record["branch_id"]))) if source_id else None,
            product_name=record["product"].get("product_name"), tenure_months=int(state["sanction"]["tenure_months"]),
            annual_interest_rate=str(state["sanction"]["annual_interest_rate"]), repayment_schedule=schedule.get("schedule",[]),
            gross_sanctioned_amount=gross,fee_lines=fee.get("charges",[]),total_gst=gst,net_disbursal=net,
            utr=result["utr"],bank_details_reference=hashlib.sha256(proposal["account_reference"].encode()).hexdigest(),
            beneficiary_name=proposal["beneficiary_name"],disbursement_date=proposal["disbursement_date"],
            parties=parties,mandate=mandate_summary)
        customer_number = (context.get("template_values", {}).get("application") or {}).get("customer_number")
        boarding=LoanReadyForBoardingV1(**base,**product,event_id=f"{suffix}:boarding",parties=parties,mandate=mandate_summary,
            loan_number=context.get("loan_number"), customer_id=record.get("customer_id"), customer_number=customer_number)
        return [{"name":name,"version":version,"payload":payload.model_dump(mode="json"),"status":"PENDING"}
                for name,version,payload in ((ACCOUNTS_DISBURSEMENT_POSTED,ACCOUNTS_DISBURSEMENT_POSTED_VERSION,accounts),
                    (DISBURSEMENT_COMPLETED,DISBURSEMENT_COMPLETED_VERSION,completed),
                    (LOAN_READY_FOR_BOARDING,LOAN_READY_FOR_BOARDING_VERSION,boarding))]

    def generate_payout_documents(record, user):
        application_id = record["id"]
        state = read_state(application_id) or {}
        payout = state.get("payout") or {}
        if payout.get("status") != "SUCCESS":
            raise HTTPException(409, "Successful payout is required before issuing post-disbursement documents.")
        if payout.get("post_documents"):
            return payout["post_documents"]
        from app.modules.los.public import load_document_context
        context = load_document_context(application_id, user)
        language = (state.get("sanction") or {}).get("customer_acceptance", {}).get("document_language")
        if language not in ("English", "Telugu"):
            raise ValueError("Accepted customer document language is missing.")
        schedule = payout["final_schedule"]
        values = dict(context.get("template_values") or {})
        values.update(schedule=schedule, disbursement={"utr": payout["utr"], "date": payout["disbursement_date"],
            "net_amount": payout["net_disbursal"], "mode": "MOCK"})
        context = dict(context, schedule=schedule, template_values=values)
        rendered = render_post_disbursal(context, "EN" if language == "English" else "TE")
        if not rendered or len({hashlib.sha256(content).hexdigest() for _,content in rendered}) != len(rendered):
            raise ValueError("Post-disbursement document configuration contains missing or duplicate PDFs.")
        docs = table("los", "application_documents")
        issued = []
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            prior = current.get("payout") or {}
            if prior.get("post_documents"):
                return prior["post_documents"]
            if prior.get("idempotency_key") != payout.get("idempotency_key") or prior.get("status") != "SUCCESS":
                raise HTTPException(409, "Payout changed; refresh.")
            for template, content in rendered:
                verify_source(content, hashlib.sha256(content).hexdigest())
                content = mock_payout_pdf(content)
                digest = hashlib.sha256(content).hexdigest()
                verify_source(content, digest)
                filename = f"{record['application_number']}-{template['doc_code'].replace('/', '-')}-{language}-{digest[:10]}.pdf"
                key = put_private_object(f"application/{application_id}/post-disbursement/{uuid.uuid4().hex}_{filename}", content, "application/pdf")
                inserted = connection.execute(docs.insert().values(application_id=application_id, stage="Disbursal",
                    sub_stage="Payout (UTR)", category="POST_DISBURSEMENT",file_name=filename,storage_key=key,
                    mime_type="application/pdf",size_bytes=len(content),sha256=digest,review_status="VERIFIED",
                    uploaded_by=user,uploaded_at=now(),reviewed_by=user,reviewed_at=now(),
                    review_remarks="Generated from approved unsigned post-disbursement template; test payout"))
                issued.append({"id":inserted.inserted_primary_key[0],"category":"POST_DISBURSEMENT","title":template["title"],
                    "doc_code":template["doc_code"],"file_name":filename,"sha256":digest,"language":language,
                    "template_version_id":template["id"],"workflow_configuration_id":template["workflow_configuration_id"],
                    "workflow_configuration_version":template["workflow_configuration_version"],"signing_method":"NONE"})
            connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                payout=dict(prior,post_documents=issued,document_status="ISSUED",document_error=None),
                documents=[*(current.get("documents") or []),*issued],updated_by=user,updated_at=now()))
        return issued

    def finalize_payout_outputs(record, user):
        """Durable event intent; publishing is at-least-once using stable event IDs."""
        try:
            generate_payout_documents(record,user)
        except (ValueError, PDFRendererUnavailable, HTTPException, OSError) as exc:
            message = exc.detail if isinstance(exc, HTTPException) else str(exc)
            with database("los").begin() as connection:
                current = ensure_state(connection,record,user)
                payout = current["payout"]
                if not payout.get("post_documents"):
                    connection.execute(state_table().update().where(state_table().c.application_id==record["id"]).values(
                        payout=dict(payout,document_status="PENDING",document_error=message),updated_at=now(),updated_by=user))
        models = {ACCOUNTS_DISBURSEMENT_POSTED:AccountsDisbursementPostedV1,
            DISBURSEMENT_COMPLETED:DisbursementCompletedV1,LOAN_READY_FOR_BOARDING:LoanReadyForBoardingV1}
        with database("los").begin() as connection:
            current = ensure_state(connection, record, user)
            payout = dict(current["payout"])
            events = [dict(item) for item in payout.get("events",[])]
            for item in events:
                if item["status"] == "PUBLISHED" or (item["name"] == LOAN_READY_FOR_BOARDING and not payout.get("post_documents")):
                    continue
                try:
                    event_bus.publish(item["name"],item["version"],models[item["name"]].model_validate(item["payload"]))
                except Exception:
                    item["status"] = "PENDING"
                    break
                item["status"] = "PUBLISHED"
            payout["events"] = events
            connection.execute(state_table().update().where(state_table().c.application_id==record["id"]).values(
                payout=payout,updated_at=now(),updated_by=user))
        return payout

    @router.post("/cases/{application_id}/payout/outputs")
    def retry_payout_outputs(application_id:int,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user);require_payout_read_access(record,user)
        if not payout_mock_ready() or ((read_state(application_id) or {}).get("payout") or {}).get("status") != "SUCCESS":
            raise HTTPException(409,"Only a successful test payout can issue its pending output documents.")
        result=finalize_payout_outputs(record,user)
        audit_action(user,record,"PAYOUT_OUTPUTS_RETRIED",request,new={"document_status":result.get("document_status")})
        return result

    @router.post("/cases/{application_id}/payout")
    def payout(application_id:int,data:PayoutInput,request:Request,user:int=Depends(actor_dependency)):
        record=case_record(application_id,user)
        require_payout_read_access(record,user)
        state=read_state(application_id) or {}
        prior = state.get("payout") or {}
        if prior.get("status") in {"SUCCESS","PENDING","TIMEOUT"}:
            return dict(prior,replayed=True)
        guard(record,user,"Payout (UTR)")
        if not payout_mock_ready():
            raise HTTPException(409,"Payout is disabled outside explicitly configured non-production MOCK mode.")
        approval=state.get("disbursement_approval") or {}
        proposal=state.get("disbursement_request") or {}
        if approval.get("status")!="APPROVED":
            raise HTTPException(409,"Approved disbursement request is required")
        key=state.get("payout_idempotency_key")
        proposal_hash=hashlib.sha256(json.dumps(proposal,sort_keys=True).encode()).hexdigest()
        if not key or proposal.get("idempotency_key")!=key or approval.get("proposal_hash")!=proposal_hash:
            raise HTTPException(409,"Approved payout details are missing or changed. Request independent re-approval.")
        check_payout_terms(record,state,proposal)
        from app.modules.los.public import load_document_context
        context = load_document_context(application_id,user)
        consolidated = (state.get("sanction") or {}).get("document_mode") == "CONSOLIDATED_PACK"
        # Never board a recalculated schedule that differs from the signed pack.
        # The acceptance/evidence guard below binds this snapshot to sanction.
        schedule = ((state.get("agreement") or {}).get("schedule") if consolidated else context.get("schedule")) or {}
        if not schedule.get("schedule"):
            raise HTTPException(409,"A final repayment schedule is required before payout.")
        outcome=(record["product_configuration"].get("integration_mock") or {}).get("payout","success")
        with database("los").begin() as connection:
            current = ensure_state(connection,record,user)
            prior = current.get("payout") or {}
            if prior.get("status") in {"SUCCESS","PENDING","TIMEOUT"}:
                return dict(prior,replayed=True)
            if current.get("disbursement_approval")!=approval or current.get("disbursement_request")!=proposal or current.get("payout_idempotency_key")!=key:
                raise HTTPException(409,"Payout approval changed; refresh.")
            check_payout_terms(record,current,proposal)
            require_query_clearance(connection, record)
            if (current.get("sanction") or {}).get("document_mode") == "CONSOLIDATED_PACK":
                require_current_consolidated_acceptance(connection, application_id, current)
            try:
                result=submit_payout({"amount":proposal["amount"],"beneficiary_name":proposal["beneficiary_name"],
                    "account_reference":proposal["account_reference"],"payment_mode":proposal["payment_mode"]},key,outcome=outcome)
            except (ValueError,RuntimeError) as exc:
                raise HTTPException(409,"Test payout adapter unavailable; retry after reviewing configuration.") from exc
            attempts=int(current.get("payout_attempts") or 0)+1
            steps=dict(current.get("step_state") or {})
            common={"payout_attempts":attempts,"updated_by":user,"updated_at":now()}
            if result["status"]=="SUCCESS":
                fee=proposal["fee_breakup"]
                result.update({"gross_sanctioned_amount":fee["gross_sanctioned_amount"],"fee_lines":fee.get("charges",[]),
                    "total_fees":fee.get("total_fees",fee.get("total_charges")),"net_disbursal":fee["net_disbursal"],
                    "disbursement_date":proposal["disbursement_date"],"reconciliation_status":"PENDING","final_schedule":schedule,
                    "document_status":"PENDING"})
                result["events"]=build_payout_events(record,user,current,proposal,result,schedule,context)
                steps["Payout (UTR)"]="Completed"
                transition(connection,record,user,"Disbursal","Payout (UTR)","Completed",data.remarks)
                connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                    payout=result,reconciliation_status="PENDING",step_state=steps,**common))
            elif result["status"]=="FAILURE":
                steps["Payout (UTR)"]="Pending";steps["Disbursement Approval"]="Pending";steps["Disbursement Request"]="In Progress"
                transition(connection,record,user,"Disbursal","Disbursement Request","Payout Failed",data.remarks)
                connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                    payout=dict(result,reason=data.remarks),reconciliation_status="FAILURE",payout_idempotency_key=None,
                    disbursement_approval=None,step_state=steps,**common))
            else:
                result["reconciliation_status"]="PENDING_RECONCILIATION"
                connection.execute(state_table().update().where(state_table().c.application_id==application_id).values(
                    payout=dict(result,reason=data.remarks),reconciliation_status="PENDING_RECONCILIATION",**common))
        audit_action(user,record,"PAYOUT_"+result["status"],request,new={"status":result["status"],"utr":result.get("utr"),"attempts":attempts},reason=data.remarks)
        if result["status"]=="SUCCESS":
            result=finalize_payout_outputs(record,user)
        return result

    return router


__all__ = ["create_post_sanction_router"]
