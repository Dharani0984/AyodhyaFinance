import hashlib
import asyncio
import json
import logging
import os
import secrets
import re
import uuid
import traceback as traceback_module
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.shared.db import database, table
from app.shared.api_errors import unhandled_error_detail
from app.shared.security import password_hash
from ayodhya.product_field_validation import validate_product_fields
from app.modules.los.services.rule_registry import (evaluate_application_rules,
    missing_required_fields, section_validation_rule)
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    BRANCH_CHANGED, BRANCH_CHANGED_VERSION, NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION,
    LMS_BOARDING_REQUESTED, LMS_BOARDING_REQUESTED_VERSION, LmsBoardingRequestedV1,
    ACCOUNTS_DISBURSEMENT_POSTED, ACCOUNTS_DISBURSEMENT_POSTED_VERSION, AccountsDisbursementPostedV1,
)
from app.modules.identity_org.public import (
    Actor, branch_access, branch_snapshot, create_router as create_identity_router, current_actor as actor, identify,
    employee_brief, register_approval_handlers, require_master_role, require_super_admin,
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
    reconcile_policy_snapshots, subscribe_snapshot_consumer,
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
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    try:
        response = await call_next(request)
        try:
            from app.modules.los.services.allocation_service import process_pending_stage_events
            await asyncio.to_thread(process_pending_stage_events)
        except Exception:
            logger.exception("Could not process committed allocation stage events request_id=%s", request_id)
        response.headers.setdefault("X-Request-ID", request_id)
        return response
    except Exception as exc:
        trace = traceback_module.format_exc()
        logger.error("Unhandled API request failure request_id=%s method=%s path=%s\n%s",
            request_id, request.method, request.url.path, trace)
        detail = unhandled_error_detail(request_id, request.url.path, exc, trace,
            os.getenv("ENVIRONMENT", "production"))
        response = JSONResponse(status_code=500, content={"detail": detail})
        response.headers["X-Request-ID"] = request_id
        return response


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
    with database("los").begin() as connection:
        product = connection.execute(select(products).where(
            products.c.id == version_id, products.c.published_at.is_(None)
        )).mappings().one_or_none()
        if product is None:
            raise HTTPException(404, "Unpublished product draft not found")
        if product["created_by"] is not None and product["created_by"] == user:
            raise HTTPException(409, "Maker and checker must be different employees")
        validate_product_configuration(product["configuration"], publish=True)
        if any(product[key] is None for key in ("category", "rate_min_pa", "rate_max_pa", "amount_min", "amount_max", "repayment_type")):
            raise HTTPException(422, "Complete the product master before approval")
        charge_map, charges = table("los", "product_charge_mappings"), table("los", "charge_versions")
        document_map, documents = table("los", "product_document_mappings"), table("los", "document_checklist_versions")
        mapped_charges = connection.execute(select(charges.c.name, charges.c.status).select_from(
            charge_map.join(charges, charges.c.id == charge_map.c.charge_version_id)
        ).where(charge_map.c.product_version_id == version_id, charge_map.c.is_applicable.is_(True))).mappings().all()
        mapped_documents = connection.execute(select(documents.c.name, documents.c.status).select_from(
            document_map.join(documents, documents.c.id == document_map.c.document_version_id)
        ).where(document_map.c.product_version_id == version_id)).mappings().all()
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
            documents.c.application_id == application_id, documents.c.review_status == "VERIFIED"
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
            documents.c.review_status != "REJECTED")).scalars().all())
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
            customers.c.id, customers.c.full_name, customers.c.mobile, customers.c.email, customers.c.customer_type
        ).where(customers.c.id.in_(customer_ids))).mappings().all()
    profiles = {row["id"]: row for row in customer_rows}
    return [dict(row) | {
        "customer_name": profiles.get(row["customer_id"], {}).get("full_name", "—"),
        "customer_mobile": profiles.get(row["customer_id"], {}).get("mobile"),
        "customer_email": profiles.get(row["customer_id"], {}).get("email"),
        "customer_type": profiles.get(row["customer_id"], {}).get("customer_type", "INDIVIDUAL"),
    } for row in rows]


@app.get("/api/branches/{branch}/cases")
def list_cases(branch: int, user: Actor):
    branch_access(user, branch)
    query, cases = case_query()
    loan_numbers = table("los", "loan_numbers")
    with database("los").connect() as connection:
        rows = connection.execute(query.where(cases.c.branch_id == branch).order_by(cases.c.id.desc())).mappings().all()
        numbers = connection.execute(select(loan_numbers.c.application_id, loan_numbers.c.loan_number,
            loan_numbers.c.status).where(loan_numbers.c.branch_id == branch)).mappings().all()
    by_application = {row["application_id"]: row for row in numbers}
    return [dict(row) | {"loan_number": by_application.get(row["id"], {}).get("loan_number"),
        "loan_number_status": by_application.get(row["id"], {}).get("status")}
        for row in include_customer_names(rows)]


@app.get("/api/branches/{branch}/cases/{number}/eligibility")
def case_eligibility(branch: int, number: str, user: Actor):
    branch_access(user, branch)
    query, cases = case_query()
    with database("los").connect() as connection:
        row = connection.execute(query.where(
            cases.c.branch_id == branch, cases.c.application_number == number
        )).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Application not found")
    record = include_customer_names([row])[0]
    branch_record = branch_snapshot(user, branch)
    try:
        product_record = get_application_product(record["product_code"], record["sub_product_code"])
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


def include_customer_names(rows):
    if not rows:
        return rows
    customers = table("customer", "customers")
    customer_ids = {row["customer_id"] for row in rows}
    with database("customer").connect() as connection:
        customer_rows = connection.execute(select(
            customers.c.id, customers.c.full_name, customers.c.mobile, customers.c.email, customers.c.customer_type
        ).where(customers.c.id.in_(customer_ids))).mappings().all()
    profiles = {row["id"]: row for row in customer_rows}
    return [dict(row) | {
        "customer_name": profiles.get(row["customer_id"], {}).get("full_name", "—"),
        "customer_mobile": profiles.get(row["customer_id"], {}).get("mobile"),
        "customer_email": profiles.get(row["customer_id"], {}).get("email"),
        "customer_type": profiles.get(row["customer_id"], {}).get("customer_type", "INDIVIDUAL"),
    } for row in rows]


@app.get("/api/branches/{branch}/cases")
def list_cases(branch: int, user: Actor):
    branch_access(user, branch)
    query, cases = case_query()
    loan_numbers = table("los", "loan_numbers")
    with database("los").connect() as connection:
        rows = connection.execute(query.where(cases.c.branch_id == branch).order_by(cases.c.id.desc())).mappings().all()
        numbers = connection.execute(select(loan_numbers.c.application_id, loan_numbers.c.loan_number,
            loan_numbers.c.status).where(loan_numbers.c.branch_id == branch)).mappings().all()
    by_application = {row["application_id"]: row for row in numbers}
    return [dict(row) | {"loan_number": by_application.get(row["id"], {}).get("loan_number"),
        "loan_number_status": by_application.get(row["id"], {}).get("status")}
        for row in include_customer_names(rows)]


