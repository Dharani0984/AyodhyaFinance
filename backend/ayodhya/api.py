import hashlib
import asyncio
import json
import logging
import secrets
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.shared.db import database, table
from app.shared.api_errors import api_error_boundary
from app.shared.security import password_hash
from ayodhya.product_field_validation import validate_product_fields
from app.modules.los.services.rule_registry import (evaluate_application_rules,
    missing_required_fields, section_validation_rule)
from app.modules.los.services.application_section_access import can_resume_application_entry
from app.modules.los.services import case_data_rework as rework
from app.modules.los.services import customer_edit_otp, stage_move
from app.modules.los.api.stage_move import create_stage_move_router
from app.modules.los.services.document_parties import validate_document_party, case_checklist_evidence, validate_master_party, borrower_requirement, append_master_party_readiness, master_party_requirements, is_case_checklist_evidence
from app.modules.los.services.application_queries import (
    count_blocking_queries, lock_query_case, query_permissions, query_target_roles,
)
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    BRANCH_CHANGED, BRANCH_CHANGED_VERSION, NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION,
    LMS_BOARDING_REQUESTED, LMS_BOARDING_REQUESTED_VERSION, LmsBoardingRequestedV1,
    ACCOUNTS_DISBURSEMENT_POSTED, ACCOUNTS_DISBURSEMENT_POSTED_VERSION, AccountsDisbursementPostedV1,
)
from app.modules.identity_org.public import (
    Actor, branch_access, los_branch_access, los_role_codes, branch_snapshot, branch_employees_by_roles, create_router as create_identity_router, current_actor as actor, identify,
    employee_brief, register_approval_handlers, require_master_role, require_super_admin, role_codes,
)
from app.shared.rule_registry import evaluate_preops_readiness, preops_step_completion_state
from app.modules.los.public import (create_application_stage_router, create_credit_workflow_router, create_allocation_router,
    create_post_sanction_router, handle_branch_changed_v1, load_document_context,
    subscribe_loan_number_consumer)
from app.modules.los.api.preops import create_preops_router
from app.modules.integration_adapter.api.router import create_router as create_integration_adapter_router
from app.modules.masters.public import create_router as create_masters_router, get_reason_code
from app.modules.documents.public import create_router as create_documents_router
from app.modules.insurance.public import create_router as create_insurance_router
from app.modules.notification.public import create_router as create_notification_router
from app.modules.notification.public import consume_notification_requested
from app.modules.audit.public import create_router as create_audit_router, subscribe_audit_consumer, make_event, publish_event
from app.modules.product_policy.public import (
    calculate_application_fees, calculate_fee_breakup, fee_breakups_match, validate_net_payout, calculate_schedule, check_eligibility, get_application_product, create_router as create_policy_engine_router,
    ProductUnavailable, reconcile_policy_snapshots, subscribe_snapshot_consumer,
)
from app.shared.maker_checker import register_approval_handler, request_change

app = FastAPI(title="Ayodhya Finance LOS")
logger = logging.getLogger("ayodhya.api")
_allocation_maintenance_task = None


async def _allocation_maintenance_loop():
    while True:
        await asyncio.sleep(60)
        try:
            from app.modules.los.services.allocation_service import reconcile_unavailable_assignments
            await asyncio.to_thread(reconcile_unavailable_assignments)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Allocation maintenance cycle failed")


@app.on_event("startup")
async def start_allocation_maintenance():
    global _allocation_maintenance_task
    try:
        result = await asyncio.to_thread(reconcile_policy_snapshots)
        logger.info("Reconciled product policy snapshots source_rows=%s inserted=%s updated=%s",
            result["source_rows"], result["inserted"], result["updated"])
    except Exception:
        # Keep the API available for non-credit work, but CAM's approved-policy
        # guard remains fail-closed until the snapshot store is repaired.
        logger.exception("Could not reconcile product policy snapshots at startup")
    try:
        from app.modules.los.services.allocation_service import reconcile_missing_credit_owners
        repaired = await asyncio.to_thread(reconcile_missing_credit_owners)
        logger.info("Reconciled missing Credit workspace owners: %s", repaired)
    except Exception:
        logger.exception("Could not reconcile missing Credit workspace owners at startup")
    if _allocation_maintenance_task is None or _allocation_maintenance_task.done():
        _allocation_maintenance_task = asyncio.create_task(_allocation_maintenance_loop())


@app.on_event("shutdown")
async def stop_allocation_maintenance():
    global _allocation_maintenance_task
    if _allocation_maintenance_task:
        _allocation_maintenance_task.cancel()
        try:
            await _allocation_maintenance_task
        except asyncio.CancelledError:
            pass
        _allocation_maintenance_task = None


@app.middleware("http")
async def log_unhandled_request_errors(request, call_next):
    async def process_events():
        from app.modules.los.services.allocation_service import process_pending_stage_events
        await asyncio.to_thread(process_pending_stage_events)

    return await api_error_boundary(request, call_next, process_events)


event_bus.subscribe(BRANCH_CHANGED, BRANCH_CHANGED_VERSION, handle_branch_changed_v1)
event_bus.subscribe(NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, consume_notification_requested)
subscribe_audit_consumer()
subscribe_snapshot_consumer()
subscribe_loan_number_consumer()
register_approval_handlers()


class CaseInput(BaseModel):
    customer_id: int | None = Field(default=None, gt=0)
    borrower_name: str | None = Field(default=None, min_length=2, max_length=200)
    borrower_mobile: str | None = Field(default=None, max_length=24)
    borrower_pan: str | None = Field(default=None, max_length=10)
    borrower_email: str | None = Field(default=None, max_length=254)
    customer_type: str = Field(default="INDIVIDUAL", pattern="^(INDIVIDUAL|BUSINESS)$")
    product_version_id: int = Field(gt=0)
    sourced_by_user_id: int | None = Field(default=None, gt=0)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    tenure_months: int = Field(gt=0)
    purpose: str | None = Field(default=None, max_length=255)
    product_fields: dict[str, object] = Field(default_factory=dict)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, decimal_places=6)


class CaseSourcingChangeInput(BaseModel):
    employee_id: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=500)


@app.get("/api/project-checklist")
def project_checklist(user: Actor):
    items = table("los", "project_checklist")
    with database("los").connect() as connection:
        rows = connection.execute(select(items).order_by(items.c.area, items.c.sort_order)).mappings().all()
    return {
        "items": [dict(row) for row in rows],
        "can_edit": any(row["code"] == "SUPER_ADMIN" for row in identify(user)),
    }


class ChecklistUpdate(BaseModel):
    status: str = Field(pattern="^(PENDING|IN_PROGRESS|COMPLETED|BLOCKED)$")
    notes: str | None = Field(default=None, max_length=2000)
    owner: str | None = Field(default=None, max_length=120)


@app.patch("/api/project-checklist/{checklist_key}")
def update_project_checklist(checklist_key: str, data: ChecklistUpdate, user: Actor):
    if not any(row["code"] == "SUPER_ADMIN" for row in identify(user)):
        raise HTTPException(403, "Super Admin access required")
    items = table("los", "project_checklist")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        result = connection.execute(items.update().where(items.c.checklist_key == checklist_key).values(
            status=data.status, notes=data.notes, owner=data.owner, updated_by=user, updated_at=now,
        ))
        if not result.rowcount:
            raise HTTPException(404, "Checklist item not found")
        row = connection.execute(select(items).where(items.c.checklist_key == checklist_key)).mappings().one()
    return dict(row)



WORKFLOW_STAGE_SUBSTAGES = {
    "Application": {"Lead Registration", "Application Entry", "Documents Upload", "PSR Upload", "Sales Submission"},
    "Pre-Ops": {"Document Scrutiny", "KYC Verification", "Screening (dedupe, bureau, CERSAI)", "Query Clearance"},
    "Credit": {"CAM (Credit Appraisal Memo)", "Deviations", "Recommendation", "Credit Approval"},
    "Pre-Sanction": {"Conditions Review"},
    "Sanction": {"Sanction Decision", "Sanction Order + KFS", "Customer Acceptance"},
    "Post-Ops": {"Agreement Generation", "Agreement Verification", "eSign", "eNACH Mandate", "Security Creation", "Pre-disbursement Clearance"},
    "QC": {"QC Checklist", "Rework", "QC Approval"},
    "Disbursal": {"Bank Verification (penny-drop)", "Disbursement Request", "Disbursement Approval", "Payout (UTR)"},
}
WORKFLOW_MENU_SCREENS = {
    "Borrower", "Guarantor", "PSR", "Bureau", "Bank summary", "Deviation", "Query",
    "Stage", "Financial", "Agreement", "Disbursal", "QC", "Rejected Docs", "TAT", "Custom",
}
WORKFLOW_MENU_CATALOG = [
    {"code": "borrower", "label": "Borrower", "screen_key": "Borrower"},
    {"code": "guarantor", "label": "Guarantor", "screen_key": "Guarantor"},
    {"code": "psr", "label": "PSR", "screen_key": "PSR", "submenus": [
        {"code": "business", "label": "Business"}, {"code": "residence", "label": "Residence"},
        {"code": "address", "label": "Address"}, {"code": "images", "label": "Images"}, {"code": "log", "label": "Log"},
    ]},
    {"code": "bureau", "label": "Bureau", "screen_key": "Bureau"},
    {"code": "bank_summary", "label": "Bank summary", "screen_key": "Bank summary"},
    {"code": "deviation", "label": "Deviation", "screen_key": "Deviation"},
    {"code": "query", "label": "Query", "screen_key": "Query"},
    {"code": "stage", "label": "Stage", "screen_key": "Stage"},
    {"code": "financial", "label": "Financial", "screen_key": "Financial"},
    {"code": "agreement", "label": "Agreement", "screen_key": "Agreement"},
    {"code": "disbursement", "label": "Disbursal", "screen_key": "Disbursal"},
    {"code": "qc", "label": "QC", "screen_key": "QC"},
    {"code": "rejected_docs", "label": "Rejected Docs", "screen_key": "Rejected Docs"},
    {"code": "tat", "label": "TAT", "screen_key": "TAT"},
]


class WorkflowMasterUpdate(BaseModel):
    configuration: dict[str, object]
    change_reason: str = Field(default="Workflow configuration update", min_length=5, max_length=500)


class WorkflowMasterDecision(BaseModel):
    remarks: str = Field(default="", max_length=500)


