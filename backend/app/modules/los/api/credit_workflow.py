"""Credit and Pre-Sanction workspace endpoints for configured LOS products."""
from datetime import date, datetime, timezone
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
    branch_access, los_branch_access, los_role_codes, branch_employees_by_roles, credit_allocation_candidates, employee_brief, role_codes,
)
from app.modules.integration_adapter.public import analyze_bank_statement, analyze_bureau
from app.modules.masters.public import (
    add_working_hours, get_reason_code, list_reason_codes, list_workflow_templates,
)
from app.modules.product_policy.public import (
    calculate_fee_breakup, calculate_schedule, check_eligibility, get_application_product,
    reconcile_policy_snapshots,
)
from app.shared.db import database, table
from app.modules.los.services import stage_move

logger = logging.getLogger("ayodhya.credit")
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    CREDIT_APPROVED, CREDIT_APPROVED_VERSION, CreditApprovedV1,
    NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1,
)
from app.modules.los.services.application_queries import lock_query_case, require_no_blocking_queries, query_target_roles
from app.modules.los.services.credit_rules import (
    authority_for_amount, calculate_foir, can_access_assigned_credit_case, can_access_credit_queue, choose_analyst,
    approval_action_result, credit_approval_chain, credit_approver_is_independent,
    credit_case_deviation_data, credit_queue_state_query, credit_delegation_is_active,
    credit_analyst_role_codes,
    deviation_authority, elapsed_tat_hours,
    maximum_eligible_amount, resolve_pricing_band, workflow_credit_settings,
    evaluate_cam_readiness, validate_cam_tab, credit_approval_inbox_query,
    cam_decimal, cam_draft_version, CamValidationError, super_admin_decision_denied,
    require_screening_referral, PREOPS_REFERRAL_RULE,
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
    preops_state = table("los", "preops_case_state")

    def now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def roles_for(user_id, branch_id):
        return los_role_codes(user_id, branch_id) | (role_codes(user_id) & {"ADMIN", "SUPER_ADMIN"})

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
            los_branch_access(user_id, branch_id, allowed if write else None)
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
        with database("los").connect() as connection:
            stage_move.require_case_visibility(user_id, record, connection, roles=roles)
            record["stage_move_open"] = bool(stage_move.open_move(connection, record["id"]))
        if write:
            with database("los").connect() as connection:
                # CAM and existing approvals resume only after the Stage Move reply.
                stage_move.require_no_open_move(connection, record["id"])
        try:
            record["product"] = get_application_product(record["product_code"], record["sub_product_code"] or "STANDARD")
        except LookupError as exc:
            raise HTTPException(409, "An approved product version is required for Credit review") from exc
        return record

    def ensure_routed_case_access(user_id, record):
        roles = record["roles"]
        if roles & stage_move.stage_roles("Credit"):
            return
        if roles.intersection({"ADMIN", "SUPER_ADMIN", "CREDIT", "CREDIT_MANAGER", "PRESANCTION"}):
            return
        if "CREDIT_ANALYST" in roles:
            with database("los").connect() as connection:
                assigned_analyst_id = connection.scalar(select(state.c.assigned_analyst_id).where(
                    state.c.application_id == record["id"]))
            if can_access_assigned_credit_case(roles, user_id, assigned_analyst_id):
                return
            if assigned_analyst_id is None:
                raise HTTPException(403, "This case is not allocated to a Credit Analyst. Ask the Credit Manager to assign it in Allocation.")
            raise HTTPException(403, "This Credit case is assigned to another analyst. Ask the Credit Manager to review the allocation.")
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
                deviations.c.appraisal_id == latest_appraisal_id(record["id"]), deviations.c.approver_role.in_(routed_roles),
                or_(deviations.c.status == "PENDING", deviations.c.checker_id == user_id)).limit(1))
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
            raise HTTPException(404, "No pending deviation or credit approval is routed to your role for this case. Ask the assigned analyst to check the current approval authority.")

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
            deviations.c.application_id == record["id"], deviations.c.appraisal_id == latest_appraisal_id(record["id"])).distinct()).scalars().all()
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
        if step and record["sub_stage"] != step and not (step == "Deviations" and record["sub_stage"] == "Deviation Review"):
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
        current = lock_query_case(connection, summary, record["id"])
        if (current["stage"], current["sub_stage"], current["status"], current["stage_entered_at"]) != (record["stage"], record["sub_stage"], record["status"], record["stage_entered_at"]):
            raise HTTPException(409, "Case workflow changed; refresh and retry.")
        stage_move.require_no_open_move(connection, record["id"])
        if action in {"CREDIT_ALLOCATED", "CREDIT_APPRAISAL_SAVED", "CREDIT_RECOMMENDATION_APPROVED",
                      "CONDITIONS_REVIEWED", "CREDIT_APPROVAL_FORWARDED", "CREDIT_APPROVAL_ESCALATED", "CREDIT_APPROVED",
                      "CREDIT_DEVIATION_REVIEW_COMPLETED"}:
            require_no_blocking_queries(connection, table("los", "application_queries"), record["id"])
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
        stage_move.finish_reapproval(connection, record, user_id, to_stage or old_stage, to_step or old_step, status or old_status)
        return stamp

    def read_sections(application_id):
        with database("los").connect() as connection:
            rows = connection.execute(select(sections).where(sections.c.application_id == application_id)).mappings().all()
        result = {row["section_code"]: dict(row.get("payload") or {}) for row in rows}
        # Application stores the occupation and employer category separately.
        # Legacy records may only have the category; never prefer it over the actual occupation.
        for key in ("employment_income", "financial"):
            if key not in result:
                continue
            financial = result[key]
            if not financial.get("employment_type"):
                fallback = str(financial.get("employer_type") or "").strip()
                if fallback.upper() not in {"YES", "NO", "TRUE", "FALSE", "1", "0"}:
                    financial["employment_type"] = fallback
            if financial.get("employment_months") in (None, "") and financial.get("employment_since"):
                try:
                    started = date.fromisoformat(str(financial["employment_since"])[:10])
                    today = now().date()
                    financial["employment_months"] = max(0, (today.year - started.year) * 12 +
                        today.month - started.month - (today.day < started.day)) if started <= today else None
                except ValueError:
                    pass
            if financial.get("existing_emis") in (None, "") and financial.get("monthly_obligations") not in (None, ""):
                financial["existing_emis"] = financial["monthly_obligations"]
        return result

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

    def latest_appraisal_id(application_id):
        return select(appraisals.c.id).where(appraisals.c.application_id == application_id).order_by(
            appraisals.c.version.desc()).limit(1).scalar_subquery()

    def current_deviation_rows(connection, application_id):
        return connection.execute(select(deviations).where(
            deviations.c.application_id == application_id,
            deviations.c.appraisal_id == latest_appraisal_id(application_id))).mappings().all()

    def read_preops_screening(connection, application_id, *, for_update=False):
        query = select(preops_state.c.screening).where(preops_state.c.application_id == application_id)
        if for_update:
            query = query.with_for_update()
        screening = connection.execute(query).scalar_one_or_none() or {}
        if screening.get("credit_handoff") == "CAM_REFERRAL" and (screening.get("bureau") or {}).get("policy_decision") != "REFER":
            raise HTTPException(409, "Pre-Ops referral evidence no longer matches the recorded screening result.")
        return screening

    def deviation_review_blockers(connection, application_id, appraisal):
        rows = current_deviation_rows(connection, application_id)
        blockers = [row["rule_code"] for row in rows if row["status"] != "APPROVED"]
        approved = {row["rule_code"] for row in rows if row["status"] == "APPROVED"}
        screening = read_preops_screening(connection, application_id)
        if screening.get("credit_handoff") == "CAM_REFERRAL" and not any(
            row["rule_code"] == PREOPS_REFERRAL_RULE and row["deviation_type"] == "BUREAU"
            and row["status"] == "APPROVED" and row.get("checker_id") is not None
            and row["checker_id"] != row["maker_id"] for row in rows
        ):
            blockers.append(PREOPS_REFERRAL_RULE)
        for rule in ((appraisal or {}).get("eligibility") or {}).get("rules", []):
            if not rule.get("passed") and rule["rule_code"] not in approved:
                blockers.append(rule["rule_code"])
        return sorted(set(blockers))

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
                      expected_draft_version=None):
        head = ensure_cam_draft_head(connection, application_id, user_id)
        current = current_cam_draft(connection, application_id, for_update=True)
        if current:
            actual = draft_token(current["payload"], current["completed_tabs"],
                                 current["updated_at"], current["cam_version"])
            untouched_new_draft = not current["payload"] and not current["completed_tabs"] and not expected_draft_version
            if not untouched_new_draft and (not expected_draft_version or expected_draft_version != actual):
                logger.warning("CAM draft version conflict application_id=%s tab=%s cam_version=%s expected=%s actual=%s updated_by=%s",
                    application_id, tab_code, current["cam_version"],
                    expected_draft_version[:16] if expected_draft_version else None,
                    actual[:16], current.get("updated_by"))
                raise HTTPException(409, detail={"message":
                    "This CAM changed after you opened it. Reload before saving to avoid overwriting another user's work."})
        cam_version = int(head["current_version"])
        existing = connection.execute(select(appraisal_tab_drafts).where(
            appraisal_tab_drafts.c.application_id == application_id,
            appraisal_tab_drafts.c.cam_version == cam_version,
            appraisal_tab_drafts.c.tab_code == tab_code).with_for_update()).mappings().one_or_none()
        stamp = now()
        prior_tab_values = dict(existing["payload"] or {}) if existing else None
        completed_flag = bool(complete) if complete else bool(existing and existing["is_complete"]
            and dict(existing["payload"] or {}) == values)
        row_values = {"payload": values, "is_complete": completed_flag,
            "updated_by": user_id, "updated_at": stamp}
        if existing:
            connection.execute(appraisal_tab_drafts.update().where(
                appraisal_tab_drafts.c.application_id == application_id,
                appraisal_tab_drafts.c.cam_version == cam_version,
                appraisal_tab_drafts.c.tab_code == tab_code).values(**row_values))
        else:
            connection.execute(appraisal_tab_drafts.insert().values(
                application_id=application_id, cam_version=cam_version,
                tab_code=tab_code, **row_values))
        # Retain the old eligibility values for review, but require a fresh policy
        # run whenever an input to that result actually changes.
        if tab_code in {"income", "bureau", "bank_analysis", "proposed_terms"} and prior_tab_values != values:
            connection.execute(appraisal_tab_drafts.update().where(
                appraisal_tab_drafts.c.application_id == application_id,
                appraisal_tab_drafts.c.cam_version == cam_version,
                appraisal_tab_drafts.c.tab_code == "eligibility").values(
                    is_complete=False, updated_by=user_id, updated_at=stamp))
        connection.execute(appraisal_draft_heads.update().where(
            appraisal_draft_heads.c.application_id == application_id).values(
                status="DRAFT", updated_by=user_id, updated_at=stamp,
                reopen_reason=None))
        loaded = current_cam_draft(connection, application_id)
        return loaded, stamp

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

    class AppraisalSubmitInput(BaseModel):
        draft_version: str | None = None

    class AppraisalDraftInput(BaseModel):
        tab_code: str = Field(pattern="^(applicant|income|bureau|bank_analysis|eligibility|proposed_terms|risks)$")
        values: dict
        draft_version: str | None = None
        mark_complete: bool = True

    class EligibilityPreviewInput(BaseModel):
        proposal: dict
        assessed_values: dict
        manual_bank_summary: dict = Field(default_factory=dict)
        bureau_summary: dict = Field(default_factory=dict)
        draft_version: str | None = None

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
        # All Credit roles may see the relevant queue, without gaining write authority.
        if roles.intersection(analyst_roles) and not roles.intersection(manager_roles):
            person = employee_brief(user, branch_id, user)
            for row in result:
                row["assigned_analyst_name"] = (person or {}).get("full_name") or "Credit Analyst"
        if not roles.intersection(manager_roles | analyst_roles):
            scoped = []
            for row in result:
                try:
                    ensure_routed_case_access(user, case_record(row["id"], user))
                    scoped.append(row)
                except HTTPException as exc:
                    if exc.status_code not in {403, 404, 409}:
                        raise
            result = scoped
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
            appraisal_draft_row = current_cam_draft(connection, application_id)
            loan_number_row = connection.execute(select(loan_numbers).where(
                loan_numbers.c.application_id == application_id)).mappings().one_or_none()
            approval_rows = connection.execute(select(approval_chain).where(
                approval_chain.c.application_id == application_id).order_by(
                approval_chain.c.chain_version.desc(), approval_chain.c.level_order)).mappings().all()
            recommendation_row = connection.execute(select(decisions).where(
                decisions.c.application_id == application_id,
                decisions.c.decision_type == "RECOMMENDATION",
                decisions.c.decision == "APPROVE", decisions.c.status == "APPROVED"
            ).order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
            final_approval_row = connection.execute(select(decisions).where(
                decisions.c.application_id == application_id,
                decisions.c.decision_type == "FINAL_CREDIT_APPROVAL"
            ).order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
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
        case_deviations, deviation_types = credit_case_deviation_data(
            [row for row in case_deviation_rows if latest and row["appraisal_id"] == latest["id"]], deviation_matrix)
        recorded_codes = {item["rule_code"] for item in case_deviations}
        unrecorded_failures = [rule for rule in ((latest or {}).get("eligibility") or {}).get("rules", [])
            if not rule.get("passed") and rule["rule_code"] not in recorded_codes]
        for deviation in case_deviations:
            deviation["can_decide"] = (record["stage"] == "Credit" and record["sub_stage"] in {"Deviations", "Deviation Review"}
                and deviation["status"] == "PENDING" and deviation["maker_id"] != user
                and deviation["approver_role"] in record["roles"])
            if deviation["status"] == "PENDING":
                people = branch_employees_by_roles(user, record["branch_id"], [deviation["approver_role"]])
                deviation["eligible_approvers"] = [{"id": p["id"], "name": p["full_name"]}
                    for p in people if p["id"] != deviation["maker_id"]]

        deviation_types_source = "APPROVED"
        environment = os.getenv("ENVIRONMENT", "development").strip().lower()
        if environment in {"dev", "development", "test", "testing"}:
            # Show seeded draft choices in local/test screens so the fields are
            # usable. These choices are explicitly marked and never feed the
            # decision path, which still reads approved product policies only.
            policy_master = table("los", "policy_master")
            with database("los").connect() as connection:
                draft_row = connection.execute(select(policy_master.c.policy_value).where(
                    policy_master.c.product_code == record["product_code"],
                    policy_master.c.policy_key == config.get("deviation_matrix_policy_key", "credit_deviation_approval_matrix"),
                    policy_master.c.status.in_(("DRAFT_PENDING_APPROVAL", "PENDING_APPROVAL")),
                    policy_master.c.effective_from <= now().date(),
                    or_(policy_master.c.effective_to.is_(None), policy_master.c.effective_to >= now().date())
                ).order_by(policy_master.c.version.desc()).limit(1)).scalar_one_or_none()
            if draft_row:
                _, draft_deviation_types = credit_case_deviation_data([], draft_row)
                if draft_deviation_types:
                    deviation_types = sorted(set(deviation_types) | set(draft_deviation_types))
                    deviation_types_source = "DEVELOPMENT_SAMPLE_PENDING_APPROVAL"
        safe_appraisals = [{key: value for key, value in dict(row).items() if key != "memo_pdf"}
                           for row in appraisal_rows]
        assigned_analyst = (employee_brief(user, record["branch_id"], int(state_info["assigned_analyst_id"]))
                            if state_info and state_info["assigned_analyst_id"] else None)
        declared_financial = sections_data.get("employment_income") or sections_data.get("financial") or {}
        declared_cam = {"monthly_salary": declared_financial.get("net_salary") or declared_financial.get("monthly_salary"),
            "other_income": declared_financial.get("other_income", 0),
            "declared_obligations": declared_financial.get("existing_emis", declared_financial.get("existing_obligations", 0)),
            "employment_type": declared_financial.get("employment_type"),
            "months_with_current_employer": declared_financial.get("employment_months")}
        cam_readiness = evaluate_cam_readiness(
            dict(appraisal_draft_row["payload"] or {}) if appraisal_draft_row else {},
            list(appraisal_draft_row["completed_tabs"] or []) if appraisal_draft_row else [],
            declared=declared_cam)
        approval_chain_data = []
        for row in approval_rows:
            item = dict(row)
            person_id = row["assigned_to"] or row["decided_by"]
            principal = employee_brief(user, record["branch_id"], int(person_id)) if person_id else None
            if not principal and row["status"] == "PENDING":
                people = branch_employees_by_roles(user, record["branch_id"], [row["role_code"]])
                principal = people[0] if people else None
            item["approver_name"] = (principal or {}).get("full_name") or row["role_code"].replace("_", " ").title()
            approval_chain_data.append(item)
        active_approval = next((item for item in approval_chain_data if item["status"] == "PENDING"), None)
        tat_due = state_info["tat_due_at"] if state_info else None
        tat_setup_message = None
        if not tat_due and state_info and state_info["assigned_analyst_id"] and record["stage"] == "Credit":
            hours = policy_value(record, "tat_credit_hours")
            if hours is not None and record["stage_entered_at"]:
                try:
                    tat_due = add_working_hours(record["stage_entered_at"], Decimal(str(hours)), record["branch_id"])
                except (RuntimeError, ValueError, TypeError, InvalidOperation):
                    tat_setup_message = "Configure working hours and the approved Credit TAT policy"
            else:
                tat_setup_message = "Approved Credit TAT policy is not configured"

        return {"application_id": application_id, "application_number": record["application_number"],
            "branch_id": record["branch_id"], "stage": record["stage"], "step": record["sub_stage"],
            "status": record["status"], "stage_move_open": record.get("stage_move_open", False), "stage_entered_at": record["stage_entered_at"],
            "requested_amount": str(record["requested_amount"]), "tenure_months": record["tenure_months"],
            "product_code": record["product_code"], "sub_product_code": record["sub_product_code"],
            "product_limits": {key: product.get(key) for key in ("amount_min", "amount_max", "tenure_min", "tenure_max", "rate_min_pa", "rate_max_pa")},
            "product_name": product.get("product_name"), "product_configuration": product.get("configuration"),
            "policy_versions": product.get("policy_versions"), "roles": sorted(record["roles"]),
            "assigned_analyst_id": state_info["assigned_analyst_id"] if state_info else None,
            "assigned_analyst_name": (assigned_analyst or {}).get("full_name"),
            "priority": state_info["priority"] if state_info else "NORMAL",
            "tat_due_at": tat_due, "tat_setup_message": tat_setup_message,
            "tat_breached": bool(tat_due and now() > tat_due),
            "decision_locked_at": state_info["decision_locked_at"].isoformat() if state_info and state_info["decision_locked_at"] else None,
            "final_approval_role": final_authority.get("role") if final_authority else None,
            "step_state": (state_info["step_state"] or {}) if state_info else {},
            "sections": sections_data, "bureau_summary": analyze_bureau(bureau_source, "MOCK"),
            "appraisals": safe_appraisals,
            "deviations": case_deviations,
            "unrecorded_deviation_rules": unrecorded_failures,
            "deviation_history": [dict(row) for row in case_deviation_rows if not latest or row["appraisal_id"] != latest["id"]],
            "conditions": [dict(row) for row in condition_rows],
            "assignments": [dict(row) for row in assignment_rows],
            "loan_number": dict(loan_number_row) if loan_number_row else None,
            "loan_number_next": True,
            "approval_chain": approval_chain_data,
            "current_approval": active_approval,
            "current_approval_banner": ({"role": active_approval["role_code"].replace("_", " ").title(),
                "name": active_approval["approver_name"],
                "since": active_approval["started_at"].isoformat() if active_approval["started_at"] else None,
                "tat_due_at": tat_due.isoformat() if tat_due else None}
                if active_approval else None),
            "recommendation": dict(recommendation_row) if recommendation_row else None,
            "final_approval": dict(final_approval_row) if final_approval_row else None,
            "appraisal_draft": ({"payload": dict(appraisal_draft_row["payload"] or {}),
                "completed_tabs": list(appraisal_draft_row["completed_tabs"] or []),
                "updated_at": appraisal_draft_row["updated_at"].isoformat() if appraisal_draft_row["updated_at"] else None,
                "cam_version": appraisal_draft_row["cam_version"],
                "status": appraisal_draft_row["status"],
                "draft_version": draft_token(appraisal_draft_row["payload"],
                    appraisal_draft_row["completed_tabs"], appraisal_draft_row["updated_at"],
                    appraisal_draft_row["cam_version"])}
                if appraisal_draft_row else {"payload": {}, "completed_tabs": [], "cam_version": 1, "status": "DRAFT"}),
            "cam_readiness": cam_readiness,
            "analyst_candidates": analyst_candidates,
            "deviation_types": deviation_types,
            "deviation_types_source": deviation_types_source,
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
            step_state.pop("Credit Allocation", None)
            step_state[appraisal_step] = "In Progress"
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

    @router.get("/cases/{application_id}/appraisal/draft")
    def get_appraisal_draft(application_id: int, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"})
        ensure_routed_case_access(user, record)
        if record["stage"] != "Credit":
            raise HTTPException(409, "CAM draft is available while the case is in Credit")
        with database("los").connect() as connection:
            draft = current_cam_draft(connection, application_id)
        if not draft:
            return {"application_id": application_id, "payload": {}, "completed_tabs": [],
                "cam_version": 1, "status": "DRAFT", "draft_version": None,
                "updated_at": None, "readiness": evaluate_cam_readiness({}, [], declared={})}
        source = read_sections(application_id)
        financial = source.get("employment_income") or source.get("financial", {})
        declared = {"monthly_salary": financial.get("net_salary") or financial.get("monthly_salary"),
            "other_income": financial.get("other_income", 0),
            "declared_obligations": financial.get("existing_emis", financial.get("existing_obligations", 0)),
            "employment_type": financial.get("employment_type"),
            "months_with_current_employer": financial.get("employment_months")}
        return {"application_id": application_id, "payload": draft["payload"],
            "completed_tabs": draft["completed_tabs"], "cam_version": draft["cam_version"],
            "status": draft["status"], "reopen_reason": draft["reopen_reason"],
            "draft_version": draft_token(draft["payload"], draft["completed_tabs"],
                draft["updated_at"], draft["cam_version"]),
            "updated_at": draft["updated_at"].isoformat() if draft["updated_at"] else None,
            "readiness": evaluate_cam_readiness(draft["payload"], draft["completed_tabs"], declared=declared)}

    @router.post("/cases/{application_id}/appraisal/draft")
    def save_appraisal_draft(application_id: int, data: AppraisalDraftInput, request: Request,
                             user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        values = dict(data.values or {})
        tab = data.tab_code
        with database("los").connect() as connection:
            existing_draft = current_cam_draft(connection, application_id)
        saved_preview = (((existing_draft["payload"] or {}).get("eligibility") or {}).get("preview")
                         if existing_draft else None)
        source_sections = read_sections(application_id)
        financial = source_sections.get("employment_income") or source_sections.get("financial", {})
        declared = {
            "monthly_salary": financial.get("net_salary") or financial.get("monthly_salary"),
            "other_income": financial.get("other_income", 0),
            "declared_obligations": financial.get("existing_emis", financial.get("existing_obligations", 0)),
            "employment_type": financial.get("employment_type"),
            "months_with_current_employer": financial.get("employment_months"),
        }
        try:
            if data.mark_complete:
                validate_cam_tab(tab, values, declared=declared, saved_policy_preview=saved_preview)
        except ValueError as exc:
            message = str(exc)
            field = {
                "Applicant": "analyst_remarks", "Assessed monthly salary": "monthly_salary",
                "Assessed other income": "other_income", "Assessed obligations": "declared_obligations",
                "reason for changing": "adjustment_reason", "Bureau score": "score",
                "Active loans": "active_loan_count", "Overdue amount": "overdue_amount",
                "report date": "report_date", "active loans": "active_loan_details",
                "Average bank balance": "average_balance", "Salary credits": "salary_credit_count",
                "Average salary credit": "salary_credit_average", "Bank bounce": "bounce_count",
                "Monthly EMI debits": "emi_debits", "Eligibility": "eligibility",
                "Amount": "amount", "Proposed annual rate": "annual_rate_pct",
                "Proposed tenure": "tenure_months", "Risks and mitigants": "risks",
            }
            field_name = next((name for prefix, name in field.items() if prefix.lower() in message.lower()), "tab")
            if "risks and mitigants" in message.lower():
                field_name = "risks"
                message = "Write at least 10 characters about the risks."
            elif "mitigants" in message.lower():
                field_name = "mitigants"
                message = "Write at least 10 characters about the mitigants."
            if isinstance(exc, CamValidationError):
                errors = exc.issues
            else:
                # Convert legacy validator messages to a safe label and field target.
                from app.modules.los.services.credit_rules import cam_field_issue
                errors = [cam_field_issue(tab, field_name, message)]
            raise HTTPException(422, detail={"message": message, "errors": errors}) from exc

        if tab == "eligibility":
            preview = values.get("preview") or {}
            existing_deviations = {str(row.get("rule_code")): row for row in values.get("deviations", [])}
            values["deviations"] = [
                existing_deviations.get(str(rule.get("rule_code")), {
                    "rule_code": rule.get("rule_code"), "actual_value": rule.get("actual_value"),
                    "policy_value": rule.get("threshold"), "status": "PENDING",
                })
                for rule in preview.get("rules", [])
                if not rule.get("passed")
                and not str(rule.get("rule_code", "")).startswith("POLICY_REQUIRED_")
            ]
        with database("los").begin() as connection:
            current, saved_at = write_cam_tab(connection, application_id, user,
                tab, values, complete=data.mark_complete,
                expected_draft_version=data.draft_version)
            payload = current["payload"]
            completed = current["completed_tabs"]
        audit(user, record, "CAM_TAB_SAVED", new_value={"tab": tab, "completed_tabs": completed},
              request=request)
        readiness = evaluate_cam_readiness(payload, completed, declared=declared)
        return {"payload": payload, "completed_tabs": completed,
            "cam_version": current["cam_version"], "status": current["status"],
            "updated_at": saved_at.isoformat(),
            "draft_version": draft_token(payload, completed, saved_at, current["cam_version"]),
            "readiness": readiness}

    @router.post("/cases/{application_id}/appraisal/eligibility-preview")
    def preview_appraisal_eligibility(application_id: int, data: EligibilityPreviewInput,
                                      request: Request, user: int = Depends(actor_dependency)):
        try:
            # The policy master is authoritative. Refresh its read-store snapshot
            # before resolving product policies for a newly approved CAM check.
            reconcile_policy_snapshots()
        except Exception as exc:
            logger.exception("Could not refresh policy snapshots for CAM eligibility application_id=%s", application_id)
            raise HTTPException(503, "Approved policy settings could not be refreshed. Retry the eligibility check.") from exc
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        source = read_sections(application_id)
        financial = data.assessed_values
        try:
            income = cam_decimal(financial.get("monthly_salary"), "Assessed monthly salary") + cam_decimal(
                financial.get("other_income"), "Assessed other income")
            obligations = cam_decimal(financial.get("declared_obligations"), "Assessed obligations")
            bank = data.manual_bank_summary or {}
            obligations += cam_decimal(bank.get("emi_debits"), "Monthly EMI debits")
            bureau_source = source.get("bureau", {}).get("summary") or source.get("bureau", {})
            bureau = analyze_bureau(data.bureau_summary or bureau_source, "MOCK")
            obligations += sum((cam_decimal(row.get("emi"), "Bureau EMI") for row in bureau.get("active_loans", [])
                                if isinstance(row, dict)), Decimal("0"))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        proposal = data.proposal or {}
        try:
            if proposal.get("amount") and proposal.get("annual_rate_pct") and proposal.get("tenure_months"):
                preview_schedule = calculate_schedule(Decimal(str(proposal["amount"])), Decimal(str(proposal["annual_rate_pct"])),
                    int(proposal["tenure_months"]), application={"id": application_id, "application_id": application_id,
                    "product_code": record["product_code"], "sub_product_code": record["sub_product_code"] or "STANDARD",
                    "requested_amount": str(proposal["amount"]), "sanctioned_amount": str(proposal["amount"]),
                    "annual_interest_rate": str(proposal["annual_rate_pct"]), "tenure_months": int(proposal["tenure_months"])}, actor_id=user)
                obligations += Decimal(str(preview_schedule["emi"]))
        except (LookupError, ValueError, InvalidOperation, TypeError, ArithmeticError, OverflowError):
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
            eligibility = require_screening_referral(eligibility, read_preops_screening(connection, application_id))
            current = current_cam_draft(connection, application_id, for_update=True)
            eligibility_tab = {"preview": eligibility, "deviations": []}
            current, saved_at = write_cam_tab(connection, application_id, user, "eligibility",
                eligibility_tab, complete=False, expected_draft_version=data.draft_version)
            payload, completed = current["payload"], current["completed_tabs"]
        audit(user, record, "CAM_ELIGIBILITY_PREVIEWED", new_value={"rule_count": len(eligibility.get("rules", [])),
            "failed_rule_count": sum(1 for rule in eligibility.get("rules", []) if not rule.get("passed"))},
            request=request)
        return {"foir_pct": str(foir) if foir is not None else None,
            "draft_version": draft_token(payload, completed, saved_at, current["cam_version"]),
            "cam_version": current["cam_version"], "saved_at": saved_at.isoformat(), **eligibility}

    @router.post("/cases/{application_id}/appraisal/terms-preview")
    def preview_appraisal_terms(application_id: int, data: TermsPreviewInput,
                                request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        product = record["product"]
        try:
            amount_min = cam_decimal(product.get("amount_min"), "Approved product minimum amount")
            amount_max = cam_decimal(product.get("amount_max") or data.amount, "Approved product maximum amount")
            tenure_min = int(product.get("tenure_min") or 1)
            tenure_max = int(product.get("tenure_max") or data.tenure_months)
            rate_min = cam_decimal(product.get("rate_min_pa"), "Approved product minimum rate")
            rate_max = cam_decimal(product.get("rate_max_pa"), "Approved product maximum rate")
        except (TypeError, ValueError) as exc:
            raise HTTPException(409, "Approved product limits are incomplete or invalid. Ask an administrator to review the product.") from exc
        if data.amount < amount_min or data.amount > amount_max:
            raise HTTPException(422, "Proposed loan amount is outside approved product limits")
        if data.tenure_months < tenure_min or data.tenure_months > tenure_max:
            raise HTTPException(422, "Proposed tenure is outside approved product limits")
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
        except (LookupError, ValueError, InvalidOperation, TypeError, ArithmeticError, OverflowError) as exc:
            raise HTTPException(409, f"Terms could not be calculated from approved product settings: {exc}") from exc
        if fees.get("is_draft") or schedule.get("is_draft"):
            raise HTTPException(409, "Terms require approved product and fee settings")
        audit(user, record, "CAM_TERMS_PREVIEWED", new_value={"product_code": record["product_code"],
            "amount": str(data.amount), "tenure_months": data.tenure_months}, request=request)
        return {"emi": schedule["emi"], "apr_pct": schedule.get("apr_pct"), "fees": fees,
                "policy_versions": schedule.get("policy_versions") or fees.get("policy_versions")}

    @router.post("/cases/{application_id}/appraisal")
    def save_appraisal(application_id: int, data: AppraisalSubmitInput, request: Request,
                       user: int = Depends(actor_dependency)):
        try:
            reconcile_policy_snapshots()
        except Exception as exc:
            logger.exception("Could not refresh policy snapshots for CAM submission application_id=%s", application_id)
            raise HTTPException(503, "Approved policy settings could not be refreshed. Retry CAM submission.") from exc
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "CREDIT_ANALYST"}, write=True)
        require_assigned_appraiser(record, user)
        if not data.draft_version:
            raise HTTPException(422, detail={"message": "Save the CAM tabs and refresh the case before submitting."})
        config = credit_config(record)
        with database("los").connect() as connection:
            saved_draft = current_cam_draft(connection, application_id)
        if not saved_draft:
            raise HTTPException(409, detail={"message": "Save the CAM tabs before submitting.", "missing_fields": []})
        draft_payload = dict(saved_draft["payload"] or {})
        current_version = draft_token(draft_payload, saved_draft["completed_tabs"],
                                      saved_draft["updated_at"], saved_draft["cam_version"])
        if data.draft_version != current_version:
            raise HTTPException(409, detail={"message": "The saved CAM changed. Refresh the case and submit the latest version."})
        submitted_draft_version = data.draft_version
        source = read_sections(application_id)
        financial = source.get("employment_income", source.get("financial", {}))
        declared = {
            "monthly_salary": financial.get("net_salary") or financial.get("monthly_salary"),
            "other_income": financial.get("other_income", 0),
            "declared_obligations": financial.get("existing_emis", financial.get("existing_obligations", 0)),
            "employment_type": financial.get("employment_type"),
            "months_with_current_employer": financial.get("employment_months"),
        }
        readiness = evaluate_cam_readiness(draft_payload, saved_draft["completed_tabs"], declared=declared)
        if not readiness["ready"]:
            missing_fields = readiness.get("missing_fields", [])
            if not missing_fields:
                missing_fields = [{"tab_code": item["tab_code"], "tab": item["tab"],
                    "field": item["field"], "field_id": item["field"], "field_label": item["label"],
                    "message": f"{item['tab']} tab must be saved"}
                    for item in readiness["items"] if not item["done"]]
            raise HTTPException(422, detail={"message": "Complete the CAM fields listed below.",
                "missing_fields": missing_fields, "errors": missing_fields})
        # The request contains only an optimistic draft version. Build all CAM
        # input from the server's saved tab values to prevent payload drift.
        saved_bureau = dict(draft_payload.get("bureau") or {})
        bureau_summary = saved_bureau if saved_bureau.get("source") == "MANUAL" else {}
        proposal = dict((draft_payload.get("proposed_terms") or {}).get("terms") or {})
        saved_risks = draft_payload.get("risks") or {}
        risks = [item.strip() for item in str(saved_risks.get("risks") or "").splitlines() if item.strip()]
        mitigants = [item.strip() for item in str(saved_risks.get("mitigants") or "").splitlines() if item.strip()]
        strengths = [item.strip() for item in str(saved_risks.get("strengths") or "").splitlines() if item.strip()]
        comments = [str((draft_payload.get("applicant") or {}).get("analyst_remarks") or "")]
        manual_bank_summary = dict(draft_payload.get("bank_analysis") or {})
        assessed_values = dict((draft_payload.get("income") or {}).get("assessed_values") or {})
        adjustment_reason = (draft_payload.get("income") or {}).get("adjustment_reason")
        deviations_data = [SimpleNamespace(**item) for item in
            (draft_payload.get("eligibility", {}).get("deviations") or [])]
        data = SimpleNamespace(assessed_values=assessed_values, adjustment_reason=adjustment_reason,
            manual_bank_summary=manual_bank_summary,
            bank_statement={"transactions": [], "monthly_balances": []},
            bureau_summary=bureau_summary, proposal=proposal, risks=risks, mitigants=mitigants,
            strengths=strengths, comments=comments, deviations=deviations_data)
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
        with database("los").connect() as connection:
            submitted_screening = read_preops_screening(connection, application_id)
        eligibility = require_screening_referral(eligibility, submitted_screening)
        missing_policy_rules = [rule for rule in eligibility.get("rules", [])
                                if not rule.get("passed") and
                                str(rule.get("rule_code", "")).startswith("POLICY_REQUIRED_")]
        if missing_policy_rules:
            names = {
                "POLICY_REQUIRED_BUREAU_MIN_SCORE": "Bureau minimum score",
                "POLICY_REQUIRED_EMPLOYER_MIN_MONTHS": "Minimum months with employer",
                "POLICY_REQUIRED_FOIR_MAX_PCT": "Maximum FOIR",
            }
            raise HTTPException(409, detail={
                "message": "CAM cannot be submitted until the missing policy values are approved and effective. Ask an administrator to configure them in Masters > Policies.",
                "missing_policies": [{"rule_code": rule["rule_code"],
                    "label": names.get(rule["rule_code"], rule["rule_code"].removeprefix("POLICY_REQUIRED_").replace("_", " ").title())}
                    for rule in missing_policy_rules],
            })
        if product_rate_min:
            max_eligible = maximum_eligible_amount(income, obligations,
                policy_value(record, "foir_max_pct", required=True), proposed_rate,
                proposed_tenure, product.get("amount_min"), product.get("amount_max"))
        else:
            raise HTTPException(409, "Approved product interest range is required")
        failed_rules = [row for row in eligibility.get("rules", [])
                        if not row.get("passed") and
                        not str(row.get("rule_code", "")).startswith("POLICY_REQUIRED_")]
        deviation_inputs = {row.rule_code: row for row in data.deviations}
        matrix = policy_value(record, config.get("deviation_matrix_policy_key", "credit_deviation_approval_matrix"), required=bool(failed_rules or data.deviations))
        if isinstance(matrix, dict) and "value" in matrix: matrix = matrix["value"]
        pending_deviations = []
        for rule in failed_rules:
            requested = deviation_inputs.get(rule["rule_code"])
            if requested is None:
                raise HTTPException(422, {"message": "Every failed policy rule needs a deviation reason and mitigant",
                                          "failed_rules": failed_rules})
            required_type = rule.get("required_deviation_type")
            if required_type and requested.deviation_type != required_type:
                raise HTTPException(422, f"{rule['rule_code']} requires {required_type} deviation approval.")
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
            connection.execute(select(applications.c.id).where(
                applications.c.id == application_id).with_for_update()).first()
            if read_preops_screening(connection, application_id, for_update=True) != submitted_screening:
                raise HTTPException(409, "Pre-Ops screening changed; refresh eligibility before submitting CAM.")
            locked_draft = current_cam_draft(connection, application_id, for_update=True)
            if not locked_draft or draft_token(locked_draft["payload"], locked_draft["completed_tabs"],
                    locked_draft["updated_at"], locked_draft["cam_version"]) != submitted_draft_version:
                raise HTTPException(409, detail={"message":
                    "The saved CAM changed before submission. Reload and submit the latest version."})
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
            step_state["Deviations"] = "In Progress" if pending_deviations else "Skipped"
            step_state["Recommendation"] = "Pending" if pending_deviations else "In Progress"
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                step_state=step_state, updated_at=timestamp))
            next_step = "Deviations" if pending_deviations else "Recommendation"
            history_row(connection, user, record, "CREDIT_APPRAISAL_SAVED", to_step=next_step,
                status="Pending Review", remarks="Credit appraisal submitted",
                details={"appraisal_id": appraisal_id, "version": version,
                         "eligibility": eligibility, "deviation_count": len(pending_deviations)})
            connection.execute(appraisal_draft_heads.update().where(
                appraisal_draft_heads.c.application_id == application_id,
                appraisal_draft_heads.c.current_version == saved_draft["cam_version"]).values(
                    status="SUBMITTED", updated_by=user, updated_at=timestamp))
        audit(user, record, "CREDIT_APPRAISAL_SAVED", new_value={"appraisal_version": version,
            "eligibility": eligibility, "maximum_eligible_amount": str(max_eligible)}, request=request)
        for entry in pending_deviations:
            for approver in branch_employees_by_roles(user, record["branch_id"], [entry[3]["role"]]):
                if approver["id"] != user:
                    notify(approver["id"], "CREDIT_DEVIATION_ROUTED", variables={"application_number": record["application_number"],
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
            current_draft = current_cam_draft(connection, application_id, for_update=True)
            head = connection.execute(select(appraisal_draft_heads).where(
                appraisal_draft_heads.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            if not current_draft or not head:
                raise HTTPException(409, "Saved CAM version is unavailable; it cannot be reopened safely")
            prior_version = int(head["current_version"])
            next_version = prior_version + 1
            stamp = now()
            prior_tabs = connection.execute(select(appraisal_tab_drafts).where(
                appraisal_tab_drafts.c.application_id == application_id,
                appraisal_tab_drafts.c.cam_version == prior_version).order_by(
                    appraisal_tab_drafts.c.tab_code)).mappings().all()
            for tab_row in prior_tabs:
                connection.execute(appraisal_tab_drafts.insert().values(
                    application_id=application_id, cam_version=next_version,
                    tab_code=tab_row["tab_code"], payload=dict(tab_row["payload"] or {}),
                    is_complete=bool(tab_row["is_complete"]), updated_by=user, updated_at=stamp))
            connection.execute(appraisal_draft_heads.update().where(
                appraisal_draft_heads.c.application_id == application_id).values(
                    current_version=next_version, status="DRAFT", updated_by=user,
                    updated_at=stamp, reopen_reason=data.reason.strip()))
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
            history_row(connection, user, record, "CREDIT_APPRAISAL_REOPENED", to_step=cam_step,
                status="In Progress", remarks=data.reason.strip(), details={"prior_version": latest["version"]})
        audit(user, record, "CREDIT_APPRAISAL_REOPENED", new_value={"prior_version": latest["version"]},
            reason=data.reason.strip(), request=request)
        return {"status": "REOPENED", "step": cam_step, "prior_version": latest["version"]}

    @router.post("/cases/{application_id}/deviations/{deviation_id}/decision")
    def decide_deviation(application_id: int, deviation_id: int, data: ReviewDecisionInput,
                         request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, write=True)
        stage_guard(record, "Credit", "Deviations")
        with database("los").begin() as connection:
            locked = connection.execute(select(summary.c.stage, summary.c.sub_stage, summary.c.status).where(
                summary.c.application_id == application_id).with_for_update()).mappings().one()
            stage_guard(locked, "Credit", "Deviations")
            appraisal = latest_appraisal(connection, application_id)
            deviation = connection.execute(select(deviations).where(deviations.c.id == deviation_id,
                deviations.c.application_id == application_id).with_for_update()).mappings().one_or_none()
            if not deviation or not appraisal or deviation["appraisal_id"] != appraisal["id"]:
                raise HTTPException(404, "Deviation is not part of the current CAM version")
            if deviation["maker_id"] == user:
                raise HTTPException(403, "Deviation maker and checker must be different employees")
            if deviation["approver_role"] not in record["roles"] or deviation["approver_role"] in {"ADMIN", "SUPER_ADMIN"}:
                raise HTTPException(403, f"This deviation requires {deviation['approver_role']} approval for this branch")
            los_branch_access(user, record["branch_id"], {deviation["approver_role"]})
            if deviation["status"] != "PENDING":
                raise HTTPException(409, "Deviation has already been decided")
            reason = get_reason_code(data.reason_code, "DEVIATION", "Credit") if data.decision == "REJECT" else None
            if data.decision == "REJECT" and not reason:
                raise HTTPException(422, "Select an active reason code to reject the deviation")
            new_status = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "SEND_BACK": "SENT_BACK"}[data.decision]
            connection.execute(deviations.update().where(deviations.c.id == deviation_id).values(
                status=new_status, checker_id=user, checker_comment=data.comment, updated_at=now()))
            next_step = advance_deviation_review(connection, record, user, appraisal,
                "DEVIATION_" + data.decision, data.comment, {"deviation_id": deviation_id, "decision": data.decision})
        audit(user, record, "DEVIATION_" + data.decision, old_value={"status": deviation["status"]},
            new_value={"status": new_status, "deviation_id": deviation_id}, reason=data.comment, request=request)
        return {"id": deviation_id, "status": new_status, "next_step": next_step}

    def advance_deviation_review(connection, record, user, appraisal, action, remarks, details=None, *, require_ready=False):
        application_id = record["id"]
        blockers = deviation_review_blockers(connection, application_id, appraisal)
        if require_ready and blockers:
            raise HTTPException(409, "Deviation approval or CAM correction is still required: " + ", ".join(blockers))
        current_state = state_row(connection, application_id)
        step_state = dict(current_state.get("step_state") or {})
        next_step = "Deviations"
        if not blockers:
            step_state["Deviations"] = "Completed"
            step_state["Recommendation"] = "In Progress"
            next_step = "Recommendation"
        connection.execute(state.update().where(state.c.application_id == application_id).values(
            step_state=step_state, updated_at=now()))
        history_row(connection, user, record, action, to_step=next_step, status="Pending Review",
            remarks=remarks, details=details)
        return next_step

    @router.post("/cases/{application_id}/deviations/complete")
    def complete_deviation_review(application_id: int, request: Request, user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER"}, write=True)
        stage_guard(record, "Credit", "Deviations")
        with database("los").begin() as connection:
            locked = connection.execute(select(summary.c.stage, summary.c.sub_stage, summary.c.status).where(
                summary.c.application_id == application_id).with_for_update()).mappings().one()
            stage_guard(locked, "Credit", "Deviations")
            appraisal = latest_appraisal(connection, application_id)
            current = state_row(connection, application_id)
            if current.get("assigned_analyst_id") != user:
                raise HTTPException(403, "Only the assigned Credit Analyst can complete deviation review")
            if not appraisal or appraisal.get("status") != "SUBMITTED":
                raise HTTPException(409, "Complete CAM first")
            next_step = advance_deviation_review(connection, record, user, appraisal, "DEVIATION_REVIEW_COMPLETED",
                "Deviation review completed", require_ready=True)
        audit(user, record, "DEVIATION_REVIEW_COMPLETED", new_value={"next_step": next_step}, request=request)
        return {"status": "COMPLETED", "next_step": next_step}

    @router.post("/cases/{application_id}/recommendation")
    def submit_recommendation(application_id: int, data: RecommendationInput, request: Request,
                              user: int = Depends(actor_dependency)):
        record = case_record(application_id, user, {"CREDIT", "CREDIT_ANALYST"}, write=True)
        stage_guard(record, "Credit", "Recommendation")
        with database("los").connect() as connection:
            appraisal = latest_appraisal(connection, application_id)
            state_info = connection.execute(select(state).where(state.c.application_id == application_id)).mappings().one_or_none()
            blockers = deviation_review_blockers(connection, application_id, appraisal)
        if not appraisal or not state_info or state_info["assigned_analyst_id"] != user:
            raise HTTPException(409, "An appraisal by the allocated analyst is required")
        if blockers:
            raise HTTPException(409, "All deviations must be approved before recommendation: " + ", ".join(blockers))
        if data.decision == "REJECT":
            reason = get_reason_code(data.reason_code, "CREDIT_REJECTION", "Credit")
            if not reason:
                raise HTTPException(422, "Select an active Credit rejection reason")
        if data.decision in {"SEND_BACK", "MORE_INFORMATION"}:
            with database("los").connect() as connection:
                if stage_move.installed(connection):
                    raise HTTPException(409, "Use Stage Move to request more information.")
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
                proposed = appraisal.get("recommendation") or {}
                matrix, plan = required_approval(record, connection, proposed.get("amount", record["requested_amount"]))
                if not plan["roles"]:
                    raise HTTPException(409, "No approval levels are configured for this case")
                latest_chain_version = connection.scalar(select(func.max(approval_chain.c.chain_version)).where(
                    approval_chain.c.application_id == application_id)) or 0
                active_chain = connection.scalar(select(approval_chain.c.id).where(
                    approval_chain.c.application_id == application_id,
                    approval_chain.c.chain_version == latest_chain_version,
                    approval_chain.c.status == "PENDING").limit(1)) if latest_chain_version else None
                if not active_chain:
                    seed_approval_chain(connection, record, proposed.get("amount", record["requested_amount"]), stamp)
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
        record = case_record(application_id, user, {"CREDIT", "CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"}, write=True)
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
            if not roles.intersection(query_target_roles(query["assigned_role"]) | {"ADMIN", "SUPER_ADMIN"}):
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
            current_state = state_row(connection, application_id)
            current = lock_query_case(connection, summary, application_id)
            if any(current[key] != record[key] for key in
                   ("stage", "sub_stage", "status", "stage_entered_at", "assignee_user_id")):
                raise HTTPException(409, "Application workflow state changed; refresh and retry")
            require_no_blocking_queries(connection, table("los", "application_queries"), application_id)
            master = table("los", "workflow_master")
            workflow = connection.scalar(select(master.c.configuration).where(master.c.id == 1)) or {}
            edges = {(item.get("from"), item.get("to")) for item in
                     workflow.get("allowed_stage_transitions", []) if isinstance(item, dict)}
            if ("Pre-Sanction", "Sanction") not in edges:
                raise HTTPException(409, "Workflow transition Pre-Sanction → Sanction is not configured")
            connection.execute(conditions.update().where(conditions.c.application_id == application_id,
                conditions.c.status == "OPEN").values(status="SUPERSEDED"))
            for item in normalized:
                connection.execute(conditions.insert().values(application_id=application_id,
                    condition_type=item["condition_type"], description=item["description"],
                    owner_role=item["owner_role"], due_stage=item["due_stage"],
                    source_template_code=item["template_code"], status="OPEN", created_by=user, created_at=now()))
            step_state = dict(current_state.get("step_state") or {})
            step_state["Conditions Review"] = "Completed"
            connection.execute(state.update().where(state.c.application_id == application_id).values(
                step_state=step_state, updated_at=now()))
            entered = history_row(connection, user, record, "CONDITIONS_REVIEWED", to_stage="Sanction", to_step="Sanction Decision",
                status="Awaiting Sanction", remarks=data.remarks,
                details={"conditions": normalized})
            # A Pre-Sanction assignee is not automatically a Sanction owner.
            # Queue the existing allocation worker atomically with this transition.
            connection.execute(summary.update().where(summary.c.application_id == application_id).values(
                assignee_user_id=None))
            events = table("los", "allocation_stage_events")
            connection.execute(events.insert().values(
                event_key=f"{application_id}:Sanction:{entered.isoformat()}",
                application_id=application_id, stage_code="Sanction", source_stage="Pre-Sanction",
                created_at=entered, result="PENDING", details={"branch_id": record["branch_id"]}))
        audit(user, record, "CONDITIONS_REVIEWED", new_value={"conditions": normalized}, reason=data.remarks, request=request)
        return {"count": len(normalized), "next_step": "Sanction Decision"}

    @router.post("/cases/{application_id}/final-approval")
    def final_credit_approval(application_id: int, data: FinalApprovalInput, request: Request,
                              user: int = Depends(actor_dependency)):
        approval_roles = {"CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"}
        record = case_record(application_id, user, approval_roles | {"ADMIN", "SUPER_ADMIN"}, write=True)
        # A retried final-approval request returns the already frozen decision
        # and replays its idempotent event so a transient consumer failure can
        # finish number issuance without creating another approval or number.
        with database("los").connect() as connection:
            already_locked = connection.execute(select(state).where(
                state.c.application_id == application_id)).mappings().one_or_none()
            frozen_decision = connection.execute(select(decisions).where(
                decisions.c.application_id == application_id,
                decisions.c.decision_type == "FINAL_CREDIT_APPROVAL",
                decisions.c.decision == "APPROVE", decisions.c.status == "APPROVED"
            ).order_by(decisions.c.version.desc()).limit(1)).mappings().one_or_none()
        if already_locked and already_locked["decision_locked_at"] and frozen_decision:
            payload = dict(frozen_decision["payload"] or {})
            from app.modules.los.services.loan_number_service import get_loan_number
            if data.decision != "APPROVE":
                raise HTTPException(409, "The final Credit decision is already locked.")
            number = get_loan_number(application_id)
            if not number:
                if user != frozen_decision["checker_id"]:
                    raise HTTPException(403, "The original final approver must retry missing loan number issuance.")
                from app.modules.los.services.loan_number_service import _credit_approved
                try:
                    number = _credit_approved(CreditApprovedV1(
                        event_id=str(uuid.uuid5(uuid.NAMESPACE_URL,
                            f"credit-approved:{application_id}:{frozen_decision['version']}")),
                        application_id=application_id, application_number=record["application_number"],
                        branch_id=record["branch_id"], product_code=record["product_code"],
                        approved_amount=str(payload["approved_amount"]), tenure_months=int(payload["approved_tenure_months"]),
                        annual_rate_pct=str(payload["annual_rate_pct"]), cam_version=int(payload["cam_version"]),
                        approved_at=(frozen_decision["approved_at"] or already_locked["decision_locked_at"]).isoformat(),
                        approved_by=int(frozen_decision["checker_id"])))["loan_number"]
                except ValueError as exc:
                    raise HTTPException(409, str(exc)) from exc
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
            blockers = deviation_review_blockers(connection, application_id, latest_credit)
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
        if blockers:
            raise HTTPException(409, "Resolve all deviations before final approval: " + ", ".join(blockers))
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
        if current.get("assigned_to") not in (None, user) and not (delegation and delegation.get("approver_id") == current["assigned_to"]):
            raise HTTPException(403, "This approval is assigned to another officer.")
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
                from app.modules.los.services.loan_number_service import void_loan_number_for_application
                voided = void_loan_number_for_application(application_id, "Credit rejected: " + data.comment,
                    user, transaction=connection)
                result = {"status": "REJECTED", "stage": "Credit", "loan_number": voided["loan_number"] if voided else None}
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
                    decision_row = connection.execute(decisions.insert().values(application_id=application_id,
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
                    from app.modules.los.services.loan_number_service import allocate_for_final_approval
                    approval_event = CreditApprovedV1(
                        event_id=str(uuid.uuid5(uuid.NAMESPACE_URL,
                            f"credit-approved:{application_id}:{latest + 1}")),
                        application_id=application_id, application_number=record["application_number"],
                        branch_id=record["branch_id"], product_code=record["product_code"],
                        approved_amount=str(amount), tenure_months=tenure, annual_rate_pct=str(rate),
                        cam_version=latest_credit["version"], approved_at=stamp.isoformat(), approved_by=user)
                    try:
                        issued, created_number = allocate_for_final_approval(connection, approval_event)
                    except ValueError as exc:
                        raise HTTPException(409, str(exc)) from exc
                    if issued["status"] != "ACTIVE":
                        raise HTTPException(409, "This loan number is void. A new application is required.")
                    frozen["loan_number"] = issued["loan_number"]
                    connection.execute(decisions.update().where(
                        decisions.c.id == decision_row.inserted_primary_key[0]).values(payload=frozen))
                    result = {"status": "APPROVED", "stage": "Pre-Sanction", "next_step": "Conditions Review",
                        "decision_locked": True, "loan_number": issued["loan_number"],
                        "loan_number_message": issued["loan_number"]}
        audit(user, record, "CREDIT_APPROVAL_" + data.decision, new_value={"level": current["role_code"],
            "result": result, "conditions": data.conditions, "validity_days": data.validity_days},
            reason=data.comment, request=request)
        if result.get("status") == "APPROVED":
            from app.modules.los.services.loan_number_service import publish_generated_number
            if created_number:
                publish_generated_number(approval_event, issued)
            event_bus.publish(CREDIT_APPROVED, CREDIT_APPROVED_VERSION, approval_event)
            with database("los").connect() as connection:
                current_stage = connection.execute(select(summary.c.stage, summary.c.sub_stage).where(
                    summary.c.application_id == application_id)).mappings().one()
            # The LAN transaction queued the actual stage entry. The API
            # middleware processes the durable event, including on later
            # requests if immediate processing cannot finish.
            result["stage"] = current_stage["stage"]
            result["next_step"] = current_stage["sub_stage"]
        return result

    @router.get("/approval-inbox")
    def approval_inbox(user: int = Depends(actor_dependency)):
        roles = role_codes(user)
        if not roles.intersection({"CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER", "ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Credit Approval inbox access denied")
        with database("los").connect() as connection:
            query = credit_approval_inbox_query(approval_chain, applications, summary,
                requirements, products, state)
            rows = connection.execute(query).mappings().all()
            result = []
            for row in rows:
                if row["role_code"] in roles_for(user, row["branch_id"]) or active_delegation(connection, {"branch_id": row["branch_id"],
                    "product_code": row["product_code"]}, row["role_code"], user, now()):
                    try:
                        los_branch_access(user, row["branch_id"])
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
        los_branch_access(user, row["branch_id"])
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
                los_branch_access(user, row["branch_id"])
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
        los_branch_access(user, row["branch_id"])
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
            status = connection.scalar(select(summary.c.status).where(
                summary.c.application_id == row["application_id"]))
            if status not in {"Rejected", "Cancelled", "Declined", "Lapsed", "Expired"}:
                raise HTTPException(409, "Only a rejected, cancelled or lapsed case can be voided.")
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