@app.get("/api/branches/{branch}/cases/{number}")
def case_detail(branch: int, number: str, user: Actor):
    branch_access(user, branch)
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
        loan_number_row = connection.execute(select(loan_numbers.c.loan_number, loan_numbers.c.status).where(
            loan_numbers.c.application_id == row["id"…20957 tokens truncated…ranch application intake", "Employee captures borrower, loan request, branch, source employee and visit location in one application.", "IN_PROGRESS", True),
    ("los_product_configuration", "LOS", "Make LOS fields product-configurable", "Published product versions control the forms, required fields, validations and document checklist.", "IN_PROGRESS", True),
    ("los_psr_documents", "LOS", "Complete PSR visits, photos and document review", "Business, residence and address visits save data, location, images, reviewer status and history by sub-stage.", "IN_PROGRESS", True),
    ("los_kyc_workflow", "LOS", "Complete KYC and document scrutiny", "Required identity, address, property and business documents have configurable checks, rejection reasons and resubmission history.", "PENDING", True),
    ("los_queries_deviations", "LOS", "Complete query and deviation approvals", "Queries route to authorized roles; deviations capture justification, policy reference, decision and audit history.", "IN_PROGRESS", True),
    ("los_cibil_api", "Integrations", "Connect and validate CIBIL provider API", "Provider contract, credentials, consent, retries, error handling, report storage and reconciliation are approved and tested.", "PENDING", True),
    ("los_bank_summary_api", "Integrations", "Connect and validate bank account summary API", "Provider contract, credentials, statement ingestion, analysis output, retries and result audit are tested.", "PENDING", True),
    ("los_sanction_kfs", "LOS", "Complete sanction order, KFS and customer consent", "Approved terms generate correct sanction documents and KFS; consent is captured and retained for each product.", "IN_PROGRESS", True),
    ("los_esign", "Integrations", "Connect and test eSign provider", "Signing initiation, callback validation, retries, signed document retrieval and audit trail pass UAT.", "PENDING", True),
    ("los_disbursement_controls", "LOS", "Complete disbursement maker-checker and QC", "Only approved cases disburse; limits, beneficiary verification, transaction evidence, QC and rework are enforced.", "IN_PROGRESS", True),
    ("los_idfc_export", "Integrations", "Verify IDFC disbursement export", "Approved applications generate the agreed Excel output and sample files reconcile with IDFC requirements.", "PENDING", True),
    ("product_lap", "Products", "Approve and configure LAP", "LAP sub-products, policy thresholds, documents, pricing and sample applications are business-approved.", "IN_PROGRESS", True),
    ("product_micro_lap", "Products", "Approve and configure Micro LAP", "Micro LAP eligibility, policy limits, forms, documents and UAT cases are approved.", "PENDING", True),
    ("product_business_loan", "Products", "Approve and configure Business Loan", "Business Loan eligibility, policy limits, forms, documents and UAT cases are approved.", "PENDING", True),
    ("product_personal_loan", "Products", "Approve and configure Personal Loan", "Personal Loan eligibility, policy limits, forms, documents and UAT cases are approved.", "PENDING", True),
    ("product_secured_od", "Products", "Approve and configure Secured OD Bullet Scheme", "Bullet period, security, renewal, interest, repayment and documents are approved and tested.", "PENDING", True),
    ("product_remaining", "Products", "Add remaining approved products", "Business confirms no required product is missing and each product is configured from its approved policy version.", "PENDING", True),
    ("lms_account_creation", "LMS", "Create LMS loan accounts from sanctioned cases", "Only approved and eligible disbursement cases create one linked LMS account with validated terms.", "PENDING", True),
    ("lms_repayment_schedule", "LMS", "Generate repayment schedules", "Principal, interest, due dates, frequency, bullet structures and rounding reconcile to approved terms.", "PENDING", True),
    ("lms_apr_kfs", "LMS", "Verify APR, amortization and KFS calculations", "Representative products and edge cases reconcile with approved formulas and signed-off examples.", "PENDING", True),
    ("lms_collections", "LMS", "Complete collections and payment allocation", "Receipts, payment references, partial payments, reversals and allocation rules are tested end to end.", "PENDING", True),
    ("lms_nach", "Integrations", "Connect and test eNACH through Easebuzz", "Mandate creation, customer authorization, callbacks, retries, cancellations and reconciliation pass UAT.", "PENDING", True),
    ("lms_dpd_npa", "LMS", "Implement DPD, overdue and NPA tracking", "Rules are approved; daily calculations, back-dated receipts and corrections reconcile.", "PENDING", True),
    ("lms_foreclosure", "LMS", "Complete part-payment, foreclosure and closure", "Charges, approvals, payoff quote, receipt, account closure and NOC are verified.", "PENDING", True),
    ("lms_customer_statements", "LMS", "Complete loan statements and customer servicing", "Statements, balance certificates, due notices and service requests use verified account data.", "PENDING", True),
    ("accounts_chart", "Accounts", "Approve chart of accounts and branch mappings", "Finance approves GL accounts, branch dimensions, product mappings and accounting periods.", "PENDING", True),
    ("accounts_disbursement_posting", "Accounts", "Post disbursements to the general ledger", "Maker-checker-approved disbursements create balanced, traceable accounting entries.", "PENDING", True),
    ("accounts_repayments", "Accounts", "Post collections, fees, interest and taxes", "LMS transactions produce balanced accounting entries with approved fee and tax treatment.", "PENDING", True),
    ("accounts_reconciliation", "Accounts", "Complete bank and GL reconciliation", "Bank statements reconcile to disbursements and collections; exceptions are assigned and resolved.", "PENDING", True),
    ("accounts_reports", "Accounts", "Complete finance reports and period close", "Trial balance, GL, product/branch reports and period-close controls reconcile to source transactions.", "PENDING", True),
    ("integration_disbursement", "Integrations", "Connect disbursement bank/payment integration", "Bank/API contract, idempotency, approvals, callbacks, reversals and reconciliation pass controlled UAT.", "PENDING", True),
    ("integration_notifications", "Integrations", "Configure SMS, email and customer notifications", "Templates, consent, delivery status, retries and provider failure handling are verified.", "PENDING", False),
    ("security_secrets", "Security & Operations", "Secure third-party credentials and environment settings", "Credentials are stored in approved secrets storage, excluded from source control and rotated safely.", "PENDING", True),
    ("security_audit", "Security & Operations", "Complete security, audit and privacy review", "Access, sensitive data handling, audit events, session controls and retention are reviewed and approved.", "PENDING", True),
    ("ops_backup_restore", "Security & Operations", "Prove database backup and restore", "Automated backups run and a restore drill verifies recovery time and data integrity.", "PENDING", True),
    ("ops_monitoring", "Security & Operations", "Set up production logs, alerts and monitoring", "Application, database, integration and disbursement failures alert the assigned support team.", "PENDING", True),
    ("uat_workflow", "UAT & Go-live", "Complete role-wise end-to-end UAT", "Sales through QC, LMS account creation and Accounts posting pass with signed business results.", "PENDING", True),
    ("uat_products", "UAT & Go-live", "Complete UAT for every approved product", "Each product passes positive, negative, deviation, sanction, document and repayment scenarios.", "PENDING", True),
    ("uat_reconciliation", "UAT & Go-live", "Reconcile disbursement and accounting test transactions", "Test bank references, loan balances, schedules and GL entries reconcile with finance sign-off.", "PENDING", True),
    ("go_live_approval", "UAT & Go-live", "Obtain production readiness sign-off", "Business, Finance, Operations, Security and IT approve the release and rollback plan.", "PENDING", True),
    ("go_live_production", "UAT & Go-live", "Deploy and monitor controlled production launch", "Production migration, smoke checks, first-case monitoring and support ownership are complete.", "PENDING", True),
]

SEED_COUNTS = {"created": 0, "updated": 0, "skipped": 0}

DEMO_CREDIT_DEVIATION_TYPES = ("BUREAU", "EMPLOYMENT", "FOIR")
DEMO_CREDIT_DEVIATION_REASONS = (
    ("INCOME_STABILITY", "Income stability supported by verified records"),
    ("EMPLOYMENT_STABILITY", "Employment stability supported by verified records"),
    ("STRONG_REPAYMENT_HISTORY", "Repayment history supports review"),
    ("BANKING_STRENGTH", "Banking activity supports review"),
    ("DOCUMENTED_EXCEPTION", "Documented exception with supporting evidence"),
)


def seed_credit_dropdown_data(masters_connection, los_connection, reason_rows, policy_rows, created_at):
    """Add safe local Credit dropdown choices without approving policy routing."""
    for code, label in DEMO_CREDIT_DEVIATION_REASONS:
        existing = masters_connection.execute(select(reason_rows.c.id).where(
            reason_rows.c.code == code, reason_rows.c.reason_type == "DEVIATION",
            reason_rows.c.stage == "Credit", reason_rows.c.deleted_at.is_(None)).limit(1)).first()
        if existing:
            SEED_COUNTS["skipped"] += 1
            continue
        masters_connection.execute(reason_rows.insert().values(code=code, reason_type="DEVIATION", text=label,
            stage="Credit", status="ACTIVE", needs_review=False, created_by=None, updated_by=None,
            created_at=created_at, updated_at=created_at))
        SEED_COUNTS["created"] += 1

    existing_values = los_connection.execute(select(policy_rows.c.policy_value).where(
        policy_rows.c.product_code == "PERSONAL_EMPLOYEE",
        policy_rows.c.policy_key == "credit_deviation_approval_matrix",
        policy_rows.c.status.in_(("DRAFT_PENDING_APPROVAL", "PENDING_APPROVAL", "APPROVED"))
    ).order_by(policy_rows.c.version.desc())).scalars().all()
    from app.modules.los.services.credit_rules import credit_case_deviation_data
    configured_types = {kind for value in existing_values for kind in credit_case_deviation_data([], value)[1]}
    missing_types = sorted(set(DEMO_CREDIT_DEVIATION_TYPES) - configured_types)
    if not missing_types:
        SEED_COUNTS["skipped"] += 1
        return

    version = (los_connection.scalar(select(func.max(policy_rows.c.version)).where(
        policy_rows.c.product_code == "PERSONAL_EMPLOYEE",
        policy_rows.c.policy_key == "credit_deviation_approval_matrix")) or 0) + 1
    draft_matrix = {"rules": [
        {"deviation_type": kind, "max_amount": 300000, "max_count": 3, "role": "CREDIT_MANAGER"}
        for kind in missing_types
    ] + [
        {"deviation_type": kind, "max_amount": 1000000, "max_count": 5, "role": "REGIONAL_CREDIT"}
        for kind in missing_types
    ] + [
        {"deviation_type": kind, "max_amount": None, "max_count": 10, "role": "CHIEF_CREDIT_OFFICER"}
        for kind in missing_types
    ]}
    los_connection.execute(policy_rows.insert().values(product_code="PERSONAL_EMPLOYEE",
        policy_key="credit_deviation_approval_matrix", version=version,
        policy_value=draft_matrix, description="Development sample deviation routing options",
        status="DRAFT_PENDING_APPROVAL", effective_from=date.today(), effective_to=None,
        change_reason="Development/test dropdown sample; business approval required before use",
        created_by=None, approved_by=None, created_at=created_at, approved_at=None))
    SEED_COUNTS["created"] += 1


def deterministic_employee_contact(employee_code, salt=0):
    """Return stable, reserved example contact data for a seeded employee."""
    normalized = str(employee_code).strip().lower()
    digest = hashlib.sha256(f"{normalized}:{salt}".encode("utf-8")).hexdigest()
    # 7xxx dummy numbers are reserved for local demo identities by this seed.
    mobile = f"+91{7_000_000_000 + int(digest[:12], 16) % 1_000_000_000:010d}"
    email = f"{normalized}@seed.invalid"
    return email, mobile


def _employee_by(connection, users, field, value):
    return connection.execute(select(users).where(getattr(users.c, field) == value)).mappings().one_or_none()


def _unique_dummy_mobile(connection, users, employee_code, exclude_id=None):
    for salt in range(1000):
        _, candidate = deterministic_employee_contact(f"{employee_code}-relocated", salt)
        query = select(users.c.id).where(users.c.mobile == candidate)
        if exclude_id is not None:
            query = query.where(users.c.id != exclude_id)
        if connection.execute(query).scalar_one_or_none() is None:
            return candidate
    raise RuntimeError(f"Could not allocate a unique demo mobile for {employee_code}")


def find_or_add_employee(connection, users, employee_code, full_name, password, hash_password):
    """Reconcile seeded identities without deleting or overwriting real users."""
    global SEED_COUNTS
    wanted_email, wanted_mobile = deterministic_employee_contact(employee_code)
    row = _employee_by(connection, users, "employee_code", employee_code)
    if row is None:
        row = _employee_by(connection, users, "email", wanted_email)
    if row is None:
        row = _employee_by(connection, users, "mobile", wanted_mobile)
        if row is not None and row.get("employee_code") not in (None, "", employee_code):
            moved_to = _unique_dummy_mobile(connection, users, row.get("employee_code") or f"legacy-{row['id']}", row["id"])
            connection.execute(users.update().where(users.c.id == row["id"]).values(mobile=moved_to))
            SEED_COUNTS["updated"] += 1
            row = None

    # An old seed may already own the deterministic number under a different
    # employee code. Preserve that account and move only its synthetic number.
    owner = _employee_by(connection, users, "mobile", wanted_mobile)
    if owner is not None and (row is None or owner["id"] != row["id"]):
        moved_to = _unique_dummy_mobile(connection, users, owner.get("employee_code") or f"legacy-{owner['id']}", owner["id"])
        connection.execute(users.update().where(users.c.id == owner["id"]).values(mobile=moved_to))
        SEED_COUNTS["updated"] += 1

    wanted = {"employee_code": employee_code, "email": wanted_email, "mobile": wanted_mobile,
              "full_name": full_name, "status": "active"}
    if row is None:
        values = {**wanted, "password_hash": hash_password(password)}
        result = connection.execute(users.insert().values(**values))
        identity = dict(zip((column.name for column in users.primary_key), result.inserted_primary_key))
        row = connection.execute(select(users).filter_by(**identity)).mappings().one()
        SEED_COUNTS["created"] += 1
        return row

    changes = {key: value for key, value in wanted.items() if row.get(key) != value}
    if os.environ.get("RESET_DEMO_PASSWORDS") == "1":
        changes["password_hash"] = hash_password(password)
    if changes:
        connection.execute(users.update().where(users.c.id == row["id"]).values(**changes))
        SEED_COUNTS["updated"] += 1
        return connection.execute(select(users).where(users.c.id == row["id"])).mappings().one()
    SEED_COUNTS["skipped"] += 1
    return row


def find_or_add(connection, target, keys, **values):
    """Reuse rows by natural key and leave existing data intact."""
    query = select(target).filter_by(**{name: values[name] for name in keys})
    row = connection.execute(query).mappings().one_or_none()
    if row is None:
        result = connection.execute(target.insert().values(**values))
        identity = dict(zip((column.name for column in target.primary_key), result.inserted_primary_key))
        row = connection.execute(select(target).filter_by(**identity)).mappings().one()
        SEED_COUNTS["created"] += 1
    else:
        SEED_COUNTS["skipped"] += 1
    return row


def _reconcile_seeded_preops_completion_states(connection, cases, now):
    """Keep dev/test demo completion labels consistent with the canonical rule registry."""
    from app.shared.rule_registry import evaluate_preops_readiness, incomplete_seeded_preops_completions
    from app.shared.db import table

    requirements = table("los", "loan_requirement")
    products = table("los", "product_versions")
    states = table("los", "preops_case_state")
    documents = table("los", "application_documents")
    queries = table("los", "application_queries")
    seeded = connection.execute(select(cases.c.id, requirements.c.product_version_id,
        states.c.completed_steps, states.c.step_state, states.c.kyc_consent,
        states.c.kyc_results, states.c.screening, products.c.product_code,
        products.c.sub_product_code).select_from(
            cases.join(requirements, requirements.c.application_id == cases.c.id)
            .join(products, products.c.id == requirements.c.product_version_id)
            .join(states, states.c.application_id == cases.c.id)
        ).where(cases.c.application_number.like("APP-%DEMO%"))).mappings().all()
    from app.modules.product_policy.public import get_application_product
    for row in seeded:
        completed = list(row["completed_steps"] or [])
        if not completed:
            continue
        product = get_application_product(row["product_code"], row["sub_product_code"] or "STANDARD")
        configuration = product.get("configuration") or {}
        checklist = product.get("document_checklist") or []
        required = set(configuration.get("required_documents") or [])
        required.update(item.get("document_code") or item.get("code") for item in checklist if item.get("mandatory"))
        accepted = connection.execute(select(documents.c.category).where(
            documents.c.application_id == row["id"], documents.c.review_status == "VERIFIED")).scalars().all()
        open_queries = connection.scalar(select(func.count()).select_from(queries).where(
            queries.c.application_id == row["id"], queries.c.status.in_(("OPEN", "RESPONDED", "REOPENED")))) or 0
        screening = dict(row["screening"] or {})
        screening["negative_list_enabled"] = configuration.get("negative_list_enabled", True)
        context = {"required_documents": sorted(required - {None}), "accepted_documents": accepted,
            "consent_recorded": bool((row["kyc_consent"] or {}).get("consented_at")),
            "kyc_results": row["kyc_results"] or {}, "screening": screening,
            "open_query_count": int(open_queries)}
        readiness = {step: evaluate_preops_readiness(step, context) for step in completed}
        invalid = incomplete_seeded_preops_completions(completed, readiness)
        if invalid:
            step_state = dict(row["step_state"] or {})
            for step in invalid:
                step_state[step] = "Needs Redo"
            connection.execute(states.update().where(states.c.application_id == row["id"]).values(
                step_state=step_state, updated_at=now))
            print(f"Seed consistency: {row['id']} · marked incomplete Pre-Ops steps Needs Redo: {', '.join(invalid)}")


def _seed_all():
    from .api import database, password_hash, table
    from app.modules.los.api.credit_workflow import _minimal_pdf
    from app.modules.identity_org.events.branch_events import BRANCH_CHANGED, BRANCH_CHANGED_VERSION
    from app.shared.events.bus import event_bus
    from app.shared.events.contracts import BranchChangedV1

    environment = os.environ.get("ENVIRONMENT", "development").strip().lower()
    if environment not in {"dev", "development", "test", "testing"}:
        raise RuntimeError("Synthetic demo users and cases may only be seeded in development or test environments")
    password = os.environ["DEMO_EMPLOYEE_PASSWORD"]
    if len(password) < 12:
        raise ValueError("Choose a development password with at least 12 characters")
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    reason_rows = table("masters", "reason_codes")
    policy_rows = table("los", "policy_master")
    # The matrix is only a DRAFT; decision APIs continue to require an approved version.
    with database("masters").begin() as masters_db, database("los").begin() as los_db:
        seed_credit_dropdown_data(masters_db, los_db, reason_rows, policy_rows, now)

    employees = {}
    with database("identity").begin() as db:
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        branches = table("identity", "branches")
        branch_rows = (
            (1, "BR001", "Branch 1"),
            (2, "BR002", "Branch 2"),
            (3, "NLR", "Nellore"),
            (4, "TPT", "Tirupati"),
            (5, "HYD", "Hyderabad"),
            (6, "RJM", "Rajamahendravaram"),
            (7, "KKD", "Kakinada"),
            (8, "VJA", "Vijayawada"),
        )
        for branch_id, branch_code, branch_name in branch_rows:
            find_or_add(db, branches, ("id",), id=branch_id, branch_code=branch_code, name=branch_name,
                        status="active", created_at=now, updated_at=now)
        for code, role, branches in (
            ("SM001", "SM", (1,)),
            ("BM001", "BM", (1, 2)),
            ("CREDIT001", "CREDIT", (1, 2)),
            ("SANCTION001", "SANCTION", (1, 2)),
            ("PRESAN001", "PRESANCTION", (1, 2)),
            ("PREOPS001", "PREOPS", (1, 2)),
            ("POSTOPS001", "POSTOPS", (1, 2)),
            ("DISBURSEMENT001", "DISBURSEMENT", (1, 2)),
            ("QC001", "QC", (1, 2)),
            ("SM002", "SM", (2,)),
            ("SM003", "SM", (1,)),
            ("SUPER01", "SUPER_ADMIN", (1, 2)),
            ("POLICYMAKER01", "POLICY_MAKER", (1,)),
            ("POLICYAPPROVER01", "POLICY_APPROVER", (1,)),
        ):
            role_row = find_or_add(db, roles, ("code",), code=role)
            employee = find_or_add_employee(db, users, code,
                code.replace("0", " ").replace("1", "").title(), password, password_hash)
            employees[code] = (employee["id"], role_row["id"])
            for branch in branches:
                find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                            user_id=employee["id"], branch_id=branch, role_id=role_row["id"])
        # Credit-only test identities use the same local DEMO_EMPLOYEE_PASSWORD
        # as every other seeded account. They are guarded from production above.
        credit_test_users = (
            ("CREDITMGR001", "CREDIT_MANAGER", "Credit Manager"),
            ("CREDITMGR002", "CREDIT_MANAGER", "Credit Manager Two"),
            ("CREDITANALYST001", "CREDIT_ANALYST", "Credit Analyst One"),
            ("CREDITANALYST002", "CREDIT_ANALYST", "Credit Analyst Two"),
            ("CREDITANALYST003", "CREDIT_ANALYST", "Credit Analyst Three"),
            ("REGIONALCREDIT001", "REGIONAL_CREDIT", "Regional Credit Head"),
            ("REGIONALCREDIT002", "REGIONAL_CREDIT", "Regional Credit Head Two"),
            ("CCO001", "CHIEF_CREDIT_OFFICER", "Chief Credit Officer"),
        )
        credit_test_user_ids = {}
        for employee_code, role_code, full_name in credit_test_users:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=employee["id"], branch_id=1, role_id=role_row["id"])
            credit_test_user_ids[employee_code] = employee["id"]
        # Branch 1 operating team members are stable, dev/test-only identities.
        allocation_staff = (
            ("PREOPS002", "PREOPS", "Pre-Ops B"), ("PREOPS003", "PREOPS", "Pre-Ops C"),
            ("SANCTION002", "SANCTION", "Sanction Officer Two"), ("SANCTION003", "SANCTION", "Sanction Officer Three"),
            ("POSTOPS002", "POSTOPS", "Post-Ops Officer Two"), ("POSTOPS003", "POSTOPS", "Post-Ops Officer Three"),
            ("QC002", "QC", "QC Officer Two"),
        )
        for employee_code, role_code, full_name in allocation_staff:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            employees[employee_code] = (employee["id"], role_row["id"])
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=employee["id"], branch_id=1, role_id=role_row["id"])
        manager_role = find_or_add(db, roles, ("code",), code="CREDIT_MANAGER")
        super_admin = db.execute(select(users).where(users.c.employee_code == "SUPER01")).mappings().one_or_none()
        if super_admin:
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=super_admin["id"], branch_id=1, role_id=manager_role["id"])
        # Synthetic branch officers make the branch -> SM/BM selectors usable in development.
        branch_officers = (
            (3, "DEMO_SM_NLR", "Demo SM - Nellore", "SM"),
            (3, "DEMO_BM_NLR", "Demo BM - Nellore", "BM"),
            (4, "DEMO_SM_TPT", "Demo SM - Tirupati", "SM"),
            (4, "DEMO_BM_TPT", "Demo BM - Tirupati", "BM"),
            (5, "DEMO_SM_HYD", "Demo SM - Hyderabad", "SM"),
            (5, "DEMO_BM_HYD", "Demo BM - Hyderabad", "BM"),
            (6, "DEMO_SM_RJM", "Demo SM - Rajamahendravaram", "SM"),
            (6, "DEMO_BM_RJM", "Demo BM - Rajamahendravaram", "BM"),
            (7, "DEMO_SM_KKD", "Demo SM - Kakinada", "SM"),
            (7, "DEMO_BM_KKD", "Demo BM - Kakinada", "BM"),
            (8, "DEMO_SM_VJA", "Demo SM - Vijayawada", "SM"),
            (8, "DEMO_BM_VJA", "Demo BM - Vijayawada", "BM"),
        )
        for branch_id, employee_code, full_name, role_code in branch_officers:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            employees[employee_code] = (employee["id"], role_row["id"])
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                        user_id=employee["id"], branch_id=branch_id, role_id=role_row["id"])
        # Effective allocation masters. Upserts use natural identifiers to keep
        # repeated development/test seed runs stable.
        allocation_teams = table("identity", "allocation_teams")
        team_members = table("identity", "team_members")
        stage_maps = table("identity", "stage_team_map")
        team_specs = (
            ("SALES", "Sales", employees["BM001"][0]), ("PREOPS", "Pre-Ops Team", employees["PREOPS001"][0]),
            ("CREDIT", "Credit Team", credit_test_user_ids["CREDITMGR001"]),
            ("POSTOPS", "Post-Ops Team", employees["SANCTION001"][0]), ("QC", "QC Team", employees["QC001"][0]),
        )
        team_ids = {}
        for team_code, team_name, manager_id in team_specs:
            existing = db.execute(select(allocation_teams).where(allocation_teams.c.team_code == team_code,
                allocation_teams.c.scope_type == "BRANCH", allocation_teams.c.scope_id == 1,
                allocation_teams.c.status == "ACTIVE")).mappings().first()
            if existing:
                team_id = existing["id"]
            else:
                team_id = db.execute(allocation_teams.insert().values(team_code=team_code, name=team_name,
                    manager_user_id=manager_id, scope_type="BRANCH", scope_id=1,
                    effective_from=now.date(), status="ACTIVE")).inserted_primary_key[0]
                SEED_COUNTS["created"] += 1
            team_ids[team_code] = team_id
        member_specs = (
            ("SALES", ("SM001", "SM"), ("SM003", "SM"), ("BM001", "BM")),
            ("PREOPS", ("PREOPS001", "Pre-Ops A"), ("PREOPS002", "Pre-Ops B"), ("PREOPS003", "Pre-Ops C")),
            ("CREDIT", ("CREDITANALYST001", "Credit Analyst"), ("CREDITANALYST002", "Credit Analyst"),
                ("CREDITANALYST003", "Credit Analyst"), ("CREDITMGR001", "Credit Manager"),
                ("CREDITMGR002", "Credit Manager"), ("REGIONALCREDIT001", "Regional Credit Head"), ("CCO001", "Chief Credit Officer")),
            ("POSTOPS", ("SANCTION001", "Sanction Officer"), ("SANCTION002", "Sanction Officer"),
                ("SANCTION003", "Sanction Officer"), ("POSTOPS001", "Post-Ops Officer"),
                ("POSTOPS002", "Post-Ops Officer"), ("POSTOPS003", "Post-Ops Officer"),
                ("DISBURSEMENT001", "Disbursement Officer")),
            ("QC", ("QC001", "QC Officer"), ("QC002", "QC Officer")),
        )
        for team_code, *members in member_specs:
            for employee_code, level in members:
                user_id = credit_test_user_ids.get(employee_code) or employees[employee_code][0]
                exists = db.execute(select(team_members.c.id).where(team_members.c.team_id == team_ids[team_code],
                    team_members.c.user_id == user_id, team_members.c.effective_to.is_(None),
                    team_members.c.status == "ACTIVE")).scalar_one_or_none()
                if exists:
                    continue
                db.execute(team_members.insert().values(team_id=team_ids[team_code], user_id=user_id,
                    level=level, scope_type="BRANCH", scope_id=1, capacity_cap=20,
                    availability="ACTIVE", effective_from=now.date(), status="ACTIVE"))
                SEED_COUNTS["created"] += 1
        stage_specs = (
            ("Application", "SALES", False, 1.0, {}),
            ("Pre-Ops", "PREOPS", True, 1.0, {"eligible_levels": ["Pre-Ops A", "Pre-Ops B", "Pre-Ops C"]}),
            ("Credit", "CREDIT", True, 1.0, {"eligible_levels": ["Credit Analyst"], "separate_cam_maker": True, "separate_recommender": True}),
            ("Pre-Sanction", "CREDIT", True, 1.0, {"eligible_levels": ["Credit Manager", "Regional Credit Head", "Chief Credit Officer"], "separate_credit_approvers": True}),
            ("Sanction", "POSTOPS", True, 1.0, {"eligible_levels": ["Sanction Officer"], "separate_credit_approvers": True}),
            ("Post-Ops", "POSTOPS", True, 1.0, {"eligible_levels": ["Post-Ops Officer"], "separate_qc_maker": True}),
            ("Disbursal", "POSTOPS", True, 1.0, {"eligible_levels": ["Disbursement Officer"], "separate_credit_approvers": True}),
            ("QC", "QC", True, 1.0, {"eligible_levels": ["QC Officer"], "separate_postops_maker": True}),
        )
        for stage_code, team_code, auto_assign, weight, conflicts in stage_specs:
            exists = db.execute(select(stage_maps.c.id).where(stage_maps.c.stage_code == stage_code,
                stage_maps.c.team_id == team_ids[team_code], stage_maps.c.status == "ACTIVE",
                stage_maps.c.effective_to.is_(None))).scalar_one_or_none()
            if not exists:
                db.execute(stage_maps.insert().values(stage_code=stage_code, team_id=team_ids[team_code],
                    weight=weight, auto_assign=auto_assign, conflict_rules=conflicts,
                    effective_from=now.date(), status="ACTIVE"))
                SEED_COUNTS["created"] += 1
    with database("customer").begin() as db:
        customers = table("customer", "customers")
        customer_ids = [
            find_or_add(db, customers, ("customer_code",), customer_code=f"DEMO{index:03}",
                        full_name=name, mobile=f"+9190000000{index:02}",
                        email=f"demo{index}@example.test", customer_type="INDIVIDUAL", created_at=now)["id"]
            for index, name in enumerate(("Demo Customer", "Demo Retail Applicant", "Demo Business Applicant"), 1)
        ]
    # Seed snapshots are distributed through the same versioned branch event as
    # the live Identity API; the LOS module owns and updates its local reference.
    identity_branches = table("identity", "branches")
    with database("identity").connect() as db:
        branch_rows = db.execute(select(identity_branches)).mappings().all()
    for branch in branch_rows:
        event_bus.publish(BRANCH_CHANGED, BRANCH_CHANGED_VERSION, BranchChangedV1(
            branch_id=branch["id"], branch_code=branch["branch_code"], name=branch["name"], status=branch["status"],
        ))
    with database("los").begin() as db:
        products, cases, requirements, summary = (table("los", name) for name in (
            "product_versions", "application_details", "loan_requirement", "los_summary"
        ))
        checklist = table("los", "project_checklist")
        for position, (key, area, title, definition, status, blocking) in enumerate(PROJECT_CHECKLIST, 1):
            find_or_add(
                db, checklist, ("checklist_key",), checklist_key=key, area=area,
                title=title, definition_of_done=definition, status=status,
                is_blocking=blocking, sort_order=position, created_at=now,
            )
        # The migration seeds all approved-catalog placeholders, including the
        # two requested LAP variants. Demo applications must point at those
        # unpublished versions instead of creating a second published catalog.
        version_ids = {}
        for sub_product in ("STANDARD", "NORMAL", "SECURED_BULLET"):
            version_ids[("LAP_MORTGAGE", sub_product)] = db.execute(select(products.c.id).where(
                products.c.product_code == "LAP_MORTGAGE",
                products.c.sub_product_code == sub_product,
                products.c.version == 1,
            )).scalar_one()
        for index, (branch, creator, source, stage) in enumerate((
            (1, "SM001", "SM001", "Sales"),
            (1, "BM001", "SM001", "Pre-Ops"),
            (1, "SM001", "SM001", "Pre-Ops"),
            (2, "SM002", "SM002", "Sales"),
            (2, "BM001", "SM002", "Pre-Ops"),
        )):
            user_id, role_id = employees[creator]
            created = now - timedelta(days=index)
            record = find_or_add(db, cases, ("application_number",),
                                 application_number=f"APP-DEMO-{index + 1:03}",
                                 customer_id=customer_ids[index % len(customer_ids)], user_id=user_id,
                                 sourced_by_user_id=employees[source][0], branch_id=branch,
                                 role_id=role_id, created_at=created)
            find_or_add(db, requirements, ("application_id",), application_id=record["id"],
                        product_version_id=version_ids[("LAP_MORTGAGE", ("STANDARD", "NORMAL")[index % 2])],
                        requested_amount=200000 + index * 75000, tenure_months=24, product_fields={})
            sales = stage == "Sales"
            find_or_add(db, summary, ("application_id",), application_id=record["id"], stage=stage,
                        sub_stage="Application Entry" if sales else "Document Scrutiny",
                        status="Draft" if sales else "Submitted",
                        assignee_user_id=user_id if sales else employees["PREOPS001"][0],
                        stage_entered_at=created)
            if not sales and branch == 1:
                allocation_assignments = table("los", "allocation_assignments")
                already_allocated = db.execute(select(allocation_assignments.c.id).where(
                    allocation_assignments.c.application_id == record["id"],
                    allocation_assignments.c.stage_code == "Pre-Ops",
                    allocation_assignments.c.status == "OPEN")).scalar_one_or_none()
                if not already_allocated:
                    db.execute(allocation_assignments.insert().values(application_id=record["id"],
                        stage_code="Pre-Ops", team_id=team_ids["PREOPS"],
                        assigned_user_id=employees["PREOPS001"][0], assigned_at=created,
                        status="OPEN", assignment_kind="SEED", remarks="Uneven development demo load"))
        # Isolated Credit Appraisal demo case for the Credit Analyst login.
        # It is created once in dev/test and is never used to overwrite a live case.
        personal_version = db.execute(select(products.c.id).where(
            products.c.product_code == "PERSONAL_EMPLOYEE",
            products.c.sub_product_code == "STANDARD",
            products.c.version == 1)).scalar_one_or_none()
        if personal_version:
            credit_state = table("los", "credit_workflow_state")
            credit_assignments = table("los", "credit_assignments")
            application_sections = table("los", "application_sections")
            demo_number = "APP-CAM-DEMO-001"
            existing_demo = db.execute(select(cases.c.id).where(
                cases.c.application_number == demo_number)).scalar_one_or_none()
            if existing_demo is None:
                analyst_id = credit_test_user_ids["CREDITANALYST001"]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                demo = db.execute(cases.insert().values(application_number=demo_number,
                    customer_id=customer_ids[0], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                demo_id = demo.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=demo_id,
                    product_version_id=personal_version, requested_amount=300000,
                    tenure_months=24, purpose="Personal expenses", product_fields={}))
                db.execute(summary.insert().values(application_id=demo_id, stage="Credit",
                    sub_stage="CAM (Credit Appraisal Memo)", status="Assigned",
                    assignee_user_id=analyst_id, stage_entered_at=created))
                credit_state = table("los", "credit_workflow_state")
                db.execute(credit_state.insert().values(application_id=demo_id,
                    assigned_analyst_id=analyst_id, priority="NORMAL", tat_started_at=created,
                    tat_due_at=created + timedelta(hours=24), tat_paused_at=None, tat_breached=False,
                    step_state={"CAM (Credit Appraisal Memo)": "In Progress",
                        "Deviations": "Pending", "Recommendation": "Pending", "Credit Approval": "Pending"},
                    updated_at=created))
                credit_assignments = table("los", "credit_assignments")
                db.execute(credit_assignments.insert().values(application_id=demo_id,
                    analyst_id=analyst_id, assigned_by=credit_test_user_ids["CREDITMGR001"],
                    allocation_type="MANUAL", reason="Development CAM demo case",
                    workload_snapshot={"analyst_id": analyst_id, "branch_id": 1}, assigned_at=created))
                application_sections = table("los", "application_sections")
                demo_sections = {
                    "borrower": {"full_name": "Demo CAM Applicant", "date_of_birth": "1992-08-15",
                        "residential_address": "Branch 1, Demo Residence"},
                    "employment_income": {"employer_name": "Demo Employer Pvt Ltd", "employer_type": "Salaried",
                        "employment_type": "Salaried", "employment_months": 36, "gross_salary": 60000,
                        "net_salary": 52000, "other_income": 0, "existing_emis": 5000,
                        "salary_bank_name": "Demo Bank"},
                    "bureau": {"summary": {"score": 745, "active_loans": [], "dpd": [],
                        "enquiries": [], "written_off": False, "settled": False}},
                }
                for section_code, payload in demo_sections.items():
                    db.execute(application_sections.insert().values(application_id=demo_id,
                        section_code=section_code, payload=payload, completion_status="COMPLETE",
                        updated_by=creator_id, updated_at=created))
            foir_demo_number = "APP-CAM-DEMO-FOIR-001"
            existing_foir_demo = db.execute(select(cases.c.id).where(
                cases.c.application_number == foir_demo_number)).scalar_one_or_none()
            if existing_foir_demo is None:
                analyst_id = credit_test_user_ids["CREDITANALYST001"]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                foir_demo = db.execute(cases.insert().values(application_number=foir_demo_number,
                    customer_id=customer_ids[0], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                foir_demo_id = foir_demo.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=foir_demo_id,
                    product_version_id=personal_version, requested_amount=300000,
                    tenure_months=24, purpose="Development CAM FOIR test", product_fields={}))
                db.execute(summary.insert().values(application_id=foir_demo_id, stage="Credit",
                    sub_stage="CAM (Credit Appraisal Memo)", status="Assigned",
                    assignee_user_id=analyst_id, stage_entered_at=created))
                db.execute(credit_state.insert().values(application_id=foir_demo_id,
                    assigned_analyst_id=analyst_id, priority="NORMAL", tat_started_at=created,
                    tat_due_at=created + timedelta(hours=24), tat_paused_at=None, tat_breached=False,
                    step_state={"CAM (Credit Appraisal Memo)": "In Progress",
                        "Deviations": "Pending", "Recommendation": "Pending", "Credit Approval": "Pending"},
                    updated_at=created))
                db.execute(credit_assignments.insert().values(application_id=foir_demo_id,
                    analyst_id=analyst_id, assigned_by=credit_test_user_ids["CREDITMGR001"],
                    allocation_type="MANUAL", reason="Development CAM high FOIR demo case",
                    workload_snapshot={"analyst_id": analyst_id, "branch_id": 1}, assigned_at=created))
                foir_sections = {
                    "borrower": {"full_name": "Demo High FOIR Applicant", "date_of_birth": "1992-08-15",
                        "residential_address": "Branch 1, Demo Residence"},
                    "employment_income": {"employer_name": "Demo Employer Pvt Ltd", "employer_type": "Salaried",
                        "employment_type": "Salaried", "employment_months": 12, "gross_salary": 30000,
                        "net_salary": 28000, "other_income": 0, "existing_emis": 18000,
                        "salary_bank_name": "Demo Bank"},
                    "bureau": {"summary": {"score": 650, "active_loans": [], "dpd": [],
                        "enquiries": [], "written_off": False, "settled": False}},
                }
                for section_code, payload in foir_sections.items():
                    db.execute(application_sections.insert().values(application_id=foir_demo_id,
                        section_code=section_code, payload=payload, completion_status="COMPLETE",
                        updated_by=creator_id, updated_at=created))

            # One read-to-approve demo is seeded at each configured approval
            # level. These synthetic cases are development/test only and are
            # never used to overwrite a live application.
            approvals = table("los", "credit_approval_chain")
            demo_appraisals = table("los", "credit_appraisals")
            demo_decisions = table("los", "credit_decisions")
            approval_demos = (
                ("APP-CREDIT-APPROVAL-CM-001", 250000, ["CREDIT_MANAGER"]),
                ("APP-CREDIT-APPROVAL-REGIONAL-001", 250000, ["CREDIT_MANAGER", "REGIONAL_CREDIT"]),
                ("APP-CREDIT-APPROVAL-CCO-001", 250000, ["CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"]),
            )
            approval_chain_data = []
            for app_number, amount, roles_needed in approval_demos:
                already = db.execute(select(cases.c.id).where(cases.c.application_number == app_number)).scalar_one_or_none()
                if already is not None:
                    continue
                analyst_id = credit_test_user_ids["CREDITANALYST002"]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                result = db.execute(cases.insert().values(application_number=app_number,
                    customer_id=customer_ids[0], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                approval_id = result.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=approval_id,
                    product_version_id=personal_version, requested_amount=amount, tenure_months=24,
                    purpose="Development Credit Approval review", product_fields={}))
                db.execute(summary.insert().values(application_id=approval_id, stage="Credit",
                    sub_stage="Credit Approval", status="Awaiting Credit Approval",
                    assignee_user_id=analyst_id, stage_entered_at=created))
                db.execute(credit_state.insert().values(application_id=approval_id,
                    assigned_analyst_id=analyst_id, priority="NORMAL", tat_started_at=created,
                    tat_due_at=created + timedelta(hours=24), tat_paused_at=None, tat_breached=False,
                    step_state={"CAM (Credit Appraisal Memo)":"Pending",
                        "Deviations":"Pending","Recommendation":"Pending","Credit Approval":"In Progress"},
                    updated_at=created))
                db.execute(application_sections.insert().values(application_id=approval_id,
                    section_code="borrower", payload={"full_name":"Demo Credit Approval Applicant",
                        "date_of_birth":"1990-01-01","residential_address":"Branch 1, Demo Residence"},
                    completion_status="COMPLETE", updated_by=creator_id, updated_at=created))
                db.execute(application_sections.insert().values(application_id=approval_id,
                    section_code="employment_income", payload={"employer_name":"Demo Employer Pvt Ltd",
                        "employer_type":"Salaried","net_salary":70000,"existing_emis":5000},
                    completion_status="COMPLETE", updated_by=creator_id, updated_at=created))
                memo_pdf = _minimal_pdf(["Ayodhya Finance - Credit Appraisal Memo", app_number,
                    "Demo applicant", f"Recommended amount: INR {amount}", "Seeded approval-chain demonstration"])
                app_result = db.execute(demo_appraisals.insert().values(application_id=approval_id, version=1,
                    original_values={"monthly_salary":70000,"declared_obligations":5000},
                    assessed_values={"monthly_salary":70000,"declared_obligations":5000},
                    bank_analysis={"average_balance":50000,"salary_credit_count":6,"salary_credit_average":70000,"bounce_count":0,"emi_debits":5000},
                    bureau_summary={"score":750,"active_loan_count":0,"overdue_amount":0},
                    eligibility={"rules":[{"rule_code":"FOIR_MAX","actual_value":20,"threshold":50,"passed":True}],"policy_version":"DEMO"},
                    recommendation={"decision":"APPROVE","amount":str(amount),"tenure_months":24,"annual_rate_pct":"26"},
                    credit_memo={"risks":["Seeded demonstration case"],"mitigants":["Manual reviewer assessment"]},
                    comments=[],status="SUBMITTED",created_by=analyst_id,created_at=created,
                    memo_pdf=memo_pdf,memo_pdf_sha256=__import__("hashlib").sha256(memo_pdf).hexdigest()))
                appraisal_id = app_result.inserted_primary_key[0]
                if roles_needed[-1] != "CREDIT_MANAGER":
                    deviations_table = table("los", "credit_deviations")
                    db.execute(deviations_table.insert().values(application_id=approval_id,appraisal_id=appraisal_id,
                        rule_code="DEMO_AUTHORITY_ROUTE",deviation_type="DEMO",actual_value="Demo deviation",
                        policy_value="Review required",reason_code="DEMO_APPROVED",mitigant="Seeded approved deviation for approval chain demo",
                        approver_role=roles_needed[-1],status="APPROVED",maker_id=analyst_id,
                        checker_id=credit_test_user_ids["CREDITMGR001"],checker_comment="Development demo only",
                        created_at=created,updated_at=created))
                db.execute(demo_decisions.insert().values(application_id=approval_id, decision_type="RECOMMENDATION",
                    version=1, decision="APPROVE", payload={"remarks":"Seeded recommendation for approval flow","appraisal_id":appraisal_id},
                    status="APPROVED", maker_id=analyst_id, created_at=created))
                for level_index, role_code in enumerate(roles_needed, start=1):
                    status = "APPROVED" if level_index < len(roles_needed) else "PENDING"
                    decided_by = None
                    decided_at = None
                    decision = None
                    if status == "APPROVED":
                        decided_by = credit_test_user_ids["CREDITMGR001"] if role_code=="CREDIT_MANAGER" else credit_test_user_ids["REGIONALCREDIT001"]
                        decided_at = created - timedelta(hours=1)
                        decision = "APPROVE"
                    inserted_chain = db.execute(approvals.insert().values(application_id=approval_id,
                        chain_version=1,level_order=level_index,role_code=role_code,status=status,
                        assigned_to=None,started_at=created-timedelta(hours=2) if level_index>1 else created,
                        decided_by=decided_by,decided_at=decided_at,decision=decision,remarks="Seeded approval demo" if decision else None,
                        details={"required_role":roles_needed[-1],"amount_role":roles_needed[-1]}))
                    approval_chain_data.append({"id":inserted_chain.inserted_primary_key[0],"application_id":approval_id,
                        "role":role_code,"status":status})

            # A clean Pre-Ops practice case deliberately waits for consent at
            # KYC. It carries no completed KYC checks and belongs to PREOPS001.
            kyc_demo_number = "APP-PREOPS-KYC-DEMO-001"
            existing_kyc_demo = db.execute(select(cases.c.id).where(
                cases.c.application_number == kyc_demo_number)).scalar_one_or_none()
            if existing_kyc_demo is None:
                preops_user_id = employees["PREOPS001"][0]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                allocation_assignments = table("los", "allocation_assignments")
                result = db.execute(cases.insert().values(application_number=kyc_demo_number,
                    customer_id=customer_ids[1], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                kyc_demo_id = result.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=kyc_demo_id,
                    product_version_id=personal_version, requested_amount=150000, tenure_months=24,
                    purpose="Pre-Ops KYC practice", product_fields={}))
                db.execute(summary.insert().values(application_id=kyc_demo_id, stage="Pre-Ops",
                    sub_stage="KYC Verification", status="In Progress", assignee_user_id=preops_user_id,
                    stage_entered_at=created))
                db.execute(application_sections.insert().values(application_id=kyc_demo_id,
                    section_code="borrower", payload={"full_name":"Demo KYC Practice Applicant",
                        "date_of_birth":"1992-08-15", "current_address":"Branch 1, KYC Practice Residence"},
                    completion_status="INCOMPLETE", updated_by=creator_id, updated_at=created))
                preops_state = table("los", "preops_case_state")
                db.execute(preops_state.insert().values(application_id=kyc_demo_id,
                    kyc_consent={}, kyc_results={}, screening={}, completed_steps=[], step_state={},
                    updated_by=preops_user_id, updated_at=created))
                db.execute(allocation_assignments.insert().values(application_id=kyc_demo_id,
                    stage_code="Pre-Ops", team_id=team_ids["PREOPS"], assigned_user_id=preops_user_id,
                    assigned_at=created, status="OPEN", assignment_kind="SEED",
                    remarks="Development/test KYC practice case"))
                print(f"KYC practice case: {kyc_demo_number} · id={kyc_demo_id} · assigned to PREOPS001")
            else:
                print(f"KYC practice case: {kyc_demo_number} · id={existing_kyc_demo} · existing case retained")
        allocation_assignments = table("los", "allocation_assignments")
        credit_state = table("los", "credit_workflow_state")
        for item in db.execute(select(cases.c.id, summary.c.assignee_user_id, summary.c.stage).select_from(
            cases.join(summary, summary.c.application_id == cases.c.id)
        ).where(summary.c.stage == "Credit", summary.c.assignee_user_id.is_not(None))).mappings():
            exists = db.execute(select(allocation_assignments.c.id).where(
                allocation_assignments.c.application_id == item["id"],
                allocation_assignments.c.stage_code == "Credit", allocation_assignments.c.status == "OPEN"
            )).scalar_one_or_none()
            if not exists:
                db.execute(allocation_assignments.insert().values(application_id=item["id"],
                    stage_code="Credit", team_id=team_ids["CREDIT"], assigned_user_id=item["assignee_user_id"],
                    assigned_at=now, status="OPEN", assignment_kind="SEED",
                    remarks="Seeded Credit workload example"))
        _reconcile_seeded_preops_completion_states(db, cases, now)
        for app_number in ("APP-CAM-DEMO-001", "APP-PREOPS-KYC-DEMO-001"):
            demo_id = db.execute(select(cases.c.id).where(cases.c.application_number == app_number)).scalar_one_or_none()
            if demo_id is not None:
                print(f"Seed case: {app_number} · id={demo_id}")
    print("Development sample data ready.")


