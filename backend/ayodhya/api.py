Warning: truncated output (original token count: 32727)
Total output lines: 2146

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
    register_approval_handlers, require_master_role, require_super_admin,
)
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
    subscribe_snapshot_consumer,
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
            raise HTTPException(404, "Pending work…17727 tokens truncated…onnection.execute(select(queries).where(queries.c.id == query_id,
            queries.c.application_id == record["id"]).with_for_update()).mappings().one_or_none()
        if query is None:
            raise HTTPException(404, "Query not found")
        if query["status"] not in {"RESPONDED", "CLEARED"}:
            raise HTTPException(409, "Only responded or cleared queries can be reopened")
        connection.execute(queries.update().where(queries.c.id == query_id).values(
            status="REOPENED", tat_paused_at=now, updated_at=now))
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
    record = case_detail(branch, number, user)
    history = table("los", "stage_history")
    with database("los").connect() as connection:
        return connection.execute(select(history).where(
            history.c.application_id == record["id"]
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
    branch_access(user, branch, {role})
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
    branch_access(user, branch, {"SANCTION"})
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
    branch_access(user, branch, {"SANCTION"})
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
    branch_access(user, branch, {role})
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
            documents.c.review_status == "VERIFIED",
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
app.include_router(create_preops_router(actor, identify, branch_access, case_detail, move_case, workflow_substage))
app.include_router(create_integration_adapter_router(actor, identify))