def validate_workflow_master(configuration):
    products = configuration.get("products", {}) if isinstance(configuration, dict) else {}
    if not isinstance(products, dict):
        raise HTTPException(422, "Workflow master products must be an object")
    for product_code, product_config in products.items():
        if not isinstance(product_config, dict):
            raise HTTPException(422, f"Workflow configuration for {product_code} must be an object")
        credit_workspace = product_config.get("credit_workspace", {})
        if not isinstance(credit_workspace, dict):
            raise HTTPException(422, f"Workflow product {product_code} credit_workspace must be an object")
        if "enabled" in credit_workspace and not isinstance(credit_workspace["enabled"], bool):
            raise HTTPException(422, f"Workflow product {product_code} credit_workspace.enabled must be true or false")
        def valid_loan_number_format(value):
            if not isinstance(value, str) or not value or len(value) > 32:
                return False
            remainder = re.sub(r"\{(?:YY|SEQ(?::0[1-9][0-9]?d)?|BRANCH|PRODUCT)\}", "", value)
            return "{" not in remainder and "}" not in remainder and bool(re.search(r"\{SEQ(?::0[1-9][0-9]?d)?\}", value))
        number_format = credit_workspace.get("loan_number_format", "AF{YY}{SEQ:05d}")
        if not valid_loan_number_format(number_format):
            raise HTTPException(422, f"Workflow product {product_code} loan number format has unsupported placeholders")
        branch_series = credit_workspace.get("loan_number_branch_series", {})
        if not isinstance(branch_series, dict) or len(branch_series) > 500:
            raise HTTPException(422, f"Workflow product {product_code} branch loan number series must be an object")
        for branch_id, series in branch_series.items():
            if not str(branch_id).isdigit() or int(branch_id) <= 0 or not isinstance(series, dict):
                raise HTTPException(422, f"Workflow product {product_code} has an invalid branch loan number series")
            if set(series) - {"format"} or ("format" in series and not valid_loan_number_format(series["format"])):
                raise HTTPException(422, f"Workflow product {product_code} branch {branch_id} has an invalid loan number format")
        effective_from = credit_workspace.get("loan_number_effective_from")
        if effective_from:
            try:
                date.fromisoformat(str(effective_from))
            except ValueError as exc:
                raise HTTPException(422, f"Workflow product {product_code} loan number effective date must be YYYY-MM-DD") from exc
        if "negative_list_enabled" in product_config and not isinstance(product_config["negative_list_enabled"], bool):
            raise HTTPException(422, f"Workflow product {product_code} negative_list_enabled must be true or false")
        provider_settings = product_config.get("kyc_providers", {})
        if not isinstance(provider_settings, dict):
            raise HTTPException(422, f"Workflow product {product_code} kyc_providers must be an object")
        allowed_checks = {"pan", "aadhaar", "address", "bank_account"}
        if set(provider_settings) - allowed_checks:
            raise HTTPException(422, f"Workflow product {product_code} has an unknown KYC provider check")
        if any(value not in {"none", "mock", "adapter"} for value in provider_settings.values()):
            raise HTTPException(422, f"Workflow product {product_code} KYC providers must be none, mock or adapter")
        verification_checks = product_config.get("verification_checks", {})
        if not isinstance(verification_checks, dict):
            raise HTTPException(422, f"Workflow product {product_code} verification_checks must be an object")
        mandatory_checks = {
            "KYC Verification": {"pan", "aadhaar", "address", "bank_account"},
            "Screening": {"dedupe", "bureau", "negative_list"},
            "Query Clearance": {"queries"},
            "Bank Verification": {"bank_account"},
        }
        for step_name, required_checks in mandatory_checks.items():
            configured_checks = verification_checks.get(step_name)
            if configured_checks is not None and (not isinstance(configured_checks, list) or any(not isinstance(item, str) for item in configured_checks) or not required_checks.issubset(set(configured_checks))):
                raise HTTPException(422, f"Workflow product {product_code} {step_name} must keep all required checks: {', '.join(sorted(required_checks))}")
    stages = configuration.get("stages") if isinstance(configuration, dict) else None
    if not isinstance(stages, list) or len(stages) != len(WORKFLOW_STAGE_SUBSTAGES):
        raise HTTPException(422, "Workflow master must include all eight supported stages")
    custom_menus = configuration.get("custom_menus", [])
    if not isinstance(custom_menus, list) or len(custom_menus) > 40:
        raise HTTPException(422, "Custom menu catalog must contain at most 40 entries")
    custom_codes = set()
    for custom in custom_menus:
        if not isinstance(custom, dict):
            raise HTTPException(422, "Each custom menu must be an object")
        code = custom.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"custom_[a-z0-9_]{1,25}", code) or code in custom_codes:
            raise HTTPException(422, "Custom menu codes must be unique custom_ identifiers")
        custom_codes.add(code)
        if not isinstance(custom.get("label"), str) or not custom["label"].strip() or len(custom["label"]) > 80:
            raise HTTPException(422, f"Custom menu {code} needs a display label up to 80 characters")
    stage_codes = set()
    for stage in stages:
        if not isinstance(stage, dict):
            raise HTTPException(422, "Each workflow stage must be an object")
        code = stage.get("code")
        label = stage.get("label")
        if not isinstance(code, str) or code not in WORKFLOW_STAGE_SUBSTAGES or code in stage_codes:
            raise HTTPException(422, "Workflow stage codes must be unique supported stage codes")
        stage_codes.add(code)
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            raise HTTPException(422, f"Stage {code} needs a display label up to 80 characters")
        if (not isinstance(stage.get("sort_order"), int) or stage["sort_order"] < 1
                or stage.get("active") is not True):
            raise HTTPException(422, f"Supported stage {code} must remain active and have a valid order")
        sub_stages = stage.get("sub_stages")
        if (not isinstance(sub_stages, list) or not 1 <= len(sub_stages) <= 30
                or any(not isinstance(item, str) or not item.strip() or len(item) > 64 for item in sub_stages)
                or len({item.strip().casefold() for item in sub_stages}) != len(sub_stages)):
            raise HTTPException(422, f"Stage {code} needs 1–30 unique sub-stage names up to 64 characters")
        entry_substage = stage.get("entry_substage")
        if not isinstance(entry_substage, str) or entry_substage not in sub_stages:
            raise HTTPException(422, f"Stage {code} entry sub-stage must be in its sub-stage list")
        expected_step_labels = WORKFLOW_STAGE_SUBSTAGES[code]
        if set(sub_stages) != expected_step_labels:
            missing = sorted(expected_step_labels - set(sub_stages))
            unexpected = sorted(set(sub_stages) - expected_step_labels)
            raise HTTPException(422, f"Stage {code} step mapping is incomplete: missing {missing}; unsupported {unexpected}")
        configured_steps = stage.get("steps")
        if not isinstance(configured_steps, list) or {item.get("label") for item in configured_steps if isinstance(item, dict)} != expected_step_labels:
            raise HTTPException(422, f"Stage {code} must map every configured step to a registered screen")
        for step in configured_steps:
            if (not isinstance(step, dict) or not isinstance(step.get("code"), str) or not step["code"].strip()
                    or not isinstance(step.get("sort_order"), int) or step["sort_order"] < 1):
                raise HTTPException(422, f"Every configured {code} step needs a code and sort order")
        outcomes = stage.get("outcome_substages", {})
        expected_outcomes = set()
        if (not isinstance(outcomes, dict) or set(outcomes) != expected_outcomes
                or any(not isinstance(value, str) or value not in sub_stages for value in outcomes.values())):
            raise HTTPException(422, f"Stage {code} needs valid configured sub-stages for its workflow outcomes")
        menus = stage.get("menus")
        if not isinstance(menus, list) or len(menus) > 30:
            raise HTTPException(422, f"Stage {code} must have a valid menu list")
        menu_codes = set()
        menu_screens = set()
        active_screens = set()
        for menu in menus:
            if not isinstance(menu, dict):
                raise HTTPException(422, f"Each menu in {code} must be an object")
            menu_code, screen = menu.get("code"), menu.get("screen_key")
            if not isinstance(menu_code, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", menu_code) or menu_code in menu_codes:
                raise HTTPException(422, f"Menu codes in {code} must be unique lowercase identifiers")
            menu_codes.add(menu_code)
            if not isinstance(screen, str) or screen not in WORKFLOW_MENU_SCREENS:
                raise HTTPException(422, f"Menu {menu_code} uses an unsupported screen")
            if screen == "Custom" and menu_code not in custom_codes:
                raise HTTPException(422, f"Custom menu {menu_code} must exist in the master catalog")
            screen_identity = menu_code if screen == "Custom" else screen
            if screen_identity in menu_screens:
                raise HTTPException(422, f"Stage {code} cannot assign the same screen more than once")
            menu_screens.add(screen_identity)
            if not isinstance(menu.get("label"), str) or not menu["label"].strip() or len(menu["label"]) > 80:
                raise HTTPException(422, f"Menu {menu_code} needs a display label up to 80 characters")
            if not isinstance(menu.get("sort_order"), int) or menu["sort_order"] < 1 or not isinstance(menu.get("active"), bool):
                raise HTTPException(422, f"Menu {menu_code} needs a valid order and active flag")
            if menu["active"]:
                active_screens.add(screen)
            submenus = menu.get("submenus", [])
            if not isinstance(submenus, list) or len(submenus) > 30:
                raise HTTPException(422, f"Menu {menu_code} must have a valid sub-menu list")
            submenu_codes = set()
            active_submenu_codes = set()
            for submenu in submenus:
                if not isinstance(submenu, dict):
                    raise HTTPException(422, f"Sub-menus in {menu_code} must be objects")
                subcode = submenu.get("code")
                if not isinstance(subcode, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", subcode) or subcode in submenu_codes:
                    raise HTTPException(422, f"Sub-menu codes in {menu_code} must be unique lowercase identifiers")
                if screen == "Custom" and not re.fullmatch(r"[a-z][a-z0-9_]{1,14}", subcode):
                    raise HTTPException(422, f"Custom sub-menu code {subcode} is too long")
                submenu_codes.add(subcode)
                if not isinstance(submenu.get("active"), bool):
                    raise HTTPException(422, f"Sub-menu {subcode} needs a valid active flag")
                if submenu["active"]: active_submenu_codes.add(subcode)
                if not isinstance(submenu.get("label"), str) or not submenu["label"].strip() or len(submenu["label"]) > 80:
                    raise HTTPException(422, f"Sub-menu {subcode} needs a display label up to 80 characters")
                if not isinstance(submenu.get("sort_order"), int) or submenu["sort_order"] < 1 or not isinstance(submenu.get("active"), bool):
                    raise HTTPException(422, f"Sub-menu {subcode} needs a valid order and active flag")
                if screen == "Custom":
                    fields = submenu.get("fields", [])
                    if not isinstance(fields, list) or len(fields) > 40:
                        raise HTTPException(422, f"Sub-menu {subcode} can define at most 40 fields")
                    field_codes = set()
                    for field in fields:
                        if not isinstance(field, dict):
                            raise HTTPException(422, f"Fields in {subcode} must be objects")
                        key = field.get("key")
                        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", key) or key in field_codes:
                            raise HTTPException(422, f"Fields in {subcode} need unique lowercase identifiers")
                        field_codes.add(key)
                        if not isinstance(field.get("label"), str) or not field["label"].strip() or len(field["label"]) > 100:
                            raise HTTPException(422, f"Field {key} needs a label up to 100 characters")
                        if field.get("type", "text") not in {"text", "number", "date", "textarea"}:
                            raise HTTPException(422, f"Field {key} has an unsupported type")
                        if not isinstance(field.get("required", False), bool):
                            raise HTTPException(422, f"Field {key} required must be true or false")
            if screen == "PSR" and not {"business", "residence", "address"}.issubset(active_submenu_codes):
                raise HTTPException(422, "PSR must keep Business, Residence and Address sections assigned")
        if "Stage" not in active_screens:
            raise HTTPException(422, f"Stage navigation must remain assigned to {code}")
    if stage_codes != set(WORKFLOW_STAGE_SUBSTAGES):
        raise HTTPException(422, "All supported workflow stages are required")


def workflow_stage_config(code):
    """Read the live stage setup so the Super Admin master controls transition labels."""
    master = table("los", "workflow_master")
    with database("los").connect() as connection:
        configuration = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none()
    if not configuration:
        raise HTTPException(503, "Workflow master has not been initialized; apply LOS database migrations")
    return next((stage for stage in configuration.get("stages", []) if stage.get("code") == code), None)


def workflow_substage(code, outcome=None):
    stage = workflow_stage_config(code)
    if stage is None:
        raise HTTPException(503, f"Workflow stage {code} is missing from the workflow master")
    return stage.get("outcome_substages", {}).get(outcome, stage["entry_substage"]) if outcome else stage["entry_substage"]


def custom_application_field(record, section_code):
    """Find an active custom menu sub-menu assigned to the application's current stage."""
    stage = workflow_stage_config(record["stage"])
    if stage is None:
        return None
    for menu in stage.get("menus", []):
        if menu.get("screen_key") != "Custom" or not menu.get("active"):
            continue
        for submenu in menu.get("submenus", []):
            expected = f"custom_{menu['code'][7:]}_{submenu['code']}"
            if expected == section_code and submenu.get("active"):
                return menu, submenu
    return None


@app.get("/api/workflow-master")
def get_workflow_master(user: Actor):
    master = table("los", "workflow_master")
    versions = table("los", "workflow_master_versions")
    roles = {item["code"] for item in identify(user)}
    with database("los").connect() as connection:
        row = connection.execute(select(master).where(master.c.id == 1)).mappings().one_or_none()
        pending = connection.execute(select(versions).where(versions.c.status == "PENDING_APPROVAL")
            .order_by(versions.c.revision.desc())).mappings().all()
    if row is None:
        raise HTTPException(503, "Workflow master has not been initialized; apply LOS database migrations")
    custom_catalog = [{"code": item["code"], "label": item["label"], "screen_key": "Custom", "custom": True}
                      for item in (row["configuration"].get("custom_menus", []) or [])]
    return {"configuration": row["configuration"], "menu_catalog": WORKFLOW_MENU_CATALOG + custom_catalog,
            "revision": row["revision"], "can_edit": "SUPER_ADMIN" in roles,
            "can_approve": "SUPER_ADMIN" in roles, "pending_versions": [dict(item) for item in pending]}


@app.put("/api/workflow-master")
def save_workflow_master(data: WorkflowMasterUpdate, user: Actor):
    require_super_admin(user)
    validate_workflow_master(data.configuration)
    master, versions = table("los", "workflow_master"), table("los", "workflow_master_versions")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        row = connection.execute(select(master).where(master.c.id == 1)).mappings().one_or_none()
        if row is None:
            raise HTTPException(503, "Workflow master has not been initialized; apply LOS database migrations")
        summary = table("los", "los_summary")
        live_cases = connection.execute(select(summary.c.stage, summary.c.sub_stage).distinct()).all()
        requested = {stage["code"]: stage for stage in data.configuration["stages"]}
        stranded = sorted(f"{stage}: {substage}" for stage, substage in live_cases
            if stage in requested and substage not in requested[stage]["sub_stages"])
        if stranded:
            raise HTTPException(409, "Keep sub-stages currently used by applications, or move those applications first: "
                                + ", ".join(stranded[:8]))
        revision = (connection.scalar(select(func.max(versions.c.revision))) or row["revision"]) + 1
        result = connection.execute(versions.insert().values(
            revision=revision, configuration=data.configuration, status="PENDING_APPROVAL",
            maker_id=user, checker_id=None, change_reason=data.change_reason,
            created_at=now, approved_at=None,
        ))
        pending_id = result.inserted_primary_key[0]
    return {"configuration": row["configuration"], "menu_catalog": WORKFLOW_MENU_CATALOG,
            "revision": row["revision"], "pending": {"id": pending_id, "revision": revision,
            "status": "PENDING_APPROVAL"}}


@app.post("/api/workflow-master/versions/{version_id}/approve")
def approve_workflow_master(version_id: int, data: WorkflowMasterDecision, user: Actor):
    require_super_admin(user)
    master, versions = table("los", "workflow_master"), table("los", "workflow_master_versions")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        pending = connection.execute(select(versions).where(versions.c.id == version_id)).mappings().one_or_none()
        if pending is None or pending["status"] != "PENDING_APPROVAL":
            raise HTTPException(404, "Pending workflow version not found")
        if pending["maker_id"] == user:
            raise HTTPException(409, "Workflow maker and checker must be different employees")
        validate_workflow_master(pending["configuration"])
        connection.execute(master.update().where(master.c.id == 1).values(
            configuration=pending["configuration"], revision=pending["revision"],
            updated_by=user, updated_at=now,
        ))
        connection.execute(versions.update().where(versions.c.id == version_id).values(
            status="APPROVED", checker_id=user, approved_at=now,
            change_reason=data.remarks or pending["change_reason"],
        ))
    return {"id": version_id, "revision": pending["revision"], "status": "APPROVED"}


@app.post("/api/workflow-master/versions/{version_id}/reject")
def reject_workflow_master(version_id: int, data: WorkflowMasterDecision, user: Actor):
    require_super_admin(user)
    versions = table("los", "workflow_master_versions")
    with database("los").begin() as connection:
        pending = connection.execute(select(versions).where(versions.c.id == version_id)).mappings().one_or_none()
        if pending is None or pending["status"] != "PENDING_APPROVAL":
            raise HTTPException(404, "Pending workflow version not found")
        if pending["maker_id"] == user:
            raise HTTPException(409, "Workflow maker and checker must be different employees")
        connection.execute(versions.update().where(versions.c.id == version_id).values(
            status="REJECTED", checker_id=user, change_reason=data.remarks,
        ))
    return {"id": version_id, "revision": pending["revision"], "status": "REJECTED"}


class ProductVersionInput(BaseModel):
    product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
    sub_product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
    configuration: dict[str, object]


class ProductConfigurationUpdate(BaseModel):
    configuration: dict[str, object]


def validate_product_configuration(configuration, publish=False):
    fields = configuration.get("fields", [])
    if not isinstance(fields, list):
        raise HTTPException(422, "Product fields must be a list")
    allowed_types = {"text", "textarea", "number", "select", "date", "tel", "email"}
    seen = set()
    for item in fields:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", item["key"]):
            raise HTTPException(422, "Each product field needs a valid unique key")
        field_type = item.get("type", "text")
        if item["key"] in seen or not str(item.get("label", "")).strip() or not isinstance(field_type, str) or field_type not in allowed_types:
            raise HTTPException(422, "Product fields need unique keys, labels and supported types")
        seen.add(item["key"])
        if item.get("type") == "select" and (not isinstance(item.get("options"), list) or not item["options"]):
            raise HTTPException(422, f"Select field {item['key']} needs at least one option")
    documents = configuration.get("required_documents", [])
    sections = configuration.get("required_sections", [])
    if not isinstance(documents, list) or any(not re.fullmatch(r"[a-z0-9_-]{2,64}", str(x)) for x in documents):
        raise HTTPException(422, "Required document categories are invalid")
    valid_sections = set(SECTION_ROLES)
    if not isinstance(sections, list) or any(not isinstance(x, str) or x not in valid_sections for x in sections):
        raise HTTPException(422, "Required application sections are invalid")
    if publish:
        try:
            minimum = Decimal(str(configuration["min_amount"]))
            maximum = Decimal(str(configuration["max_amount"]))
            maximum_tenure = int(configuration["max_tenure_months"])
        except (KeyError, InvalidOperation, TypeError, ValueError):
            raise HTTPException(422, "Set minimum amount, maximum amount and maximum tenure before publishing")
        if not minimum.is_finite() or not maximum.is_finite() or minimum <= 0 or maximum < minimum or maximum_tenure < 1:
            raise HTTPException(422, "Published policy limits must be valid and internally consistent")
        if configuration.get("policy_limits_pending") is not False:
            raise HTTPException(422, "Confirm that the product policy limits are business-approved")
        if configuration.get("workflow_requirements_pending_business_approval") is not False:
            raise HTTPException(422, "Confirm that required sections and document rules are business-approved")


@app.get("/api/product-versions")
def list_product_versions(user: Actor):
    products = table("los", "product_versions")
    is_admin = any(row["code"] == "SUPER_ADMIN" for row in identify(user))
    query = select(products).order_by(products.c.product_code, products.c.sub_product_code, products.c.version.desc())
    if not is_admin:
        query = query.where(products.c.published_at.is_not(None), products.c.is_active.is_(True),
                            products.c.approval_status == "APPROVED")
    with database("los").connect() as connection:
        return {"items": [dict(row) for row in connection.execute(query).mappings().all()], "can_edit": is_admin}


@app.post("/api/product-versions", status_code=201)
def create_product_version(data: ProductVersionInput, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_MAKER"})
    validate_product_configuration(data.configuration)
    products = table("los", "product_versions")
    with database("los").begin() as connection:
        latest = connection.scalar(select(func.max(products.c.version)).where(
            products.c.product_code == data.product_code,
            products.c.sub_product_code == data.sub_product_code,
        )) or 0
        result = connection.execute(products.insert().values(
            product_code=data.product_code, sub_product_code=data.sub_product_code,
            version=latest + 1, configuration=data.configuration, published_at=None,
            approval_status="DRAFT_PENDING_APPROVAL", created_by=user,
        ))
        return dict(connection.execute(select(products).where(products.c.id == result.inserted_primary_key[0])).mappings().one())


@app.post("/api/product-versions/{version_id}/draft", status_code=201)
def clone_product_version(version_id: int, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_MAKER"})
    products = table("los", "product_versions")
    with database("los").begin() as connection:
        source = connection.execute(select(products).where(products.c.id == version_id)).mappings().one_or_none()
        if source is None:
            raise HTTPException(404, "Product version not found")
        latest = connection.scalar(select(func.max(products.c.version)).where(
            products.c.product_code == source["product_code"],
            products.c.sub_product_code == source["sub_product_code"],
        )) or source["version"]
        result = connection.execute(products.insert().values(
            product_code=source["product_code"], sub_product_code=source["sub_product_code"],
            version=latest + 1, configuration=dict(source["configuration"]), published_at=None,
            product_name=source["product_name"], category=source["category"], rate_min_pa=source["rate_min_pa"],
            rate_max_pa=source["rate_max_pa"], interest_min_per_100_month=source["interest_min_per_100_month"],
            interest_max_per_100_month=source["interest_max_per_100_month"], amount_min=source["amount_min"],
            amount_max=source["amount_max"], tenure_min=source["tenure_min"], tenure_max=source["tenure_max"],
            tenure_unit=source["tenure_unit"], tenure_min_unit=source["tenure_min_unit"],
            tenure_max_unit=source["tenure_max_unit"], tenure_type=source["tenure_type"],
            repayment_type=source["repayment_type"], approval_status="DRAFT_PENDING_APPROVAL",
            effective_from=source["effective_from"], effective_to=source["effective_to"],
            created_by=user, is_active=True,
        ))
        return dict(connection.execute(select(products).where(products.c.id == result.inserted_primary_key[0])).mappings().one())


@app.put("/api/product-versions/{version_id}")
def update_product_version(version_id: int, data: ProductConfigurationUpdate, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_MAKER"})
    validate_product_configuration(data.configuration)
    products = table("los", "product_versions")
    with database("los").begin() as connection:
        source = connection.execute(select(products).where(
            products.c.id == version_id, products.c.published_at.is_(None)
        )).mappings().one_or_none()
        if source is None:
            raise HTTPException(409, "Only an unpublished product draft can be edited")
        version = connection.scalar(select(func.max(products.c.version)).where(
            products.c.product_code == source["product_code"],
            products.c.sub_product_code == source["sub_product_code"],
        )) or source["version"]
        values = {key: source[key] for key in (
            "product_code", "sub_product_code", "product_name", "category", "rate_min_pa", "rate_max_pa",
            "interest_min_per_100_month", "interest_max_per_100_month", "amount_min", "amount_max",
            "tenure_min", "tenure_max", "tenure_unit", "tenure_min_unit", "tenure_max_unit",
            "tenure_type", "repayment_type", "effective_from", "effective_to", "is_active",
        )}
        values.update(version=version + 1, configuration=data.configuration, published_at=None,
            approval_status="DRAFT_PENDING_APPROVAL", created_by=user, approved_by=None, approved_at=None,
            decision_reason="Legacy product form edit",)
        result = connection.execute(products.insert().values(**values))
        connection.execute(products.update().where(products.c.id == version_id,
            products.c.approval_status == "DRAFT_PENDING_APPROVAL").values(approval_status="SUPERSEDED"))
        return dict(connection.execute(select(products).where(products.c.id == result.inserted_primary_key[0])).mappings().one())


@app.post("/api/product-versions/{version_id}/publish")
def publish_product_version(version_id: int, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_APPROVER"})
    products = table("los", "product_versions")
    with database("los").connect() as connection:
        source = connection.execute(select(products.c.product_code, products.c.sub_product_code).where(products.c.id == version_id)).first()
    if source is None:
        raise HTTPException(404, "Unpublished product draft not found")
    with database("los").begin() as connection:
        connection.execute(select(products.c.id).where(products.c.product_code == source[0],
            products.c.sub_product_code == source[1]).order_by(products.c.version).limit(1).with_for_update()).first()
        product = connection.execute(select(products).where(
            products.c.id == version_id, products.c.published_at.is_(None),
            products.c.approval_status == "DRAFT_PENDING_APPROVAL", products.c.is_active.is_(True)
        ).with_for_update()).mappings().one_or_none()
        if product is None:
            raise HTTPException(404, "Unpublished product draft not found")
        if product["created_by"] is not None and product["created_by"] == user:
            raise HTTPException(409, "Maker and checker must be different employees")
        validate_product_configuration(product["configuration"], publish=True)
        if any(product[key] is None for key in ("category", "rate_min_pa", "rate_max_pa", "amount_min", "amount_max", "repayment_type")):
            raise HTTPException(422, "Complete the product master before approval")
        charge_map, charges = table("los", "product_charge_mappings"), table("los", "charge_versions")
        from app.shared.product_document_mapping import mapped_document_rows
        mapped_charges = connection.execute(select(charges.c.name, charges.c.status).select_from(
            charge_map.join(charges, charges.c.id == charge_map.c.charge_version_id)
        ).where(charge_map.c.product_version_id == version_id, charge_map.c.is_applicable.is_(True))).mappings().all()
        mapped_documents = mapped_document_rows(connection, lambda name: table("los", name), product,
            max(date.today(), product["effective_from"]))
        if not mapped_charges:
            raise HTTPException(409, "Select at least one applicable charge for this product")
        pending_charges = [item["name"] for item in mapped_charges if item["status"] != "APPROVED"]
        if pending_charges:
            raise HTTPException(409, "Approve these selected charges first: " + ", ".join(pending_charges))
        if not mapped_documents:
            raise HTTPException(409, "Select the required approved document checklist for this product")
        pending_documents = [item["name"] for item in mapped_documents if item["status"] != "APPROVED"]
        if pending_documents:
            raise HTTPException(409, "Approve these selected document checklist items first: " + ", ".join(pending_documents))
        from app.shared.rule_registry import normalize_document_code
        day = max(date.today(), product["effective_from"])
        if any(item["effective_from"] > day or (item["effective_to"] and item["effective_to"] < day)
               or not item["allowed_formats"] or not item["max_size_mb"] or item["max_size_mb"] <= 0 for item in mapped_documents):
            raise HTTPException(409, "Correct document effective dates or upload limits before publishing")
        required = {normalize_document_code(code) for code in (product["configuration"] or {}).get("required_documents") or []}
        mapped = {normalize_document_code(item["document_type"]) for item in mapped_documents
                  if item["mandatory"] or not item.get("mapping_revision")}
        if required - mapped or len({normalize_document_code(item["document_type"]) for item in mapped_documents}) != len(mapped_documents):
            raise HTTPException(409, "Map every mandatory document and only one version per category before publishing")
        stamp = datetime.now(timezone.utc).replace(tzinfo=None)
        configuration = dict(product["configuration"] or {})
        configuration["policy_limits_pending"] = False
        configuration["workflow_requirements_pending_business_approval"] = False
        connection.execute(products.update().where(products.c.id == version_id).values(
            published_at=stamp, approval_status="APPROVED", approved_by=user, approved_at=stamp,
            configuration=configuration
        ))
        return dict(connection.execute(select(products).where(products.c.id == version_id)).mappings().one())


def case_query():
    cases, requirements, summary = (table("los", name) for name in (
        "application_details", "loan_requirement", "los_summary"
    ))
    products = table("los", "product_versions")
    source = cases.join(requirements, cases.c.id == requirements.c.application_id).join(
        summary, cases.c.id == summary.c.application_id
    ).join(products, requirements.c.product_version_id == products.c.id)
    return select(cases, requirements.c.requested_amount, requirements.c.tenure_months,
                  requirements.c.purpose, requirements.c.product_fields,
                  products.c.product_code, products.c.sub_product_code, products.c.configuration,
                  summary.c.stage,
                  summary.c.status, summary.c.sub_stage, summary.c.stage_entered_at,
                  summary.c.assignee_user_id.label("assignee_user_id")).select_from(source), cases


def require_no_open_queries(application_id, stage_name):
    queries = table("los", "application_queries")
    with database("los").connect() as connection:
        count = connection.scalar(select(func.count()).select_from(queries).where(
            queries.c.application_id == application_id, queries.c.status.in_(["OPEN", "RESPONDED", "REOPENED"])
        ))
    if count:
        raise HTTPException(409, f"Application · Query tab · Resolve {count} open application quer{'y' if count == 1 else 'ies'} before {stage_name}")


def audit_case_action(user, record, action, *, old_value=None, new_value=None, reason=None):
    now = datetime.now(timezone.utc).isoformat()
    roles = ",".join(sorted(item["code"] for item in identify(user, record["branch_id"]))) or "UNKNOWN"
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user, actor_name=f"Employee {user}",
        actor_role=roles, occurred_at=now, module="los", entity="application", entity_id=str(record["id"]),
        action=action, branch_id=record["branch_id"], old_value=old_value or {}, new_value=new_value or {}, reason=reason))


def require_verified_documents(application_id, required_categories, message):
    if not required_categories:
        return
    documents = table("los", "application_documents")
    with database("los").connect() as connection:
        verified = set(connection.execute(select(documents.c.category).where(
            documents.c.application_id == application_id, documents.c.review_status == "VERIFIED", case_checklist_evidence(documents)
        )).scalars().all())
    missing = sorted(set(required_categories) - verified)
    if missing:
        raise HTTPException(409, f"{message}: {', '.join(missing)}")


def require_complete_sections(application_id, required_codes):
    if not required_codes:
        return
    sections = table("los", "application_sections")
    with database("los").connect() as connection:
        saved = {row["section_code"] for row in connection.execute(select(
            sections.c.section_code
        ).where(sections.c.application_id == application_id,
                sections.c.section_code.in_(required_codes),
                sections.c.completion_status == "COMPLETE")).mappings().all()}
    missing = [code for code in required_codes if code not in saved]
    if missing:
        labels = {"borrower": "Borrower tab", "loan_details": "Financial tab",
                  "employment_income": "Financial tab", "references": "References tab",
                  "communication": "Communication tab"}
        readable = [f"{labels.get(code, code.replace('_', ' ').title() + ' tab')} · section" for code in missing]
        raise HTTPException(409, "Complete required application sections: " + ", ".join(readable))


def require_application_documents(application_id, required_codes):
    if not required_codes:
        return
    documents = table("los", "application_documents")
    with database("los").connect() as connection:
        uploaded = set(connection.execute(select(documents.c.category).where(
            documents.c.application_id == application_id,
            documents.c.review_status != "REJECTED", case_checklist_evidence(documents))).scalars().all())
    missing = [code for code in required_codes if code not in uploaded]
    if missing:
        raise HTTPException(409, {"message": "Documents tab is incomplete",
            "missing_fields": [f"Documents · {code.replace('_', ' ').title()}" for code in missing]})


def require_approved_product_policy(record):
    configuration = record.get("configuration") or {}
    if configuration.get("policy_limits_pending") is not False:
        raise HTTPException(409, "Super Admin must publish business-approved product limits before workflow progression")
    if configuration.get("workflow_requirements_pending_business_approval") is not False:
        raise HTTPException(409, "Super Admin must publish business-approved document and section rules before workflow progression")


def _require_legacy_post_sanction(record):
    """Keep old one-shot controls from bypassing configured post-sanction steps."""
    workflow_master = table("los", "workflow_master")
    with database("los").connect() as connection:
        configuration = connection.execute(select(workflow_master.c.configuration).where(
            workflow_master.c.id == 1)).scalar_one_or_none() or {}
    flow = (configuration.get("products") or {}).get(record.get("product_code"), {})
    if (flow.get("post_sanction_workflow") or {}).get("enabled") is True:
        raise HTTPException(409, "Use the configured Sanction, Post-Ops, QC and Disbursal steps for this product")


def evaluate_case_policy(record, user):
    """Run shared policy rules against the LOS snapshot; rule inputs come from saved fields."""
    product_fields = record.get("product_fields") or {}
    snapshot = {
        "application_id": record["id"], "product_code": record["product_code"],
        "sub_product_code": record.get("sub_product_code") or "STANDARD",
        "requested_amount": str(record["requested_amount"]), "tenure_months": record.get("tenure_months"),
        "date_of_birth": product_fields.get("date_of_birth") or record.get("date_of_birth"),
        "maturity_date": product_fields.get("maturity_date"), "foir_pct": product_fields.get("foir_pct"),
        "bureau_score": product_fields.get("bureau_score"), "employment_type": product_fields.get("employment_type"),
        "months_with_current_employer": product_fields.get("months_with_current_employer"),
        "ltv_pct": product_fields.get("ltv_pct"), "as_of_date": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
    }
    try:
        result = check_eligibility(snapshot, actor_id=user)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    return snapshot, result


def include_customer_names(rows):
    if not rows:
        return rows
    customers = table("customer", "customers")
    customer_ids = {row["customer_id"] for row in rows}
    with database("customer").connect() as connection:
        customer_rows = connection.execute(select(
            customers.c.id, customers.c.full_name, customers.c.mobile, customers.c.email, customers.c.customer_type, customers.c.customer_code
        ).where(customers.c.id.in_(customer_ids))).mappings().all()
    profiles = {row["id"]: row for row in customer_rows}
    return [dict(row) | {
        "customer_name": profiles.get(row["customer_id"], {}).get("full_name", "—"),
        "customer_code": profiles.get(row["customer_id"], {}).get("customer_code"),
        "customer_mobile": profiles.get(row["customer_id"], {}).get("mobile"),
        "customer_email": profiles.get(row["customer_id"], {}).get("email"),
        "customer_type": profiles.get(row["customer_id"], {}).get("customer_type", "INDIVIDUAL"),
    } for row in rows]


@app.get("/api/branches/{branch}/cases")
def list_cases(branch: int, user: Actor):
    los_branch_access(user, branch)
    query, cases = case_query()
    loan_numbers = table("los", "loan_numbers")
    with database("los").connect() as connection:
        rows = connection.execute(query.where(cases.c.branch_id == branch).order_by(cases.c.id.desc())).mappings().all()
        numbers = connection.execute(select(loan_numbers.c.application_id, loan_numbers.c.loan_number,
            loan_numbers.c.status).where(loan_numbers.c.branch_id == branch)).mappings().all()
    with database("los").connect() as connection:
        rows = [row for row in rows if stage_move.case_visible(user, row, connection)]
    by_application = {row["application_id"]: row for row in numbers}
    return [dict(row) | {"loan_number": by_application.get(row["id"], {}).get("loan_number"),
        "loan_number_status": by_application.get(row["id"], {}).get("status")}
        for row in include_customer_names(rows)]


@app.get("/api/branches/{branch}/cases/{number}/eligibility")
def case_eligibility(branch: int, number: str, user: Actor):
    los_branch_access(user, branch)
    query, cases = case_query()
    with database("los").connect() as connection:
        row = connection.execute(query.where(
            cases.c.branch_id == branch, cases.c.application_number == number
        )).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Application not found")
    record = include_customer_names([row])[0]
    stage_move.require_case_visibility(user, record)
    branch_record = branch_snapshot(user, branch)
    try:
        product_record = get_application_product(record["product_code"], record["sub_product_code"])
    except ProductUnavailable as exc:
        raise HTTPException(409, product_configuration_message(record)) from exc
    except (HTTPException, KeyError, ValueError):
        product_record = {}
    product_fields = record.get("product_fields") or {}
    snapshot = {
        "application_id": record["id"], "product_code": record["product_code"],
        "sub_product_code": record.get("sub_product_code") or "STANDARD",
        "requested_amount": str(record["requested_amount"]), "tenure_months": record.get("tenure_months"),
        "date_of_birth": product_fields.get("date_of_birth") or record.get("date_of_birth"),
        "maturity_date": product_fields.get("maturity_date"), "foir_pct": product_fields.get("foir_pct"),
        "bureau_score": product_fields.get("bureau_score"), "employment_type": product_fields.get("employment_type"),
        "months_with_current_employer": product_fields.get("months_with_current_employer"),
        "ltv_pct": product_fields.get("ltv_pct"), "as_of_date": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
    }
    try:
        result = check_eligibility(snapshot, actor_id=user)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    return snapshot, result


def product_configuration_message(record):
    return (f"Product {record['product_code']}/{record.get('sub_product_code') or 'STANDARD'} "
            "has no active, effective, approved configuration. Ask the product administrator "
            "to review Masters > Products and obtain maker-checker approval. Workflow actions are blocked.")


@app.get("/api/branches/{branch}/cases/{number}")
def read_case_detail(branch: int, number: str, user: Actor):
    return case_detail(branch, number, user, allow_unavailable=True)


def case_detail(branch: int, number: str, user: Actor, *, allow_unavailable=False):
    los_branch_access(user, branch)
    query, cases = case_query()
    credit_state = table("los", "credit_workflow_state")
    loan_numbers = table("los", "loan_numbers")
    preops_state_table = table("los", "preops_case_state")
    application_sections = table("los", "application_sections")
    history = table("los", "stage_history")
    preops_documents = table("los", "application_documents")
    preops_queries = table("los", "application_queries")
    with database("los").connect() as connection:
        row = connection.execute(query.where(
            cases.c.branch_id == branch, cases.c.application_number == number
        )).mappings().one_or_none()
        state_row = connection.execute(select(credit_state.c.step_state).where(
            credit_state.c.application_id == row["id"])).scalar_one_or_none() if row else None
        post_sanction_steps = None
        if row and row.get("stage") in {"Sanction", "Post-Ops", "QC", "Disbursal"}:
            post_sanction_state = table("los", "post_sanction_workflow_state")
            post_sanction_steps = connection.execute(select(post_sanction_state).where(
                post_sanction_state.c.application_id == row["id"])).mappings().one_or_none()
        loan_number_row = connection.execute(select(loan_numbers.c.loan_number, loan_numbers.c.status).where(
            loan_numbers.c.application_id == row["id"])).mappings().one_or_none() if row else None
        preops_state_row = connection.execute(select(preops_state_table).where(
            preops_state_table.c.application_id == row["id"])).mappings().one_or_none() if row else None
        section_rows = connection.execute(select(application_sections.c.section_code,
            application_sections.c.payload).where(application_sections.c.application_id == row["id"])
            .order_by(application_sections.c.id)).mappings().all() if row else []
        latest_return = connection.execute(select(history.c.from_stage, history.c.from_sub_stage,
            history.c.to_stage, history.c.to_sub_stage, history.c.remarks, history.c.created_at).where(
                history.c.application_id == row["id"], history.c.remarks.like("[RETURN_TO_STEP] %")
            ).order_by(history.c.id.desc()).limit(1)).mappings().one_or_none() if row else None
        accepted_documents = connection.execute(select(preops_documents.c.category).where(
            preops_documents.c.application_id == row["id"], preops_documents.c.review_status == "VERIFIED", case_checklist_evidence(preops_documents)
        )).scalars().all() if row else []
        all_case_documents = connection.execute(select(preops_documents).where(
            preops_documents.c.application_id == row["id"])).mappings().all() if row else []
        open_queries = count_blocking_queries(connection, preops_queries, row["id"]) if row else 0
    if row is None:
        raise HTTPException(404, "Application not found")
    if row.get("status") in {"Rejected", "Cancelled", "Declined", "Lapsed", "Expired"}:
        from app.modules.los.services.loan_number_service import void_loan_number_for_application
        void_loan_number_for_application(row["id"], f"Case {row['status'].lower()} before disbursal")
        with database("los").connect() as connection:
            loan_number_row = connection.execute(select(loan_numbers.c.loan_number, loan_numbers.c.status).where(
                loan_numbers.c.application_id == row["id"])).mappings().one_or_none()
    record = include_customer_names([row])[0]
    with database("los").connect() as connection:
        stage_move.require_case_visibility(user, record, connection)
        active_stage_move = stage_move.active_move(connection, record["id"])
    record["stage_move_open"] = bool(active_stage_move and active_stage_move["status"] == "OPEN")
    record["sections"] = {item["section_code"]: dict(item["payload"] or {}) for item in section_rows}
    borrower = record["sections"].get("borrower", {})
    for source, destination in (("full_name", "customer_name"), ("mobile", "customer_mobile"), ("email", "customer_email")):
        if source in borrower:
            record[destination] = borrower[source]
    record["credit_terms_locked"] = bool(loan_number_row)
    record["customer_edit_otp_mode"] = customer_edit_otp.mode()
    record["can_request_data_change"] = bool(record.get("assignee_user_id") == user and record["status"] not in rework.CLOSED)

    try:
        record["assignee_name"] = (employee_brief(user, branch, int(record["assignee_user_id"])) or {}).get("full_name") if record.get("assignee_user_id") else None
    except (TypeError, ValueError, LookupError):
        record["assignee_name"] = None
    preops_state = dict(preops_state_row) if preops_state_row else {}
    preops_results = preops_state.get("kyc_results") or {}
    screening = preops_state.get("screening") or {}
    branch_record = branch_snapshot(user, branch)
    try:
        product_record = get_application_product(record["product_code"], record["sub_product_code"])
    except ProductUnavailable as exc:
        message = product_configuration_message(record)
        if not allow_unavailable:
            raise HTTPException(409, message) from exc
        # Only the dedicated GET route can view an unconfigured case.
        # Do not expose stale product rules as an effective configuration.
        return record | {
            "branch_name": branch_record.get("name") if branch_record else None,
            "product_name": record.get("product_code"),
            "configuration": {}, "product_configuration": {}, "document_checklist": [],
            "product_configuration_unavailable": True, "product_configuration_message": message,
            "loan_number": loan_number_row["loan_number"] if loan_number_row else None,
            "loan_number_status": loan_number_row["status"] if loan_number_row else None,
        }
    except (HTTPException, KeyError, ValueError):
        product_record = {}
    record["data_rework"] = rework.rework_summary(record["id"], database("los"))
    record["customer_edit_otp_required"] = bool(record["credit_terms_locked"] or record["data_rework"]["correction_requested"])
    record["document_correction_otp_required"] = record["data_rework"]["document_correction_requested"]
    from app.modules.los.services.post_sanction_rules import sanction_documents_reviewed
    post_state = dict(post_sanction_steps or {})
    post_sanction_steps = dict(post_state.get("step_state") or {})
    if record.get("stage") == "Sanction" and record.get("sub_stage") == "Customer Acceptance" and not sanction_documents_reviewed(post_state):
        post_sanction_steps["Sanction Order + KFS"] = "Pending Review"
    # Only downstream statuses belong to the post-sanction snapshot.
    post_sanction_steps = {key: value for key, value in post_sanction_steps.items() if key in {
        "Sanction Decision", "Sanction Order + KFS", "Customer Acceptance", "Agreement Generation",
        "Agreement Verification", "eSign", "eNACH Mandate", "Pre-disbursement Clearance",
        "QC Checklist", "Rework", "QC Approval", "Bank Verification", "Disbursement Request",
        "Disbursement Approval", "Payout (UTR)"}}
    checklist = product_record.get("document_checklist") or []
    required_documents = {item.get("document_code") or item.get("code") for item in checklist if borrower_requirement(item)}
    required_documents.update((product_record.get("configuration") or {}).get("required_documents") or [])
    preops_context = {"required_documents": sorted(required_documents - {None}),
        "accepted_documents": accepted_documents, "party_requirements": master_party_requirements(checklist, record["sections"].get("co_applicants_guarantors"), all_case_documents, verified=True), "consent_recorded": bool((preops_state.get("kyc_consent") or {}).get("consented_at")),
        "kyc_results": preops_results, "screening": screening, "open_query_count": open_queries or 0}
    preops_completed = preops_state.get("completed_steps") or []
    preops_step_state = {}
    for preops_step in ("Document Scrutiny", "KYC Verification", "Screening (dedupe, bureau, CERSAI)", "Query Clearance"):
        result = evaluate_preops_readiness(preops_step, preops_context)
        preops_step_state[preops_step] = preops_step_completion_state(preops_step, preops_completed, result,
            preops_state.get("step_state") or {})
    product_fields = record.get("product_fields") or {}
    locked_breakup = product_fields.get("sanction_fee_breakup")
    fee_breakup = locked_breakup
    if not fee_breakup and record.get("product_code"):
        quote_input = {"application_id": record["id"], "product_code": record["product_code"],
            "sub_product_code": record.get("sub_product_code") or "STANDARD",
            "requested_amount": str(record["requested_amount"]),
            "selected_options": product_fields.get("selected_fee_options", []),
            "actuals": product_fields.get("fee_actuals", {})}
        try:
            fee_breakup = calculate_fee_breakup(quote_input)
        except (LookupError, ValueError):
            fee_breakup = None
    return record | {
        "branch_name": branch_record.get("name") if branch_record else None,
        "product_name": product_record.get("product_name") or record.get("product_name") or record.get("product_code"),
        "requested_amount": record.get("requested_amount") if record.get("requested_amount") is not None else product_fields.get("requested_amount"),
        "tenure_months": record.get("tenure_months") if record.get("tenure_months") is not None else product_fields.get("tenure_months"),
        "product_configuration": product_record.get("configuration") or {},
        "configuration": product_record.get("configuration") or {},
        "document_checklist": product_record.get("document_checklist") or [],
        "post_sanction_documents": product_record.get("post_sanction_documents") or [],
        "fee_breakup": fee_breakup,
        "fee_breakup_locked": bool(locked_breakup),
        "step_state": {**(state_row or {}), **{key: value for key, value in (post_sanction_steps or {}).items()
            if key not in (state_row or {}) or value != "Pending"}},
        "preops_step_state": preops_step_state,
        "return_to_step": ({"from_stage": latest_return["from_stage"], "from_step": latest_return["from_sub_stage"],
            "returned_from_stage": latest_return["to_stage"], "returned_from_step": latest_return["to_sub_stage"],
            "reason": str(latest_return["remarks"])[len("[RETURN_TO_STEP] "):],
            "returned_at": latest_return["created_at"].isoformat() if latest_return["created_at"] else None}
            if latest_return else None),
        "loan_number": loan_number_row["loan_number"] if loan_number_row else None,
        "loan_number_status": loan_number_row["status"] if loan_number_row else None,
    }


def evaluate_case_readiness(record):
    """Use the canonical registry for both the panel and Sales Submission."""
    sections_table = table("los", "application_sections")
    documents_table = table("los", "application_documents")
    queries_table = table("los", "application_queries")
    with database("los").connect() as connection:
        saved_sections = connection.execute(select(sections_table).where(
            sections_table.c.application_id == record["id"]
        )).mappings().all()
        saved_documents = connection.execute(select(documents_table).where(
            documents_table.c.application_id == record["id"]
        )).mappings().all()
        open_queries = connection.execute(select(queries_table.c.status).where(
            queries_table.c.application_id == record["id"], queries_table.c.status.in_(("OPEN", "RESPONDED", "REOPENED"))
        )).mappings().all()
        intake = table("los", "application_stage_cases")
        photos = table("los", "application_stage_psr_photos")
        saved_photos = connection.execute(select(photos).join(
            intake, photos.c.case_id == intake.c.id).where(
            intake.c.legacy_application_id == record["id"])).mappings().all()
    section_map = {item["section_code"]: dict(item) for item in saved_sections}
    configuration = record.get("product_configuration") or record.get("configuration") or {}
    readiness = evaluate_application_rules(configuration, record.get("product_fields") or {},
        section_map, [dict(item) for item in saved_documents if is_case_checklist_evidence(item)], [dict(item) for item in open_queries],
        [dict(item) for item in saved_photos])
    append_master_party_readiness(readiness, record.get("document_checklist"), section_map, saved_documents)
    return readiness


@app.get("/api/branches/{branch}/cases/{number}/readiness")
def case_readiness(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    return evaluate_case_readiness(record)


@app.put("/api/branches/{branch}/cases/{number}/sourcing")
def change_case_sourcing(branch: int, number: str, data: CaseSourcingChangeInput, user: Actor):
    branch_access(user, branch, {"BM", "ADMIN", "SUPER_ADMIN"})
    record = case_detail(branch, number, user)
    if not data.reason.strip():
        raise HTTPException(422, "Enter a reason to change the sourcing employee")

    users = table("identity", "users")
    assignments = table("identity", "user_branch_roles")
    roles = table("identity", "roles")
    with database("identity").connect() as connection:
        employee = connection.execute(select(
            users.c.id, users.c.full_name, users.c.employee_code, roles.c.code.label("role_code")
        ).select_from(users.join(assignments, assignments.c.user_id == users.c.id)
            .join(roles, roles.c.id == assignments.c.role_id)).where(
                users.c.id == data.employee_id,
                assignments.c.branch_id == branch,
                func.lower(users.c.status) == "active",
                roles.c.code.in_(("SM", "BM"))
            )).mappings().first()
    if employee is None:
        raise HTTPException(422, "Choose an active SM or BM assigned to this branch")

    cases = table("los", "application_details")
    stage_cases = table("los", "application_stage_cases")
    stage_history = table("los", "application_stage_history")
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    old_id = record.get("sourced_by_user_id")
    old_name = None
    with database("los").begin() as connection:
        current = connection.execute(select(cases).where(cases.c.id == record["id"]).with_for_update()).mappings().one()
        old_id = current.get("sourced_by_user_id")
        linked_stage = connection.execute(select(stage_cases).where(
            stage_cases.c.legacy_application_id == record["id"]
        ).with_for_update()).mappings().first()
        connection.execute(cases.update().where(cases.c.id == record["id"]).values(
            sourced_by_user_id=employee["id"]))
        if linked_stage:
            old_name = linked_stage.get("sourcing_employee_name_snapshot")
            connection.execute(stage_cases.update().where(stage_cases.c.id == linked_stage["id"]).values(
                sourcing_employee_id=employee["id"],
                sourcing_employee_name_snapshot=employee["full_name"],
                sourcing_employee_code_snapshot=employee["employee_code"],
                sourcing_employee_role_snapshot=employee["role_code"],
                updated_at=stamp,
            ))
            connection.execute(stage_history.insert().values(
                case_id=linked_stage["id"], actor_id=user,
                action="SOURCING_EMPLOYEE_CHANGED", from_step=linked_stage["step"],
                to_step=linked_stage["step"], from_status=linked_stage["status"],
                to_status=linked_stage["status"], reason=data.reason.strip(),
                details={"old_employee_id": old_id, "old_employee_name": old_name,
                         "new_employee_id": employee["id"], "new_employee_name": employee["full_name"]},
                created_at=stamp,
            ))
    from app.modules.audit.public import make_event, publish_event
    actor_roles = ",".join(sorted(item["code"] for item in identify(user))) or "UNKNOWN"
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user,
        actor_name=f"Employee {user}", actor_role=actor_roles, occurred_at=stamp.isoformat(),
        module="los", entity="application", entity_id=str(record["id"]),
        action="SOURCING_EMPLOYEE_CHANGED", branch_id=branch,
        old_value={"employee_id": old_id, "name": old_name},
        new_value={"employee_id": employee["id"], "name": employee["full_name"],
                   "employee_code": employee["employee_code"], "role": employee["role_code"]},
        reason=data.reason.strip()))
    return {"application_id": record["id"], "sourcing_employee": {
        "id": employee["id"], "name": employee["full_name"],
        "employee_code": employee["employee_code"], "role": employee["role_code"]}}


@app.get("/api/branches/{branch}/entry-options")
def entry_options(branch: int, user: Actor):
    branch_access(user, branch, {"SM", "BM"})
    products = table("los", "product_versions")
    with database("los").connect() as connection:
        versions = connection.execute(select(products).where(products.c.published_at.is_not(None),
            products.c.approval_status == "APPROVED")).mappings().all()
    latest = {}
    for version in versions:
        configuration = version["configuration"] or {}
        if configuration.get("policy_limits_pending") is not False or configuration.get("workflow_requirements_pending_business_approval") is not False:
            continue
        key = (version["product_code"], version["sub_product_code"])
        if key not in latest or version["version"] > latest[key]["version"]:
            latest[key] = version
    available = [row for row in latest.values() if row["is_active"]]
    return {"products": available}


@app.post("/api/branches/{branch}/cases", status_code=201)
def create_case(branch: int, data: CaseInput, user: Actor):
    assignment = branch_access(user, branch, {"SM", "BM"})
    source = data.sourced_by_user_id or user
    if source != user:
        if assignment["code"] != "BM":
            raise HTTPException(403, "Only a BM can enter a case for another officer")
        branch_access(source, branch, {"SM"})
    if (data.latitude is None) != (data.longitude is None):
        raise HTTPException(422, "Provide both coordinates")
    if data.customer_id is None and not data.borrower_name:
        raise HTTPException(422, "Enter a borrower name or select an existing customer")
    customers = table("customer", "customers")
    customer_id = data.customer_id
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if customer_id is not None:
        with database("customer").connect() as connection:
            if not connection.execute(select(customers.c.id).where(customers.c.id == customer_id)).scalar():
                raise HTTPException(422, "Customer does not exist")
    else:
        name = data.borrower_name.strip()
        if len(name) < 2:
            raise HTTPException(422, "Enter the borrower's full name")
        from app.modules.los.services.customer_number_service import resolve_customer
        customer_id, _ = resolve_customer(full_name=name, mobile=data.borrower_mobile, pan=data.borrower_pan,
            email=data.borrower_email, customer_type=data.customer_type)
    cases, requirements, summary, products = (table("los", name) for name in (
        "application_details", "loan_requirement", "los_summary", "product_versions"
    ))
    number = "APP-" + secrets.token_hex(8).upper()
    with database("los").begin() as connection:
        product = connection.execute(select(products).where(
            products.c.id == data.product_version_id, products.c.published_at.is_not(None),
            products.c.is_active.is_(True), products.c.approval_status == "APPROVED"
        )).mappings().one_or_none()
        if product is None:
            raise HTTPException(422, "Product version is unavailable")
        configuration = product["configuration"] or {}
        if configuration.get("policy_limits_pending") is not False or configuration.get("workflow_requirements_pending_business_approval") is not False:
            raise HTTPException(409, "This product is not open for application intake until its policy and workflow rules are approved")
        current_version = connection.scalar(select(func.max(products.c.version)).where(
            products.c.product_code == product["product_code"],
            products.c.sub_product_code == product["sub_product_code"],
            products.c.published_at.is_not(None),
        ))
        if product["version"] != current_version:
            raise HTTPException(409, "Select the latest published product version")
        limits = product["configuration"] or {}
        if not Decimal(str(limits.get("min_amount", 0))) <= data.amount <= Decimal(str(limits.get("max_amount", data.amount))):
            raise HTTPException(422, "Amount is outside product limits")
        if data.tenure_months > limits.get("max_tenure_months", data.tenure_months):
            raise HTTPException(422, "Tenure is outside product limits")
        validate_product_fields(limits, data.product_fields)
        inserted = connection.execute(cases.insert().values(
            application_number=number, customer_id=customer_id, user_id=user,
            sourced_by_user_id=source, branch_id=branch, role_id=assignment["role_id"],
            latitude=data.latitude, longitude=data.longitude,
            location_captured_at=now if data.latitude is not None else None, created_at=now,
        ))
        key = inserted.inserted_primary_key[0]
        connection.execute(requirements.insert().values(
            application_id=key, product_version_id=data.product_version_id, requested_amount=data.amount,
            tenure_months=data.tenure_months, purpose=data.purpose,
            product_fields=data.product_fields,
        ))
        connection.execute(summary.insert().values(
            application_id=key, stage="Application", sub_stage=workflow_substage("Application"),
            status="Draft", assignee_user_id=user, stage_entered_at=now,
        ))
    return {"application_number": number, "customer_id": customer_id, "customer_code": include_customer_names([{"customer_id": customer_id}])[0]["customer_code"]}


SECTION_ROLES = {
    "borrower": {"SM", "BM"}, "loan_details": {"SM", "BM"},
    "employment_income": {"SM", "BM"},
    "product_details": {"SM", "BM", "CREDIT"}, "guarantor": {"SM", "BM", "PREOPS"},
    "psr_business": {"SM", "BM", "PREOPS"}, "psr_residence": {"SM", "BM", "PREOPS"},
    "psr_address": {"SM", "BM", "PREOPS"}, "bank_summary": {"CREDIT", "PRESANCTION"},
    "bureau": {"CREDIT", "PRESANCTION"}, "deviation": {"CREDIT", "PRESANCTION"},
    "agreement": {"POSTOPS"}, "disbursement": {"DISBURSEMENT"}, "qc": {"QC"},
}

SECTION_REQUIRED_FIELDS = {
    "borrower": ("full_name",), "loan_details": ("requested_amount", "tenure_months"),
    "employment_income": ("employer_name", "employer_type", "designation", "employment_since",
        "employee_id", "employment_type", "gross_salary", "net_salary", "salary_bank_name", "salary_account"),
    "guarantor": ("full_name", "mobile"),
    "psr_business": ("business_name", "business_address"),
    "psr_residence": ("residence_address",), "psr_address": ("address", "city", "pincode"),
    "deviation": ("deviation_type", "justification", "policy_reference", "reason_code", "decision"),
    "agreement": ("sanction_terms_verified", "kfs_verified", "consent_recorded", "esign_reference"),
    "disbursement": ("beneficiary_name", "bank_account_last_four", "ifsc", "payment_mode"),
    "qc": ("identity_verified", "loan_documents_verified", "disbursement_verified", "review_remarks"),
}
SECTION_WORKFLOW_STATES = {
    "borrower": {("Application", "Draft")}, "loan_details": {("Application", "Draft")},
    "employment_income": {("Application", "Draft")},
    "product_details": {("Application", "Draft"), ("Credit", "Pending Review")},
    "guarantor": {("Application", "Draft"), ("Pre-Ops", "Submitted")},
    "psr_business": {("Application", "Draft"), ("Pre-Ops", "Submitted")},
    "psr_residence": {("Application", "Draft"), ("Pre-Ops", "Submitted")},
    "psr_address": {("Application", "Draft"), ("Pre-Ops", "Submitted")},
    "bank_summary": {("Credit", "Pending Review"), ("Pre-Sanction", "Recommended")},
    "bureau": {("Credit", "Pending Review"), ("Pre-Sanction", "Recommended")},
    "deviation": {("Credit", "Pending Review"), ("Pre-Sanction", "Recommended")},
    "agreement": {("Post-Ops", "Approved"), ("Post-Ops", "Rework Required")},
    "disbursement": {("Disbursal", "Ready for Disbursement")},
    "qc": {("QC", "Disbursed")},
}


def require_section_role(user, branch, section_code):
    allowed = SECTION_ROLES.get(section_code)
    if allowed is None:
        raise HTTPException(404, "Unknown application section")
    return los_branch_access(user, branch, allowed | {"SUPER_ADMIN"})


def deviation_decision(application_id):
    sections = table("los", "application_sections")
    with database("los").connect() as connection:
        deviation = connection.execute(select(sections.c.payload, sections.c.completion_status).where(
            sections.c.application_id == application_id, sections.c.section_code == "deviation"
        )).mappings().one_or_none()
    if not deviation:
        return None
    payload = deviation["payload"] or {}
    if not str(payload.get("requested_exception", "")).strip():
        return None
    if deviation["completion_status"] != "COMPLETE" or payload.get("decision", "Pending") == "Pending":
        return "Pending"
    return payload.get("decision")


class ApplicationSectionInput(BaseModel):
    customer_otp: str | None = Field(default=None, max_length=6, repr=False)
    change_reason: str | None = None
    correction_intent: bool = False
    payload: dict[str, object]
    completion_status: str = Field(default="DRAFT", pattern="^(DRAFT|COMPLETE)$")


@app.get("/api/branches/{branch}/cases/{number}/sections")
def list_application_sections(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    sections = table("los", "application_sections")
    with database("los").connect() as connection:
        return connection.execute(select(sections).where(
            sections.c.application_id == record["id"]
        ).order_by(sections.c.section_code)).mappings().all()


@app.put("/api/branches/{branch}/cases/{number}/sections/{section_code}")
def save_application_section(branch: int, number: str, section_code: str,
                             data: ApplicationSectionInput, user: Actor):
    record = case_detail(branch, number, user)
    custom_field = custom_application_field(record, section_code) if section_code.startswith("custom_") else None
    application_data = section_code in rework.DATA_SECTIONS
    direct = data.correction_intent
    if direct and not application_data:
        raise HTTPException(422, "Only application data can be corrected using this action.")
    if application_data:
        allowed, reason = (rework.direct_correction_access if direct else rework.edit_access)(section_code, record, los_role_codes(user, branch), user)
        if not allowed:
            raise HTTPException(403, reason)
        assignment = los_branch_access(user, branch, (rework.DIRECT_CORRECTION_ROLES if direct else rework.STAGE_ROLES)[record["stage"]])
    elif section_code.startswith("custom_"):
        if custom_field is None:
            raise HTTPException(404, "Custom workflow section is not assigned to this stage")
        custom_roles = {"Application": {"SM", "BM"}, "Pre-Ops": {"PREOPS"}, "Credit": {"CREDIT"},
                        "Pre-Sanction": {"PRESANCTION"}, "Sanction": {"SANCTION"},
                        "Post-Ops": {"POSTOPS"}, "Disbursal": {"DISBURSEMENT"}, "QC": {"QC"}}
        assignment = los_branch_access(user, branch, custom_roles[record["stage"]] | {"SUPER_ADMIN"})
        if record["status"] in {"Completed", "Declined"}:
            raise HTTPException(409, "Completed or declined applications are read-only")
        if not re.fullmatch(r"custom_[a-z0-9_]{1,41}", section_code):
            raise HTTPException(422, "Custom section code is invalid")
    else:
        assignment = require_section_role(user, branch, section_code)
    if not application_data and not section_code.startswith("custom_") and (record["stage"], record["status"]) not in SECTION_WORKFLOW_STATES[section_code] and not can_resume_application_entry(section_code, record["stage"], record["status"]):
        raise HTTPException(409, f"{section_code.replace('_', ' ').title()} cannot be edited at this workflow stage")
    if len(json.dumps(data.payload, ensure_ascii=False)) > 200_000:
        raise HTTPException(413, "Application section data exceeds 200 KB")
    if "customer_otp" in data.payload:
        raise HTTPException(422, "OTP must not be included in application data.")
    previous_payload = record["sections"].get(section_code, {})
    payload = {**previous_payload, **data.payload} if application_data else dict(data.payload)
    if application_data and not direct and record["stage"] in rework.DIRECT_CORRECTION_ROLES and rework.changed_fields(previous_payload, payload):
        raise HTTPException(409, "Use Request change and verify customer OTP to correct application data.")
    if application_data:
        customer_edit_otp.require_correction_otp(record["stage"], section_code, previous_payload, payload, data.customer_otp,
            required=direct or bool(record.get("customer_edit_otp_required")))
    if direct:
        if not 3 <= len(str(data.change_reason or "").strip()) <= 500:
            raise HTTPException(422, "Enter the reason for correcting case data.")
        changed = set(rework.changed_fields(previous_payload, payload))
        if not changed:
            raise HTTPException(422, "Change at least one field before saving the correction.")
        if changed.intersection(rework.TERM_FIELDS - {"requested_amount", "tenure_months", "repayment_frequency"}):
            raise HTTPException(409, "Approved terms cannot be overwritten. Correct requested terms and obtain fresh Credit approval.")
    if application_data and record.get("stage_move_open") and set(rework.changed_fields(previous_payload, payload)).intersection(rework.TERM_FIELDS - {"requested_amount", "tenure_months", "repayment_frequency"}):
        raise HTTPException(409, "Approved terms cannot be overwritten. Correct requested terms and obtain fresh Credit approval.")
    if application_data and not direct and record["credit_terms_locked"] and not record.get("stage_move_open") and set(rework.changed_fields(previous_payload, payload)).intersection(rework.TERM_FIELDS):
        raise HTTPException(409, "Loan terms are locked after Credit approval. Request a Credit reappraisal.")
    if data.completion_status == "COMPLETE":
        required_rule = ({"mandatory_fields": [field["key"] for field in custom_field[1].get("fields", []) if field.get("required")]}
                         if custom_field else section_validation_rule(record.get("configuration") or {}, section_code))
        missing = missing_required_fields(required_rule, payload)
        if missing:
            tab_label = "Financial" if section_code == "employment_income" else section_code.replace("_", " ").title()
            readable = {"employer_name": "Employer name", "employer_type": "Employer type",
                "designation": "Designation", "employment_since": "Employed since", "employee_id": "Employee ID",
                "employment_type": "Employment type", "gross_salary": "Gross monthly salary", "net_salary": "Net salary",
                "salary_bank_name": "Salary bank account bank name", "salary_account": "Salary bank account available"}
            raise HTTPException(422, f"{tab_label} tab · Complete required field(s): " + ", ".join(readable.get(key, key) for key in missing))
        if section_code == "deviation" and payload.get("decision") == "Declined" and not str(payload.get("decision_remarks", "")).strip():
            raise HTTPException(422, "Enter remarks when declining a deviation")
        if section_code == "agreement" and any(payload.get(key) != "Yes" for key in (
            "sanction_terms_verified", "kfs_verified", "consent_recorded"
        )):
            raise HTTPException(422, "Confirm sanction terms, KFS and customer consent before completing this section")
        if section_code == "qc" and any(payload.get(key) != "Yes" for key in (
            "identity_verified", "loan_documents_verified", "disbursement_verified"
        )):
            raise HTTPException(422, "All QC verification checks must be Yes")
    if section_code == "guarantor" and data.completion_status == "COMPLETE":
        from app.modules.los.services.customer_number_service import resolve_customer
        identity, code = resolve_customer(full_name=payload.get("full_name"),
            mobile=payload.get("mobile"), pan=payload.get("pan"))
        payload.update(customer_id=identity, customer_code=code)
    if application_data and any(key in data.payload and data.payload[key] != previous_payload.get(key)
            for key in ("customer_id", "customer_code")):
        raise HTTPException(422, "Customer numbers cannot be edited.")
    if section_code == "co_applicants_guarantors":
        from app.modules.los.services.customer_number_service import number_case_parties
        payload = number_case_parties(payload, previous_payload, data.completion_status == "COMPLETE")
    if section_code == "borrower" and "pan_number" in data.payload:
        payload["pan"] = data.payload["pan_number"]
    loan_update = None
    product_field_values = {}
    if section_code == "borrower":
        name = str(payload.get("full_name", record["customer_name"])).strip()
        if len(name) < 2:
            raise HTTPException(422, "Borrower full name is required")
        customer_type = str(payload.get("customer_type", record.get("customer_type") or "INDIVIDUAL"))
        if customer_type not in {"INDIVIDUAL", "BUSINESS"}:
            raise HTTPException(422, "Customer type must be INDIVIDUAL or BUSINESS")
        if application_data:
            mobile = str(payload.get("mobile") or "").strip()
            pan = str(payload.get("pan") or payload.get("pan_number") or "").strip().upper()
            errors = []
            if mobile and not re.fullmatch(r"(?:\+?91)?[0-9]{10}", mobile):
                errors.append({"field": "mobile", "message": "Enter a valid 10-digit mobile number."})
            if pan and not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan):
                errors.append({"field": "pan", "message": "Enter a valid PAN."})
            if errors:
                raise HTTPException(422, {"message": "Review the borrower identity fields.", "field_errors": errors})
            if "pan" in payload or "pan_number" in payload:
                payload.update(pan=pan, pan_number=pan)
        payload.update({"full_name": name, "customer_type": customer_type})
        product_keys = {field.get("key") for field in (record.get("configuration") or {}).get("fields", [])
                        if isinstance(field, dict) and field.get("key")}
        product_field_values = {key: payload[key] for key in product_keys if key in payload}
        if product_field_values:
            validate_product_fields(record.get("configuration") or {}, product_field_values)
    if section_code == "employment_income":
        for key in ("gross_salary", "net_salary", "other_income", "monthly_obligations"):
            value = payload.get(key)
            if value in (None, ""):
                continue
            try:
                amount = Decimal(str(value))
            except (InvalidOperation, TypeError, ValueError):
                raise HTTPException(422, f"Financial tab · {key.replace('_', ' ').title()} must be a number")
            if not amount.is_finite() or amount < 0:
                raise HTTPException(422, f"Financial tab · {key.replace('_', ' ').title()} must be zero or greater")
        if data.completion_status == "COMPLETE" and str(payload.get("salary_account", "")).lower() not in {"yes", "true", "1"}:
            raise HTTPException(422, "Financial tab · Salary bank account is required")
        product_keys = {field.get("key") for field in (record.get("configuration") or {}).get("fields", [])
                        if isinstance(field, dict) and field.get("key")}
        aliases = {
            "employer_name": "employer_name", "employee_id": "employee_id",
            "employment_since": "employment_start_date", "employment_type": "employment_type",
            "gross_salary": "gross_monthly_salary", "net_salary": "net_monthly_salary",
            "salary_bank_name": "salary_account_bank",
        }
        product_field_values = {target: payload[source] for source, target in aliases.items()
                                if target in product_keys and payload.get(source) not in (None, "")}
        if product_field_values:
            validate_product_fields(record.get("configuration") or {}, product_field_values,
                                     tab_label="Financial")
    if section_code == "deviation":
        if record["stage"] not in {"Credit", "Pre-Sanction"}:
            raise HTTPException(409, "Deviation changes are available only during Credit and Pre-Sanction")
        if record["stage"] == "Credit" and assignment["code"] != "CREDIT":
            raise HTTPException(403, "Only Credit can record the deviation request during Credit review")
        if record["stage"] == "Pre-Sanction" and assignment["code"] != "PRESANCTION":
            raise HTTPException(403, "Only Pre-Sanction can record the deviation decision")
        if payload.get("decision") in {"Approved", "Declined"} and assignment["code"] != "PRESANCTION":
            raise HTTPException(403, "Deviation approval or decline requires Pre-Sanction access")
        reason_code = str(payload.get("reason_code", "")).strip().upper()
        if data.completion_status == "COMPLETE" and not get_reason_code(reason_code, "DEVIATION", record["stage"]):
            raise HTTPException(422, "Select an active deviation reason code for this stage")
        if payload.get("decision") in {"Approved", "Declined"} and assignment["code"] != "PRESANCTION":
            raise HTTPException(403, "Only an independent Pre-Sanction approver may decide a deviation")
    if section_code == "product_details":
        validate_product_fields(record.get("configuration") or {}, payload,
                                require_required=data.completion_status == "COMPLETE")
    elif section_code == "loan_details":
        requirements = table("los", "loan_requirement")
        configuration = record.get("configuration") or {}
        try:
            amount = Decimal(str(payload.get("requested_amount", record["requested_amount"])))
            tenure = int(payload.get("tenure_months", record["tenure_months"]))
        except (InvalidOperation, TypeError, ValueError):
            raise HTTPException(422, "Enter a valid requested amount and tenure")
        if not amount.is_finite() or amount <= 0 or amount < Decimal(str(configuration.get("min_amount", 0))) or amount > Decimal(str(configuration.get("max_amount", amount))):
            raise HTTPException(422, "Requested amount is outside configured product limits")
        if tenure <= 0 or tenure > int(configuration.get("max_tenure_months", tenure)):
            raise HTTPException(422, "Tenure is outside configured product limits")
        payload.update({"requested_amount": str(amount), "tenure_months": tenure})
        loan_update = (requirements, {"requested_amount": amount, "tenure_months": tenure,
                                     "purpose": str(payload.get("purpose", "")).strip() or None})
    sections = table("los", "application_sections")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    routed = None
    with database("los").begin() as connection:
        if application_data:
            locked = rework.lock_case(connection, record["id"], record["stage"])
            if locked.get("assignee_user_id") != record.get("assignee_user_id") or locked.get("sub_stage") != record.get("sub_stage") or ("stage_entered_at" in record and locked.get("stage_entered_at") != record.get("stage_entered_at")):
                raise HTTPException(409, "Case assignment or workflow step changed. Refresh before saving.")
            stored = connection.execute(select(sections.c.payload).where(sections.c.application_id == record["id"],
                sections.c.section_code == section_code).with_for_update()).scalar_one_or_none() or {}
            if stored != previous_payload:
                raise HTTPException(409, "This section changed. Refresh before saving.")
            if not direct and not stage_move.open_move(connection, record["id"]) and rework.credit_terms_locked(connection, record["id"]) and (locked["stage"] == "Credit" or section_code == "loan_details" or set(rework.changed_fields(stored, payload)).intersection(rework.TERM_FIELDS)):
                raise HTTPException(409, "Loan terms are locked after Credit approval. Request a Credit reappraisal.")
            customer_edit_otp.require_correction_otp(locked["stage"], section_code, stored, payload, data.customer_otp,
                required=direct or rework.credit_terms_locked(connection, record["id"]) or rework.has_correction_request(connection, record["id"]))
            routed = rework.record_change(connection, record["id"], locked, section_code, stored, payload, data.change_reason, user, direct_correction=direct)
        if loan_update:
            requirement_table, values = loan_update
            connection.execute(requirement_table.update().where(
                requirement_table.c.application_id == record["id"]
            ).values(**values))
        elif section_code == "product_details" or product_field_values:
            requirements = table("los", "loan_requirement")
            existing = connection.execute(select(requirements.c.product_fields).where(
                requirements.c.application_id == record["id"]
            )).scalar_one() or {}
            field_updates = payload if section_code == "product_details" else product_field_values
            if direct:
                field_updates = {k: v for k, v in field_updates.items() if k not in
                    rework.TERM_FIELDS - {"requested_amount", "tenure_months", "repayment_frequency"}}
            connection.execute(requirements.update().where(
                requirements.c.application_id == record["id"]
            ).values(product_fields={**existing, **field_updates}))
        current = connection.execute(select(sections).where(
            sections.c.application_id == record["id"], sections.c.section_code == section_code
        )).mappings().one_or_none()
        values = {"payload": payload, "completion_status": data.completion_status,
                  "updated_by": user, "updated_at": now}
        if current:
            connection.execute(sections.update().where(sections.c.id == current["id"]).values(**values))
        else:
            connection.execute(sections.insert().values(
                application_id=record["id"], section_code=section_code, **values
            ))
        updated_nominee = None
        if section_code == "co_applicants_guarantors":
            from app.modules.los.services.nominee import application_parties, sync_nominee_from_party
            communication = connection.execute(select(sections).where(
                sections.c.application_id == record["id"], sections.c.section_code == "communication"
            ).with_for_update()).mappings().one_or_none()
            if communication:
                old_nominee = dict(communication["payload"] or {})
                reference = str(old_nominee.get("nominee_party_id") or "")
                if reference:
                    party = next((item for item in application_parties(payload) if str(item.get("party_id")) == reference), None)
                    if party is None:
                        raise HTTPException(422, "Choose a different nominee before removing this linked party.")
                    nominee = sync_nominee_from_party(old_nominee, party)
                    if nominee != old_nominee:
                        updated_nominee = nominee
                        connection.execute(sections.update().where(sections.c.id == communication["id"]).values(
                            payload=nominee, updated_by=user, updated_at=now))
        if application_data:
            intake = table("los", "application_stage_cases")
            entry_sections = table("los", "application_stage_sections")
            intake_id = connection.scalar(select(intake.c.id).where(intake.c.legacy_application_id == record["id"]))
            if intake_id:
                if updated_nominee is not None:
                    connection.execute(entry_sections.update().where(
                        entry_sections.c.case_id == intake_id, entry_sections.c.section_code == "communication"
                    ).values(payload=updated_nominee, updated_by=user, updated_at=now))
                existing_entry = connection.scalar(select(entry_sections.c.id).where(entry_sections.c.case_id == intake_id, entry_sections.c.section_code == section_code))
                if existing_entry:
                    connection.execute(entry_sections.update().where(entry_sections.c.id == existing_entry).values(**values))
                else:
                    connection.execute(entry_sections.insert().values(case_id=intake_id, section_code=section_code, **values))
        saved = connection.execute(select(sections).where(
            sections.c.application_id == record["id"], sections.c.section_code == section_code
        )).mappings().one()
    rework.allocate_return(record["id"], branch, routed)
    return saved


class DataChangeRequest(BaseModel):
    section_code: str
    reason: str = Field(min_length=3, max_length=500)


class DirectChangeVerification(DataChangeRequest):
    customer_otp: str | None = Field(default=None, max_length=6, repr=False)


@app.post("/api/branches/{branch}/cases/{number}/data-change-verify")
def verify_case_data_change(branch: int, number: str, data: DirectChangeVerification, user: Actor):
    record = case_detail(branch, number, user)
    allowed, reason = rework.direct_correction_access(data.section_code, record, los_role_codes(user, branch), user)
    if not allowed:
        raise HTTPException(403, reason)
    los_branch_access(user, branch, rework.DIRECT_CORRECTION_ROLES[record["stage"]])
    if not 3 <= len(str(data.reason or "").strip()) <= 500:
        raise HTTPException(422, "Enter a reason for correcting application data.")
    # Verify before revealing editable fields. Saves repeat server verification
    # and authorization under the case lock; this endpoint does not mutate data.
    customer_edit_otp.require_correction_otp(record["stage"], data.section_code,
        {}, {"correction": True}, data.customer_otp, required=True)
    return {"verified": True}


@app.post("/api/branches/{branch}/cases/{number}/data-change-request")
def request_case_data_change(branch: int, number: str, data: DataChangeRequest, user: Actor):
    record = case_detail(branch, number, user)
    if data.section_code not in rework.REQUEST_SECTIONS:
        raise HTTPException(422, "Choose an application data section.")
    with database("los").begin() as connection:
        current = rework.lock_case(connection, record["id"], record["stage"])
        if stage_move.installed(connection):
            raise HTTPException(409, "Use Stage Move to raise a new query or request a correction.")
        if current.get("assignee_user_id") != user:
            raise HTTPException(403, "Only the current assigned officer can request a correction.")
        if current["stage"] in rework.DIRECT_CORRECTION_ROLES:
            raise HTTPException(409, "Open Request change, edit the section and verify customer OTP before saving.")
        if current["stage"] == "Application":
            raise HTTPException(409, "Edit the application directly in this stage.")
        if current["stage"] not in rework.ORDER:
            raise HTTPException(409, "The current workflow stage does not support corrections.")
        routed = rework.record_change(connection, record["id"], current, data.section_code,
            {}, {}, data.reason, user, request_only=True)
    rework.allocate_return(record["id"], branch, routed)
    return {"stage": routed["stage"], "step": routed["step"], "message": "Correction requested. Dependent evidence must be reviewed again."}


MAX_DOCUMENT_BYTES = 15 * 1024 * 1024
ALLOWED_DOCUMENT_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
DOCUMENT_SUBSTAGES = {"PSR": {"PSR Business", "PSR Residence", "PSR Address"}, "Guarantor": {"Guarantor"}}


def document_storage_root():
    from app.modules.los.services.document_storage import legacy_document_root
    return legacy_document_root()


@app.get("/api/branches/{branch}/cases/{number}/documents")
def list_application_documents(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    documents = table("los", "application_documents")
    with database("los").connect() as connection:
        return connection.execute(select(documents).where(
            documents.c.application_id == record["id"]
        ).order_by(documents.c.uploaded_at.desc())).mappings().all()


@app.post("/api/branches/{branch}/cases/{number}/documents", status_code=201)
async def upload_application_document(branch: int, number: str, user: Actor,
                                      category: str = Form(...), stage: str = Form(...),
                                      sub_stage: str = Form(...),
                                      file: UploadFile = File(...), party_reference: str | None = Form(None),
                                      change_reason: str | None = Form(None), customer_otp: str | None = Form(None),
                                      correction_intent: bool = Form(False)):
    record = case_detail(branch, number, user)
    payload = (record.get("sections") or {}).get("co_applicants_guarantors")
    reference = validate_document_party(party_reference, payload) if isinstance(party_reference, str) else None
    documents = table("los", "application_documents")
    if reference and "party_reference" not in documents.c:
        raise HTTPException(503, "Apply the LOS document-party migration before tagging new evidence.")
    if stage not in {"Application", "Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "Disbursal", "QC", "PSR", "Guarantor"}:
        raise HTTPException(422, "Unknown document stage")
    if stage in DOCUMENT_SUBSTAGES and sub_stage not in DOCUMENT_SUBSTAGES[stage]:
        raise HTTPException(422, "Sub-stage does not belong to the selected stage")
    if stage not in DOCUMENT_SUBSTAGES and sub_stage not in workflow_stage_config(stage)["sub_stages"]:
        raise HTTPException(422, "Sub-stage does not belong to the selected stage")
    direct = correction_intent is True
    credit_evidence = record.get("stage") == "Credit"
    if not direct and record.get("stage") in rework.DIRECT_CORRECTION_ROLES and stage in {"Application", "Pre-Ops", "Credit", "PSR", "Guarantor"}:
        raise HTTPException(409, "Use Request change and verify customer OTP to correct application evidence.")
    if direct:
        allowed, reason = rework.direct_correction_access("customer_documents", record, los_role_codes(user, branch), user)
        if not allowed:
            raise HTTPException(403, reason)
        los_branch_access(user, branch, rework.DIRECT_CORRECTION_ROLES[record["stage"]])
        if stage not in {"Application", "Pre-Ops", "Credit", "PSR", "Guarantor"}:
            raise HTTPException(422, "Choose an original application evidence stage for correction.")
        if not 3 <= len(str(change_reason or "").strip()) <= 500:
            raise HTTPException(422, "Enter the reason for correcting evidence.")
        customer_edit_otp.require_correction_otp(record["stage"], "customer_documents", {}, {"document_upload": True}, customer_otp, required=True)
    elif credit_evidence:
        allowed, reason = rework.edit_access("borrower", record, los_role_codes(user, branch), user)
        if not allowed:
            raise HTTPException(403, reason)
        los_branch_access(user, branch, rework.CREDIT_ROLES)
        if stage not in {"Credit", "PSR", "Guarantor"}:
            raise HTTPException(422, "Choose Credit, PSR or Guarantor for new Credit evidence.")
        if not 3 <= len(str(change_reason or "").strip()) <= 500:
            raise HTTPException(422, {"message": "Enter the reason for adding Credit evidence.",
                "field_errors": [{"field": "change_reason", "message": "Enter 3 to 500 characters."}]})
    else:
        require_section_role(user, branch, "psr_business" if stage == "PSR" else "guarantor" if stage == "Guarantor" else {
            "Application": "borrower", "Pre-Ops": "guarantor", "Credit": "deviation", "Pre-Sanction": "deviation",
            "Sanction": "deviation", "Post-Ops": "agreement", "Disbursal": "disbursement", "QC": "qc"
        }.get(stage, "borrower"))
    category = category.strip().lower()
    from app.shared.rule_registry import normalize_document_code
    specification = next((item for item in record.get("document_checklist", [])
                          if normalize_document_code(item.get("document_code")) == normalize_document_code(category)), None)
    validate_master_party(specification, reference, payload)

    if not re.fullmatch(r"[a-z0-9_-]{2,64}", category):
        raise HTTPException(422, "Document category format is invalid")
    mime_type = (file.content_type or "").lower()
    if mime_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(415, "Only PDF, JPG, PNG and WEBP files are accepted")
    safe_name = Path(file.filename or "upload").name[:255]
    extension = Path(safe_name).suffix.lower()
    storage_key = f"{record['id']}/{uuid.uuid4().hex}{extension}"
    root = document_storage_root()
    target = (root / storage_key).resolve()
    if root not in target.parents:
        raise HTTPException(400, "Invalid storage path")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    routed = None
    try:
        with target.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_DOCUMENT_BYTES:
                    raise HTTPException(413, "Maximum file size is 15 MB")
                digest.update(chunk)
                output.write(chunk)
        if size == 0:
            raise HTTPException(422, "The uploaded file is empty")
        with target.open("rb") as uploaded:
            signature = uploaded.read(16)
        valid_signature = (
            (mime_type == "application/pdf" and signature.startswith(b"%PDF-")) or
            (mime_type == "image/jpeg" and signature.startswith(b"\xff\xd8\xff")) or
            (mime_type == "image/png" and signature.startswith(bytes([137, 80, 78, 71, 13, 10, 26, 10]))) or
            (mime_type == "image/webp" and signature.startswith(b"RIFF") and signature[8:12] == b"WEBP")
        )
        if not valid_signature:
            raise HTTPException(415, "File content does not match the selected document type")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            if stage in {"Application", "Pre-Ops", "Credit", "PSR", "Guarantor"} and rework.has_correction_request(connection, record["id"], "customer_documents"):
                rework.lock_case(connection, record["id"], record["stage"])
                customer_edit_otp.require_correction_otp(record["stage"], "customer_documents", {}, {"document_upload": True}, customer_otp, required=True)
            if direct:
                locked = rework.lock_case(connection, record["id"], record["stage"])
                if locked.get("assignee_user_id") != user or locked["sub_stage"] != record["sub_stage"]:
                    raise HTTPException(409, "Case assignment or workflow step changed. Refresh before uploading.")
                customer_edit_otp.require_correction_otp(locked["stage"], "customer_documents", {}, {"document_upload": True}, customer_otp, required=True)
            elif credit_evidence:
                locked = rework.lock_case(connection, record["id"], "Credit")
                if locked["sub_stage"] != record["sub_stage"] or rework.credit_terms_locked(connection, record["id"]):
                    raise HTTPException(409, "Credit workflow changed. Refresh before uploading evidence.")
            inserted = connection.execute(documents.insert().values(
                application_id=record["id"], stage=stage, sub_stage=sub_stage, category=category, file_name=safe_name,
                storage_key=storage_key, mime_type=mime_type, size_bytes=size, sha256=digest.hexdigest(),
                review_status="PENDING", uploaded_by=user, uploaded_at=now,
                **({"party_reference": reference} if reference else {}),
            ))
            doc_id = inserted.inserted_primary_key[0]
            if credit_evidence or direct:
                routed = rework.record_change(connection, record["id"], locked, "customer_documents",
                    {}, {"document_id": doc_id}, change_reason, user, direct_correction=direct)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    rework.allocate_return(record["id"], branch, routed)
    with database("los").connect() as connection:
        return connection.execute(select(documents).where(documents.c.id == doc_id)).mappings().one()


@app.get("/api/branches/{branch}/cases/{number}/documents/{document_id}/download")
def download_application_document(branch: int, number: str, document_id: int, user: Actor):
    record = case_detail(branch, number, user)
    documents = table("los", "application_documents")
    with database("los").connect() as connection:
        doc = connection.execute(select(documents).where(
            documents.c.id == document_id, documents.c.application_id == record["id"]
        )).mappings().one_or_none()
    if doc is None:
        raise HTTPException(404, "Document not found")
    root = document_storage_root()
    path = (root / doc["storage_key"]).resolve()
    if root in path.parents and path.is_file():
        return FileResponse(path, media_type=doc["mime_type"], filename=doc["file_name"],
                            content_disposition_type="inline", headers={"X-Content-Type-Options": "nosniff"})
    # Generated and application-stage documents use the private object adapter instead.
    from app.modules.los.services.document_storage import get_private_object
    from urllib.parse import quote
    try:
        content, _ = get_private_object(doc["storage_key"])
    except (OSError, ValueError):
        raise HTTPException(404, "Stored document is missing")
    return Response(content, media_type=doc["mime_type"], headers={
        "Content-Disposition": "inline; filename*=UTF-8''" + quote(doc["file_name"], safe=""),
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


class DocumentReviewInput(BaseModel):
    review_status: str = Field(pattern="^(VERIFIED|REJECTED)$")
    remarks: str | None = Field(default=None, max_length=500)
    reason_code: str | None = Field(default=None, max_length=64)


@app.patch("/api/branches/{branch}/cases/{number}/documents/{document_id}")
def review_application_document(branch: int, number: str, document_id: int,
                               data: DocumentReviewInput, user: Actor):
    record = case_detail(branch, number, user)
    if record["stage"] == "Credit":
        raise HTTPException(409, "Document review belongs to Pre-Ops. Add corrected evidence to return for review.")
    if record["stage"] == "Pre-Ops":
        los_branch_access(user, branch, {"PREOPS", "ADMIN", "SUPER_ADMIN"})
    documents = table("los", "application_documents")
    with database("los").begin() as connection:
        lock_query_case(connection, table("los", "los_summary"), record["id"])
        doc = connection.execute(select(documents).where(
            documents.c.id == document_id, documents.c.application_id == record["id"]
        )).mappings().one_or_none()
        if doc is None:
            raise HTTPException(404, "Document not found")
        if doc["review_status"] == "SUPERSEDED":
            raise HTTPException(409, "This document is outdated and retained for history. Generate or upload the current evidence.")
        if doc["category"] in {"SANCTION_SIGNED_COPY", "AGREEMENT_SIGNED", "AGREEMENT_MOCK_SIGNED"}:
            raise HTTPException(409, "Use the dedicated signing verification workflow, not the general Documents tab")
        role_section = {"Pre-Ops": "guarantor", "Credit": "deviation", "Pre-Sanction": "deviation",
                        "Sanction": "deviation", "Post-Ops": "agreement", "Disbursal": "disbursement", "QC": "qc"}.get(doc["stage"], "guarantor")
        if record["stage"] != "Pre-Ops":
            require_section_role(user, branch, role_section)
        if data.review_status == "REJECTED":
            if not data.reason_code or not get_reason_code(data.reason_code.strip().upper(), "DOCUMENT_REJECTION", "Pre-Ops"):
                raise HTTPException(422, "Documents tab · Select an active document rejection reason code")
            if not (data.remarks or "").strip():
                raise HTTPException(422, "Documents tab · Enter the document rejection details")
        connection.execute(documents.update().where(documents.c.id == document_id).values(
            review_status=data.review_status, reviewed_by=user,
            reviewed_at=datetime.now(timezone.utc).replace(tzinfo=None), review_remarks=data.remarks,
        ))
        if data.review_status == "REJECTED":
            queries = table("los", "application_queries")
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            connection.execute(queries.insert().values(application_id=record["id"], subject=f"Re-upload {doc['category']}",
                query_text=(data.remarks or "Document rejected; please upload a corrected document.").strip(), raised_by=user,
                assigned_role=(record.get("sourcing_employee_role_snapshot") or "SM"), status="OPEN",
                reason_code=data.reason_code.strip().upper(), linked_document_id=document_id,
                linked_field=f"document-{doc['category']}", due_at=now + timedelta(days=2), tat_paused_at=now,
                tat_pause_seconds=0, created_at=now, updated_at=now))
    audit_case_action(user, record, "DOCUMENT_REVIEWED", new_value={"document_id": document_id,
        "review_status": data.review_status, "reason_code": data.reason_code})
    return {"review_status": data.review_status}


class ApplicationQueryInput(BaseModel):
    subject: str = Field(min_length=2, max_length=160)
    query_text: str = Field(min_length=2, max_length=2000)
    assigned_role: str = Field(pattern="^(SM|BM|PREOPS|CREDIT|CREDIT_ANALYST|CREDIT_MANAGER|PRESANCTION|SANCTION|POSTOPS|DISBURSEMENT|QC)$")
    linked_field: str | None = Field(default=None, max_length=120)
    linked_document_id: int | None = Field(default=None, gt=0)
    due_at: datetime | None = None


def application_query_roles(user, branch):
    return los_role_codes(user, branch) | (role_codes(user) & {"SUPER_ADMIN"})


def require_query_action(query, user, roles, case, action, status_options):
    if query["status"] not in status_options:
        raise HTTPException(409, "This action is not available in the query's current status.")
    if not query_permissions(query, user, roles, case["stage"], case["status"])[action]:
        raise HTTPException(403, "Only the assigned branch role may respond, and only the query raiser or an authorized reviewer may clear or reopen.")


@app.get("/api/branches/{branch}/cases/{number}/queries")
def list_application_queries(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    queries = table("los", "application_queries")
    roles = application_query_roles(user, branch)
    with database("los").connect() as connection:
        items = connection.execute(select(queries).where(
            queries.c.application_id == record["id"]
        ).order_by(queries.c.id.desc())).mappings().all()
    return [{k: v for k, v in row.items() if k != "tat_pause_windows"} | {
        "permissions": query_permissions(row, user, roles, record["stage"], record["status"])
    } for row in items]


@app.post("/api/branches/{branch}/cases/{number}/queries", status_code=201)
def raise_application_query(branch: int, number: str, data: ApplicationQueryInput, user: Actor):
    record = case_detail(branch, number, user)
    with database("los").connect() as conn:
        if stage_move.installed(conn):
            raise HTTPException(409, "Use Stage Move to raise a new query or request a correction.")
    branch_access(user, branch)
    if len(data.subject.strip()) < 2 or len(data.query_text.strip()) < 2:
        raise HTTPException(422, "Enter a meaningful query subject and reason.")
    reference = (data.linked_field or "").removeprefix("document-party-ref:")
    if data.linked_field and data.linked_field.startswith("document-party-ref:"):
        if not reference or not validate_document_party(reference, (record.get("sections") or {}).get("co_applicants_guarantors")):
            raise HTTPException(422, "Select a saved party on this application.")
    available = branch_employees_by_roles(user, branch, sorted(query_target_roles(data.assigned_role)))
    if not available:
        raise HTTPException(422, "Assigned role is unavailable")
    queries = table("los", "application_queries")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        intake = table("los", "application_stage_cases")
        connection.execute(select(intake.c.id).where(
            intake.c.legacy_application_id == record["id"]).with_for_update()).first()
        lock_query_case(connection, table("los", "los_summary"), record["id"])
        if data.linked_document_id:
            documents = table("los", "application_documents")
            if not connection.scalar(select(documents.c.id).where(documents.c.application_id == record["id"],
                    documents.c.id == data.linked_document_id)):
                raise HTTPException(422, {"field": "linked_document_id", "message": "Choose a file on this case."})
        result = connection.execute(queries.insert().values(
            application_id=record["id"], subject=data.subject.strip(), query_text=data.query_text.strip(),
            raised_by=user, assigned_role=data.assigned_role, status="OPEN", linked_field=data.linked_field,
            linked_document_id=data.linked_document_id, due_at=data.due_at, tat_paused_at=now,
            tat_pause_seconds=0, created_at=now, updated_at=now,
        ))
        row = connection.execute(select(queries).where(queries.c.id == result.inserted_primary_key[0])).mappings().one()
    audit_case_action(user, record, "QUERY_RAISED", new_value={"query_id": row["id"], "assigned_role": data.assigned_role, "status": "OPEN"})
    return row


class ApplicationQueryResponse(BaseModel):
    response_text: str = Field(min_length=2, max_length=2000)
    close_query: bool = True


@app.post("/api/branches/{branch}/cases/{number}/queries/{query_id}/respond")
def respond_application_query(branch: int, number: str, query_id: int,
                              data: ApplicationQueryResponse, user: Actor):
    record = case_detail(branch, number, user)
    queries = table("los", "application_queries")
    roles = application_query_roles(user, branch)
    if len(data.response_text.strip()) < 2:
        raise HTTPException(422, "Enter a meaningful query response.")
    with database("los").begin() as connection:
        current = lock_query_case(connection, table("los", "los_summary"), record["id"])
        query = connection.execute(select(queries).where(
            queries.c.id == query_id, queries.c.application_id == record["id"]
        ).with_for_update()).mappings().one_or_none()
        if query is None:
            raise HTTPException(404, "Query not found")
        require_query_action(query, user, roles, current, "respond", {"OPEN", "REOPENED"})
        connection.execute(queries.update().where(queries.c.id == query_id).values(
            response_text=data.response_text.strip(), responded_by=user,
            status="RESPONDED",
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        ))
    audit_case_action(user, record, "QUERY_RESPONDED", new_value={"query_id": query_id, "status": "RESPONDED"})
    return {"status": "RESPONDED"}


@app.post("/api/branches/{branch}/cases/{number}/queries/{query_id}/clear")
def clear_application_query(branch: int, number: str, query_id: int, user: Actor):
    roles = application_query_roles(user, branch)
    record = case_detail(branch, number, user)
    queries = table("los", "application_queries")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        current = lock_query_case(connection, table("los", "los_summary"), record["id"])
        query = connection.execute(select(queries).where(queries.c.id == query_id,
            queries.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
        if query is None:
            raise HTTPException(404, "Query not found")
        require_query_action(query, user, roles, current, "clear", {"RESPONDED"})
        paused = query.get("tat_paused_at")
        if paused:
            intake = table("los", "application_stage_cases")
            linked = connection.execute(select(intake).where(intake.c.legacy_application_id == record["id"],
                intake.c.sales_locked.is_(False))).mappings().first()
            if linked:
                history = table("los", "application_stage_history")
                connection.execute(history.insert().values(case_id=linked["id"], actor_id=user,
                    action="QUERY_PAUSED", from_step=linked["step"], to_step=linked["step"],
                    from_status=linked["status"], to_status=linked["status"], created_at=now,
                    details={"query_id": query_id, "since": paused.isoformat(), "until": now.isoformat()}))
        pause_seconds = int(query.get("tat_pause_seconds") or 0) + (int((now - paused).total_seconds()) if paused else 0)
        updates = dict(status="CLEARED", tat_paused_at=None, tat_pause_seconds=pause_seconds, updated_at=now)
        if paused and now >= paused and "tat_pause_windows" in queries.c:
            updates["tat_pause_windows"] = [*(query.get("tat_pause_windows") or []), [paused.isoformat(), now.isoformat()]]
        connection.execute(queries.update().where(queries.c.id == query_id).values(**updates))
    audit_case_action(user, record, "QUERY_CLEARED", new_value={"query_id": query_id, "status": "CLEARED", "tat_pause_seconds": pause_seconds})
    return {"status": "CLEARED", "tat_pause_seconds": pause_seconds}


@app.post("/api/branches/{branch}/cases/{number}/queries/{query_id}/reopen")
def reopen_application_query(branch: int, number: str, query_id: int, user: Actor):
    roles = application_query_roles(user, branch)
    record = case_detail(branch, number, user)
    queries = table("los", "application_queries")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        current = lock_query_case(connection, table("los", "los_summary"), record["id"])
        query = connection.execute(select(queries).where(queries.c.id == query_id,
            queries.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
        if query is None:
            raise HTTPException(404, "Query not found")
        require_query_action(query, user, roles, current, "reopen", {"RESPONDED", "CLEARED"})
        connection.execute(queries.update().where(queries.c.id == query_id).values(
            status="REOPENED", tat_paused_at=query["tat_paused_at"] or now, updated_at=now))
    audit_case_action(user, record, "QUERY_REOPENED", new_value={"query_id": query_id, "status": "REOPENED"})
    return {"status": "REOPENED"}


@app.post("/api/branches/{branch}/cases/{number}/submit")
def submit_case(branch: int, number: str, user: Actor):
    branch_access(user, branch, {"SM", "BM", "ADMIN", "SUPER_ADMIN"})
    record = case_detail(branch, number, user)
    branch_roles = {row["code"] for row in identify(user, branch)}
    is_global_super_admin = any(row["code"] == "SUPER_ADMIN" for row in identify(user))
    if record["user_id"] != user and not (
        branch_roles.intersection({"BM", "ADMIN"}) or is_global_super_admin
    ):
        raise HTTPException(403, "Case belongs to another officer")
    require_approved_product_policy(record)
    readiness = evaluate_case_readiness(record)
    if readiness.get("error") or not readiness.get("ready"):
        missing = [item["error"] for item in readiness.get("items", []) if not item.get("done")]
        raise HTTPException(409, {"message": readiness.get("error") or "Application readiness is incomplete",
                                  "missing_fields": missing, "readiness": readiness})
    move_case(record, user, "Application", "Draft", "Pre-Ops", workflow_substage("Pre-Ops"), "Submitted", "")
    return {"stage": "Pre-Ops"}


def move_case(record, user, from_stage, from_status, to_stage, sub_stage, status, remarks, write_extra=None):
    summary, history = (table("los", name) for name in ("los_summary", "stage_history"))
    workflow_master = table("los", "workflow_master")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    entered = record["stage_entered_at"]
    paused_seconds = 0
    if from_stage == "Pre-Ops":
        queries = table("los", "application_queries")
        with database("los").connect() as connection:
            paused_seconds = connection.scalar(select(func.coalesce(func.sum(queries.c.tat_pause_seconds), 0)).where(
                queries.c.application_id == record["id"])) or 0
    with database("los").begin() as connection:
        stage_move._case_lock(connection, record["id"])
        from app.modules.los.services.application_queries import require_no_blocking_queries
        require_no_blocking_queries(connection, table("los", "application_queries"), record["id"])
        config_row = connection.execute(select(workflow_master.c.configuration).where(workflow_master.c.id == 1)).one_or_none()
        configured_edges = (config_row[0] or {}).get("allowed_stage_transitions", []) if config_row else []
        allowed_edges = {(edge.get("from"), edge.get("to")) for edge in configured_edges if isinstance(edge, dict)}
        if (from_stage, to_stage) not in allowed_edges:
            raise HTTPException(409, f"Workflow transition {from_stage} → {to_stage} is not configured")
        if write_extra is not None:
            write_extra(connection)
        result = connection.execute(summary.update().where(
            summary.c.application_id == record["id"], summary.c.stage == from_stage,
            summary.c.status == from_status, summary.c.stage_entered_at == entered,
        ).values(stage=to_stage, sub_stage=sub_stage, status=status,
                 stage_entered_at=now, assignee_user_id=None))
        if result.rowcount != 1:
            raise HTTPException(409, "Case has already moved")
        connection.execute(history.insert().values(
            application_id=record["id"], actor_id=user, from_stage=from_stage, to_stage=to_stage,
            from_sub_stage=record["sub_stage"], to_sub_stage=sub_stage,
            from_status=from_status, to_status=status,
            remarks=remarks, elapsed_seconds=max(0, int((now - entered).total_seconds()) - int(paused_seconds)),
            created_at=now,
        ))
        stage_move.finish_reapproval(connection, record, user, to_stage, sub_stage, status)
    from app.modules.audit.public import make_event, publish_event
    roles = ",".join(sorted(item["code"] for item in identify(user, record["branch_id"]))) or "UNKNOWN"
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user, actor_name=f"Employee {user}",
        actor_role=roles, occurred_at=now.isoformat(), module="los", entity="application",
        entity_id=str(record["id"]), action="STAGE_TRANSITION", branch_id=record["branch_id"],
        old_value={"stage": from_stage, "step": record["sub_stage"], "status": from_status},
        new_value={"stage": to_stage, "step": sub_stage, "status": status}, reason=remarks or None))
    if to_stage in {"Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "Disbursal", "QC"}:
        try:
            from app.modules.los.services.allocation_service import allocate_stage_entry
            allocation_result = allocate_stage_entry(record["id"], to_stage, from_stage,
                record["branch_id"], entered_at=now)
            logger.info("Stage allocation result application_id=%s stage=%s result=%s",
                record["id"], to_stage, allocation_result.get("status"))
        except Exception:
            logger.exception("Stage allocation failed application_id=%s from=%s to=%s",
                record["id"], from_stage, to_stage)


class ReviewInput(BaseModel):
    remarks: str = Field(max_length=500)


@app.post("/api/branches/{branch}/cases/{number}/preops-complete")
def complete_preops(branch: int, number: str, data: ReviewInput, user: Actor):
    raise HTTPException(409, "Pre-Ops must be completed from each configured step's readiness panel")


@app.get("/api/branches/{branch}/cases/{number}/history")
def case_history(branch: int, number: str, user: Actor):
    case_detail(branch, number, user, allow_unavailable=True)
    cases = table("los", "application_details")
    history = table("los", "stage_history")
    with database("los").connect() as connection:
        case_id = connection.scalar(select(cases.c.id).where(
            cases.c.branch_id == branch, cases.c.application_number == number))
        if case_id is None:
            raise HTTPException(404, "Application not found")
        return connection.execute(select(history).where(
            history.c.application_id == case_id
        ).order_by(history.c.id.desc())).mappings().all()

REVIEW_STEPS = {
    "credit-recommendation": ("CREDIT", "Credit", "Pending Review", "Pre-Sanction", "Recommended"),
    "conditions-review": ("PRESANCTION", "Pre-Sanction", "Recommended", "Sanction", "Awaiting Decision"),
}


@app.post("/api/branches/{branch}/cases/{number}/reviews/{step}")
def record_review(branch: int, number: str, step: str, data: ReviewInput, user: Actor):
    transition = REVIEW_STEPS.get(step)
    if transition is None:
        raise HTTPException(404, "Unknown review")
    role, stage, status, destination, next_status = transition
    los_branch_access(user, branch, {role})
    remarks = data.remarks.strip()
    if not remarks:
        raise HTTPException(422, "Enter review remarks")
    record = case_detail(branch, number, user)
    require_approved_product_policy(record)
    if record["stage"] != stage or record["status"] != status:
        raise HTTPException(409, "Application is not at the expected review stage")
    require_no_open_queries(record["id"], stage + " review")
    if step == "conditions-review" and deviation_decision(record["id"]) == "Pending":
        raise HTTPException(409, "Resolve the application deviation before sending it to Sanction")
    if step == "credit-recommendation":
        _, eligibility = evaluate_case_policy(record, user)
        if not eligibility["eligible"]:
            raise HTTPException(409, {"message": "Policy eligibility failed", "decision": eligibility})
    move_case(record, user, stage, status, destination, workflow_substage(destination), next_status, remarks)
    return {"stage": destination}


class SanctionInput(BaseModel):
    decision: str = Field(pattern="^(APPROVE|DECLINE)$")
    remarks: str = Field(min_length=1, max_length=500)
    sanctioned_amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    annual_interest_rate: Decimal | None = Field(default=None, gt=0, le=100, max_digits=7, decimal_places=4)
    tenure_months: int | None = Field(default=None, gt=0, le=600)


class SanctionFeeBreakupChangeInput(BaseModel):
    selected_options: list[str] = Field(default_factory=list)
    actuals: dict[str, Decimal] = Field(default_factory=dict)
    reason: str = Field(min_length=3, max_length=500)


class WorkflowActionInput(BaseModel):
    remarks: str = Field(min_length=2, max_length=500)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    reference: str | None = Field(default=None, max_length=100)
    failed_postops_step: str | None = Field(default=None, max_length=80)
    confirmed: bool = False


@app.post("/api/branches/{branch}/cases/{number}/sanction-decision")
def sanction_decision(branch: int, number: str, data: SanctionInput, user: Actor):
    los_branch_access(user, branch, {"SANCTION"})
    record = case_detail(branch, number, user)
    _require_legacy_post_sanction(record)
    require_approved_product_policy(record)
    if record["stage"] != "Sanction" or record["status"] != "Awaiting Decision":
        raise HTTPException(409, "Application is not awaiting a sanction decision")
    remarks = data.remarks.strip()
    if not remarks:
        raise HTTPException(422, "Enter decision remarks")
    require_no_open_queries(record["id"], "sanction decision")
    deviation_status = deviation_decision(record["id"])
    if data.decision == "APPROVE" and deviation_status == "Declined":
        raise HTTPException(409, "A declined deviation cannot be sanctioned")
    if data.decision == "APPROVE" and deviation_status == "Pending":
        raise HTTPException(409, "Resolve the application deviation before sanction approval")
    requirement = table("los", "loan_requirement")
    if data.decision == "APPROVE":
        if None in (data.sanctioned_amount, data.annual_interest_rate, data.tenure_months):
            raise HTTPException(422, "Enter sanctioned amount, annual interest rate and tenure")
        if data.sanctioned_amount > record["requested_amount"]:
            raise HTTPException(422, "Sanctioned amount cannot exceed the requested amount")
        existing_fields = record.get("product_fields") or {}
        fee_snapshot = {"application_id": record["id"], "product_code": record["product_code"],
            "sub_product_code": record.get("sub_product_code") or "STANDARD", "requested_amount": str(record["requested_amount"]),
            "sanctioned_amount": str(data.sanctioned_amount), "tenure_months": data.tenure_months,
            "annual_interest_rate": str(data.annual_interest_rate), "selected_options": existing_fields.get("selected_fee_options", []),
            "actuals": existing_fields.get("fee_actuals", {}),
            "as_of_date": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()}
        try:
            fee_breakup = calculate_application_fees(fee_snapshot, actor_id=user)
            calculate_schedule(data.sanctioned_amount, data.annual_interest_rate, data.tenure_months,
                application=fee_snapshot | {"requested_amount": str(data.sanctioned_amount)}, actor_id=user)
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        def save_sanction_terms(connection):
            existing = connection.execute(select(requirement.c.product_fields).where(
                requirement.c.application_id == record["id"]
            )).scalar_one() or {}
            connection.execute(requirement.update().where(
                requirement.c.application_id == record["id"]
            ).values(product_fields={**existing,
                "sanctioned_amount": str(data.sanctioned_amount),
                "annual_interest_rate": str(data.annual_interest_rate),
                "sanctioned_tenure_months": data.tenure_months,
                "sanction_fee_breakup": fee_breakup,
                "sanction_fee_breakup_locked_at": datetime.now(timezone.utc).isoformat(),
                "sanction_fee_breakup_kfs_reissue_required": False,
            }))
        move_case(record, user, "Sanction", "Awaiting Decision", "Post-Ops",
                  workflow_substage("Post-Ops"), "Approved", remarks, write_extra=save_sanction_terms)
    else:
        move_case(record, user, "Sanction", "Awaiting Decision", "Sanction",
                  workflow_substage("Sanction", "declined"), "Declined", remarks)
    return {"decision": data.decision}


@app.post("/api/branches/{branch}/cases/{number}/sanction-fee-breakup-change")
def request_sanction_fee_breakup_change(branch: int, number: str, data: SanctionFeeBreakupChangeInput, user: Actor):
    los_branch_access(user, branch, {"SANCTION"})
    record = case_detail(branch, number, user)
    if record["stage"] not in {"Post-Ops", "QC", "Disbursal"}:
        raise HTTPException(409, "A fee-breakup change can be requested only after sanction acceptance")
    fields = record.get("product_fields") or {}
    accepted = fields.get("sanction_fee_breakup")
    if not accepted:
        raise HTTPException(409, "No accepted sanction fee breakup exists")
    proposed_input = {"application_id": record["id"], "product_code": record["product_code"],
        "sub_product_code": record.get("sub_product_code") or "STANDARD",
        "requested_amount": str(fields.get("sanctioned_amount", record["requested_amount"])),
        "sanctioned_amount": str(fields.get("sanctioned_amount", record["requested_amount"])),
        "tenure_months": fields.get("sanctioned_tenure_months"),
        "annual_interest_rate": fields.get("annual_interest_rate"),
        "selected_options": data.selected_options, "actuals": {key: str(value) for key, value in data.actuals.items()},
        "as_of_date": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()}
    try:
        proposed = calculate_fee_breakup(proposed_input)
    except (LookupError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return request_change(module="los", entity="sanction_fee_breakup", entity_id=record["id"],
        operation="UPDATE_SANCTION_FEE_BREAKUP", maker_id=user, maker_name=f"Employee {user}",
        maker_role="SANCTION", branch_id=branch, old_value=accepted, new_value=proposed,
        request_data={"branch_id": branch, "application_number": number, "fee_input": proposed_input},
        reason=data.reason.strip())


@app.post("/api/branches/{branch}/cases/{number}/workflow-action")
def application_workflow_action(branch: int, number: str, data: WorkflowActionInput,
                                action: str, user: Actor):
    record = case_detail(branch, number, user)
    _require_legacy_post_sanction(record)
    require_approved_product_policy(record)
    roles = {"postops_complete": "POSTOPS", "disburse": "DISBURSEMENT",
             "qc_complete": "QC", "qc_rework": "QC"}
    role = roles.get(action)
    if role is None:
        raise HTTPException(422, "Unknown workflow action")
    los_branch_access(user, branch, {role})
    remarks = data.remarks.strip()
    if len(remarks) < 2:
        raise HTTPException(422, "Enter action remarks")
    if action in {"disburse", "qc_complete", "qc_rework"}:
        require_no_open_queries(record["id"], action.replace("_", " "))

    sections, documents, requirement = (table("los", name) for name in (
        "application_sections", "application_documents", "loan_requirement"
    ))
    with database("los").connect() as connection:
        saved_sections = {row["section_code"]: row for row in connection.execute(
            select(sections).where(sections.c.application_id == record["id"])
        ).mappings().all()}
        verified_documents = connection.execute(select(documents.c.category).where(
            documents.c.application_id == record["id"],
            documents.c.review_status == "VERIFIED", case_checklist_evidence(documents),
        )).scalars().all()
        loan = connection.execute(select(requirement).where(
            requirement.c.application_id == record["id"]
        )).mappings().one()
    product_fields = loan["product_fields"] or {}
    sanctioned_amount = Decimal(str(product_fields.get("sanctioned_amount", record["requested_amount"])))

    if action == "postops_complete":
        if record["stage"] != "Post-Ops" or record["status"] not in {"Approved", "Rework Required"}:
            raise HTTPException(409, "Application is not ready for Post-Ops clearance")
        require_no_open_queries(record["id"], "Post-Ops clearance")
        agreement = saved_sections.get("agreement")
        if not agreement or agreement["completion_status"] != "COMPLETE":
            raise HTTPException(409, "Complete the agreement and KFS checklist first")
        if not {"agreement", "kfs", "consent"}.issubset(set(verified_documents)):
            raise HTTPException(409, "Upload and verify the agreement, KFS and consent documents")
        if not data.confirmed:
            raise HTTPException(409, "Confirm that customer eSign or the approved manual signing evidence is verified")
        move_case(record, user, "Post-Ops", record["status"], "QC", workflow_substage("QC"),
                  "Pending QC", remarks)
        return {"stage": "QC", "status": "Pending QC"}

    if action == "disburse":
        if record["stage"] != "Disbursal" or record["status"] != "Ready for Disbursement":
            raise HTTPException(409, "Application is not ready for disbursement")
        if data.amount is None or not data.reference or not data.reference.strip():
            raise HTTPException(422, "Enter the disbursed amount and transaction reference")
        locked_breakup = product_fields.get("sanction_fee_breakup")
        if not locked_breakup:
            raise HTTPException(409, "Sanctioned fee breakup is missing; re-issue and accept the KFS before disbursal")
        fee_input = {"application_id": record["id"], "product_code": record["product_code"],
            "sub_product_code": record.get("sub_product_code") or "STANDARD",
            "requested_amount": str(sanctioned_amount), "sanctioned_amount": str(sanctioned_amount),
            "selected_options": (locked_breakup.get("selected_options") or product_fields.get("selected_fee_options", [])),
            "actuals": (locked_breakup.get("actuals") or product_fields.get("fee_actuals", {})),
            "annual_interest_rate": product_fields.get("annual_interest_rate"),
            "tenure_months": product_fields.get("sanctioned_tenure_months"),
            "as_of_date": locked_breakup.get("as_of_date") or datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()}
        try:
            current_breakup = calculate_fee_breakup(fee_input)
        except (LookupError, ValueError) as exc:
            raise HTTPException(409, "Unable to reproduce the accepted sanction fee breakup") from exc
        if not fee_breakups_match(locked_breakup, current_breakup):
            raise HTTPException(409, {"message": "Fee breakup differs from accepted sanction KFS; maker-checker approval and KFS re-issue are required", "sanction_fee_breakup": locked_breakup, "current_fee_breakup": current_breakup})
        if product_fields.get("sanction_fee_breakup_kfs_reissue_required"):
            with database("los").connect() as connection:
                latest_kfs = connection.execute(select(documents.c.uploaded_at).where(
                    documents.c.application_id == record["id"], documents.c.category == "kfs",
                    documents.c.review_status == "VERIFIED").order_by(documents.c.uploaded_at.desc()).limit(1)).scalar_one_or_none()
            changed_at = product_fields.get("sanction_fee_breakup_changed_at")
            if isinstance(changed_at, str):
                changed_at = datetime.fromisoformat(changed_at.replace("Z", "+00:00")).replace(tzinfo=None)
            if latest_kfs is None or (changed_at and latest_kfs.replace(tzinfo=None) <= changed_at):
                raise HTTPException(409, "Upload and verify the re-issued KFS reflecting the approved fee breakup before disbursal")
        try:
            expected_payout = validate_net_payout(locked_breakup, data.amount)
        except ValueError as exc:
            raise HTTPException(422, {"message": str(exc), "net_disbursal": locked_breakup["net_disbursal"]}) from exc
        disbursement = saved_sections.get("disbursement", {})
        disbursement_payload = disbursement.get("payload", {})
        required_disbursement_fields = ("beneficiary_name", "bank_account_last_four", "ifsc", "payment_mode")
        if disbursement.get("completion_status") != "COMPLETE" or any(
            not str(disbursement_payload.get(key, "")).strip() for key in required_disbursement_fields
        ):
            raise HTTPException(409, "Complete and save beneficiary and bank details before disbursement")
        payload = dict(disbursement.get("payload", {}))
        payload.update({"amount": str(data.amount), "reference": data.reference.strip(), "remarks": remarks,
                        "recorded_by": user, "recorded_at": datetime.now(timezone.utc).isoformat()})
        fees = locked_breakup
        payload.update({"gross_sanctioned_amount": str(sanctioned_amount),
            "fee_lines": fees.get("charges", []), "total_fees": fees.get("total_fees", fees.get("total_charges")),
            "total_gst": str(sum((Decimal(str(item.get("gst", 0))) for item in fees.get("charges", [])), Decimal("0.00"))),
            "net_disbursal": fees["net_disbursal"], "policy_fee_snapshot": fees})
        pending = request_change(module="los", entity="disbursement", entity_id=record["id"],
            operation="APPROVE_DISBURSEMENT", maker_id=user, maker_name=f"Employee {user}", maker_role="DISBURSEMENT",
            branch_id=branch, old_value={"stage": record["stage"], "status": record["status"]},
            new_value={"amount": str(expected_payout), "reference": data.reference.strip(),
                "gross_sanctioned_amount": str(sanctioned_amount), "fee_lines": fees.get("charges", []),
                "total_fees": fees.get("total_fees", fees.get("total_charges")),
                "total_gst": payload["total_gst"], "net_disbursal": fees["net_disbursal"]},
            request_data={"branch_id": branch, "application_number": number, "payload": payload, "remarks": remarks},
            approval_url=f"/api/branches/{branch}/cases/{number}/workflow-action?action=disburse",
            reason=remarks)
        return {"status": "PENDING_APPROVAL", "approval_request_id": pending["id"]}

    if action == "qc_complete":
        if record["stage"] != "QC" or record["status"] != "Pending QC":
            raise HTTPException(409, "Application is not awaiting pre-disbursement QC")
        if not {"agreement", "kfs", "consent"}.issubset(set(verified_documents)):
            raise HTTPException(409, "Agreement, KFS and consent documents must be verified before QC")
        qc = saved_sections.get("qc")
        if not qc or qc["completion_status"] != "COMPLETE":
            raise HTTPException(409, "Complete the QC checklist before passing the application")
        move_case(record, user, "QC", "Pending QC", "Disbursal", workflow_substage("Disbursal"),
                  "Ready for Disbursement", remarks)
        return {"stage": "Disbursal", "status": "Ready for Disbursement"}

    if record["stage"] != "QC" or record["status"] != "Pending QC":
        raise HTTPException(409, "Only a case awaiting QC can be returned for rework")
    if not data.failed_postops_step:
        raise HTTPException(422, "Select the Post-Ops step that failed QC")
    workflow_master = table("los", "workflow_master")
    with database("los").connect() as connection:
        workflow_config = connection.execute(select(workflow_master.c.configuration).where(workflow_master.c.id == 1)).scalar_one()
    product_flow = (workflow_config.get("products") or {}).get(record["product_code"], {})
    postops = next((stage for stage in product_flow.get("stages", []) if stage.get("code") == "Post-Ops"), {})
    allowed_steps = {item.get("label") for item in postops.get("steps", [])}
    if data.failed_postops_step not in allowed_steps:
        raise HTTPException(422, "Selected rework target is not a configured Post-Ops step for this product")
    move_case(record, user, "QC", "Pending QC", "Post-Ops", data.failed_postops_step,
              "Rework Required", remarks)
    return {"stage": "Post-Ops", "status": "Rework Required"}


def _approve_disbursement(change, checker_id, reason):
    if change.get("entity") == "sanction_fee_breakup":
        data = change["request_data"]
        branch, number = int(data["branch_id"]), data["application_number"]
        record = case_detail(branch, number, checker_id)
        fields = dict(record.get("product_fields") or {})
        if not fields.get("sanction_fee_breakup"):
            raise ValueError("Accepted sanction fee breakup is unavailable")
        fee_input = data["fee_input"]
        updated_breakup = calculate_fee_breakup(fee_input)
        requirements = table("los", "loan_requirement")
        with database("los").begin() as connection:
            current = connection.execute(select(requirements.c.product_fields).where(
                requirements.c.application_id == record["id"]).with_for_update()).scalar_one() or {}
            if current.get("sanction_fee_breakup") != fields["sanction_fee_breakup"]:
                raise ValueError("Sanction fee breakup changed while approval was pending")
            current.update({"sanction_fee_breakup": updated_breakup,
                "sanction_fee_breakup_locked_at": datetime.now(timezone.utc).isoformat(),
                "sanction_fee_breakup_changed_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
                "sanction_fee_breakup_kfs_reissue_required": True})
            connection.execute(requirements.update().where(requirements.c.application_id == record["id"]).values(product_fields=current))
        return
    data = change["request_data"]
    branch, number = int(data["branch_id"]), data["application_number"]
    record = case_detail(branch, number, checker_id)
    _require_legacy_post_sanction(record)
    if record["stage"] != "Disbursal" or record["status"] != "Ready for Disbursement":
        raise ValueError("Application is no longer ready for disbursement")
    sections = table("los", "application_sections")
    with database("los").connect() as connection:
        current = connection.execute(select(sections).where(sections.c.application_id == record["id"],
            sections.c.section_code == "disbursement")).mappings().one_or_none()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    payload = dict(data["payload"])
    payload["approved_by"] = checker_id
    payload["approved_at"] = now.isoformat()
    def save_disbursement(connection):
        values = {"payload": payload, "completion_status": "COMPLETE", "updated_by": checker_id, "updated_at": now}
        if current:
            connection.execute(sections.update().where(sections.c.id == current["id"]).values(**values))
        else:
            connection.execute(sections.insert().values(application_id=record["id"], section_code="disbursement", **values))
    move_case(record, checker_id, "Disbursal", "Ready for Disbursement", "Disbursal", "Payout (UTR)",
              "Completed", reason or data["remarks"], write_extra=save_disbursement)
    fee_breakup = payload["policy_fee_snapshot"]
    total_gst = sum((Decimal(str(item.get("gst", 0))) for item in fee_breakup.get("charges", [])), Decimal("0.00"))
    event_bus.publish(ACCOUNTS_DISBURSEMENT_POSTED, ACCOUNTS_DISBURSEMENT_POSTED_VERSION, AccountsDisbursementPostedV1(
        application_id=record["id"], application_number=number, branch_id=branch,
        gross_sanctioned_amount=str(payload["gross_sanctioned_amount"]),
        fee_lines=fee_breakup.get("charges", []), total_fees=str(fee_breakup.get("total_fees", fee_breakup.get("total_charges"))),
        total_gst=str(total_gst), net_disbursal=str(fee_breakup["net_disbursal"]),
        utr=str(payload["reference"]), occurred_at=datetime.now(timezone.utc).isoformat(),
    ))
    event_bus.publish(LMS_BOARDING_REQUESTED, LMS_BOARDING_REQUESTED_VERSION, LmsBoardingRequestedV1(
        application_id=record["id"], application_number=number, branch_id=branch,
        product_code=record["product_code"], sub_product_code=record.get("sub_product_code") or "STANDARD",
        disbursed_amount=str(data["payload"]["amount"]), utr=str(data["payload"]["reference"]),
        occurred_at=datetime.now(timezone.utc).isoformat(),
    ))


register_approval_handler("los", _approve_disbursement)

# Remaining compatibility routers are composed here until their module refactors.
from ayodhya.policy_master import create_policy_router
from ayodhya.product_masters import create_product_master_router

app.include_router(create_identity_router(database, table, password_hash))
app.include_router(create_policy_router(database, table, actor, identify))
app.include_router(create_product_master_router(database, table, actor, identify))
app.include_router(create_masters_router(actor))
app.include_router(create_notification_router(actor))
app.include_router(create_audit_router(actor))
app.include_router(create_policy_engine_router(actor))
app.include_router(create_application_stage_router(actor))
app.include_router(create_credit_workflow_router(actor))
app.include_router(create_allocation_router(actor))
app.include_router(create_post_sanction_router(actor))
app.include_router(create_documents_router(actor, identify, load_document_context))
app.include_router(create_insurance_router(actor, identify, load_document_context))
app.include_router(create_preops_router(actor, identify, los_branch_access, case_detail, move_case, workflow_substage))
app.include_router(create_integration_adapter_router(actor, identify))

app.include_router(create_stage_move_router(actor, case_detail, evaluate_case_readiness))