def seed():
    """Run idempotent module seed transactions and always print reconciliation."""
    SEED_COUNTS.update(created=0, updated=0, skipped=0)
    try:
        _seed_all()
    finally:
        print("Seed summary: " + ", ".join(f"{key}={value}" for key, value in SEED_COUNTS.items()))
        print("Demo login accounts (employee code; password is DEMO_EMPLOYEE_PASSWORD):")
        for code in ("SUPER01", "SM001", "SM003", "BM001", "PREOPS001", "PREOPS002", "PREOPS003",
                     "CREDITMGR001", "CREDITMGR002", "CREDITANALYST001", "CREDITANALYST002",
                     "CREDITANALYST003", "REGIONALCREDIT001", "REGIONALCREDIT002", "CCO001",
                     "SANCTION001", "SANCTION002", "SANCTION003", "POSTOPS001", "POSTOPS002",
                     "POSTOPS003", "QC001", "QC002"):
            email, _ = deterministic_employee_contact(code)
            print(f"  {code} · {email}")
        print("Demo workflow cases (existing cases are retained):")
        print("  APP-CAM-DEMO-001 · Credit Appraisal demo (existing)")
        print("  APP-PREOPS-KYC-DEMO-001 · KYC practice · PREOPS001")


if __name__ == "__main__":
    seed()
