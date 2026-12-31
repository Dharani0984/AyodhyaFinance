"""Versioned loan document packs, stamp duty and signing APIs."""
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from pathlib import Path
import os
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.shared.db import database, table
from app.modules.audit.public import make_event, publish_event
from app.modules.insurance.public import record_customer_esign_consent
from app.modules.integration_adapter.public import (
    create_pack_signing_session, request_estamp, send_sign_link,
)
from app.modules.documents.services.document_service import add_mock_signature_stamps, merge_html_templates, validate_document_pack, PDFRendererUnavailable
from app.modules.documents.services.workflow_configuration import WorkflowConfigurationInput, personal_defaults, validate_rules, validate_execution_shape
from app.modules.documents.services.pdf_form import is_pdf_form, read_form
from app.modules.documents.services.document_service import (
    SOURCE_REVIEW_MESSAGE, is_source_review, missing_template_data,
)
from app.modules.documents.services.document_access import can_generate_pack
from app.modules.documents.services.pack_diagnostics import build_pack_diagnostics


def pack_readiness_items(failures):
    """Collapse field-level validation errors into the workflow step that owns them."""
    labels = {
        "kyc.full_name": "Borrower name verification", "kyc.pan": "Borrower PAN verification",
        "kyc.current_address": "Borrower current address verification", "borrower.current_address": "Borrower current address",
        "approved_credit.amount": "Approved amount", "amount": "Approved amount",
        "approved_credit.tenure_months": "Approved tenure", "tenure_months": "Approved tenure",
        "approved_credit.annual_interest_rate": "Approved interest rate", "approved_credit.emi": "Approved EMI", "emi": "Approved EMI",
        "application.loan_account_number": "Loan account number", "credit.sanction_validity_days": "Sanction validity",
        "schedule.apr_pct": "Calculated APR", "schedule.total_repayment": "Total repayment schedule",
        "locked_fee_breakup": "Sanction fee breakup lock", "locked_fee_breakup.total_fees": "Locked total fees",
        "locked_fee_breakup.net_disbursal": "Locked net disbursal",
        "locked_fee_breakup.gross_sanctioned_amount": "Locked gross sanctioned amount",
    }

    def owner(field):
        field = str(field or "")
        if field.startswith(("kyc.", "borrower.")):
            return "Pre-Ops", "KYC Verification"
        if field.startswith(("approved_credit.", "schedule.")) or field in {"amount", "tenure_months", "emi", "application.loan_account_number"}:
            return "Credit", "Credit Approval"
        if field.startswith(("locked_fee_breakup", "fee_breakup.")) or field == "credit.sanction_validity_days":
            return "Sanction", "Sanction Decision"
        return "Sanction", "Document templates"

    groups = {}
    for failure in failures:
        code, field, message = failure.get("code"), str(failure.get("field") or ""), failure.get("message", "Required data is missing.")
        if code == "PLACEHOLDER_UNRESOLVED":
            try:
                unresolved = str(message).split("unresolved fields: ", 1)[1].rstrip(".").split(", ")
            except IndexError:
                unresolved = [field or "document.template_fields"]
            candidates = unresolved
        else:
            candidates = [field or code or "pack.validation"]
        for key in candidates:
            owner_stage, owner_step = owner(key)
            identity = (owner_stage, owner_step)
            entry = groups.setdefault(identity, {"field": owner_step, "label": owner_step,
                "owner_stage": owner_stage, "owner_step": owner_step, "message": "Complete the missing items in this step.",
                "missing_fields": [], "templates": []})
            field_label = labels.get(key, key.replace("_", " ").strip().capitalize())
            if field_label not in entry["missing_fields"]:
                entry["missing_fields"].append(field_label)
            doc_code = field if code == "PLACEHOLDER_UNRESOLVED" else None
            if doc_code and doc_code not in entry["templates"]:
                entry["templates"].append(doc_code)
    return list(groups.values())


def create_router(actor_dependency, identify, context_loader):
    router = APIRouter(prefix="/api/documents", tags=["Document packs, e-stamp and e-sign"])
    storage = Path(os.getenv("DOCUMENT_STORAGE_PATH", "backend/storage")).resolve() / "document-packs"
    storage.mkdir(parents=True, exist_ok=True)

    def audit(user, app_id, action, request, detail=None):
        event = make_event(event_id=f"documents-{secrets.token_hex(12)}", actor_id=user,
            actor_name=f"Employee {user}", actor_role="DOCUMENTS", occurred_at=datetime.now(timezone.utc).isoformat(),
            module="documents", entity="application", entity_id=str(app_id), action=action,
            new_value=detail or {}, ip_address=request.client.host if request.client else None,
            request_id=request.headers.get("x-request-id"))
        publish_event(event)

    def roles(user):
        return {str(row.get("code", "")).upper() for row in identify(user)}

    def require_ops(user):
        if not roles(user).intersection({"OPS", "POSTOPS", "POST_OPS", "ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Operations access required")

    def require_admin(user):
        if not roles(user).intersection({"ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Admin access required")

    def require_pack_generation(user, stage, case_stage):
        if not can_generate_pack(roles(user), stage, case_stage):
            raise HTTPException(403, "Sanction or Operations access required for this pack")

    def diagnostics_enabled():
        return os.getenv("ENVIRONMENT", "production").strip().lower() in {"dev", "development", "test", "testing"}

    class TemplateInput(BaseModel):
        doc_code: str = Field(min_length=5, max_length=48)
        title: str = Field(min_length=2, max_length=180)
        product_code: str = Field(default="PERSONAL_EMPLOYEE", max_length=64)
        stage: str = Field(pattern="^(PRE_DISBURSAL|POST_DISBURSAL)$")
        language: str = Field(pattern="^(EN|TE)$")
        signers: list[str] = Field(default_factory=list)
        required: bool = True
        customer_facing: bool = True
        include_in_pack: bool = True
        condition_json: dict = Field(default_factory=dict)
        sort_order: int = Field(ge=1)
        required_fields: list[str] = Field(default_factory=list)
        html_body: str = ""
        change_reason: str = Field(min_length=5, max_length=500)

    class TemplateDraftUpdateInput(TemplateInput):
        expected_revision: str = Field(pattern="^[0-9a-f]{64}$")

    class TemplateApproveInput(BaseModel):
        expected_revision: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")

    def draft_revision(row):
        # No schema change: fingerprint the complete persisted template state.
        return sha256(json.dumps(dict(row), sort_keys=True, default=str,
                                 separators=(",", ":")).encode("utf-8")).hexdigest()

    class GenerateInput(BaseModel):
        language: str = Field(default="EN", pattern="^(EN|TE)$")
        stage: str = Field(default="PRE_DISBURSAL", pattern="^(PRE_DISBURSAL|POST_DISBURSAL)$")

    class TemplateValuesInput(BaseModel):
        values: dict[str, str | int | float | bool | None]
        expected_version: int = Field(ge=0)

    class StampRuleInput(BaseModel):
        state_code: str = Field(min_length=2, max_length=24)
        document_type: str = Field(min_length=2, max_length=64)
        rule_json: dict
        cap_amount: float | None = Field(default=None, gt=0)
        effective_from: date = Field(default_factory=date.today)
        effective_to: date | None = None
        change_reason: str | None = Field(default=None, min_length=5, max_length=500)
        expected_id: int | None = Field(default=None, ge=1)

    class StampInput(BaseModel):
        document_type: str = Field(min_length=2, max_length=64)

    class SessionInput(BaseModel):
        expires_in_days: int = Field(default=7, ge=1, le=30)
        channel: str = Field(default="SMS", pattern="^(SMS|WHATSAPP|EMAIL)$")
        outcome: str = Field(default="pending", pattern="^(pending|success|declined|expired|retry)$")

    def stamp_scope(target, state, document):
        return (target.c.state_code == state, target.c.document_type == document)

    def current_stamp_rule(rows, day):
        return next((row for row in rows if row["approval_status"] == "APPROVED"
                     and row["effective_from"] <= day), None)

    @router.get("/stamp-duty-rules")
    def list_stamp_rules(user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "stamp_duty_rules")
        day = date.today()
        with database("documents").connect() as conn:
            rows = conn.execute(select(target).order_by(target.c.version.desc(), target.c.id.desc())).mappings().all()
        grouped = {}
        for row in rows:
            grouped.setdefault((row["state_code"], row["document_type"]), []).append(row)
        items = []
        for group in grouped.values():
            current = current_stamp_rule(group, day)
            row = current or group[0]
            active = current is not None and (not row["effective_to"] or row["effective_to"] >= day)
            items.append({**dict(row), "status": "ACTIVE" if active else "INACTIVE"})
        return {"items": items}

    @router.get("/stamp-duty-rules/{rule_id}/history")
    def stamp_rule_history(rule_id: int, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "stamp_duty_rules")
        with database("documents").connect() as conn:
            source = conn.execute(select(target).where(target.c.id == rule_id)).mappings().one_or_none()
            if not source:
                raise HTTPException(404, "Stamp-duty rule not found")
            rows = conn.execute(select(target).where(*stamp_scope(target, source["state_code"], source["document_type"]))
                .order_by(target.c.version.desc(), target.c.id.desc())).mappings().all()
        return {"items": [dict(row) for row in rows]}

    @router.post("/stamp-duty-rules", status_code=201)
    def create_stamp_rule(data: StampRuleInput, request: Request, user: int = Depends(actor_dependency), direct: bool = False):
        require_admin(user)
        kind = data.rule_json.get("calculation")
        if kind not in ("FLAT", "PERCENT_OF_SANCTION"):
            raise HTTPException(422, "Stamp-duty calculation must be flat or a percentage of sanction")
        required = "amount" if kind == "FLAT" else "rate_pct"
        try:
            value = Decimal(str(data.rule_json.get(required)))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise HTTPException(422, "Enter a valid stamp-duty value") from exc
        if not value.is_finite() or value < 0 or value > (100 if kind == "PERCENT_OF_SANCTION" else Decimal("999999999999.99")):
            raise HTTPException(422, "Stamp-duty value is outside the allowed range")
        if data.cap_amount is not None and (not Decimal(str(data.cap_amount)).is_finite() or data.cap_amount > 999999999999.99):
            raise HTTPException(422, "Enter a valid stamp-duty cap")
        if data.effective_to and data.effective_to < data.effective_from:
            raise HTTPException(422, "End date must not precede start date")
        if direct and (not data.change_reason or len(data.change_reason.strip()) < 5):
            raise HTTPException(422, "Enter a reason for the stamp-duty change")
        if direct and (data.state_code != data.state_code.strip().upper() or data.document_type != data.document_type.strip().upper()):
            raise HTTPException(422, "Enter uppercase state and document type codes")
        target = table("documents", "stamp_duty_rules")
        day = date.today()
        values = data.model_dump(exclude={"expected_id", "change_reason"})
        if direct:
            values.update(effective_from=day, effective_to=None,
                          rule_json={"calculation": kind, required: str(value), "change_reason": data.change_reason})
        with database("documents").begin() as conn:
            rows = conn.execute(select(target).where(*stamp_scope(target, data.state_code, data.document_type))
                .order_by(target.c.version.desc(), target.c.id.desc()).with_for_update()).mappings().all()
            current = current_stamp_rule(rows, day) or (rows[0] if rows else None)
            if direct and (current["id"] if current else None) != data.expected_id:
                raise HTTPException(409, "This rule changed or already exists. Refresh and open the current rule.")
            version = (rows[0]["version"] if rows else 0) + 1
            result = conn.execute(target.insert().values(**values, approval_status="APPROVED" if direct else "DRAFT",
                version=version, maker_id=user, checker_id=user if direct else None,
                created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            rule_id = result.inserted_primary_key[0]
        audit(user, 0, "STAMP_DUTY_RULE_SAVED" if direct else "STAMP_DUTY_RULE_DRAFTED", request,
              jsonable_encoder({"rule_id": rule_id, "version": version, "before": dict(current) if current else None, "after": values}))
        return {"id": rule_id, "version": version, "approval_status": "APPROVED" if direct else "DRAFT"}

    @router.post("/stamp-duty-rules/{rule_id}/approve")
    def approve_stamp_rule(rule_id: int, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "stamp_duty_rules")
        with database("documents").begin() as conn:
            row = conn.execute(select(target).where(target.c.id == rule_id).with_for_update()).mappings().one_or_none()
            if not row: raise HTTPException(404, "Stamp-duty rule not found")
            if row["approval_status"] != "DRAFT" or row["maker_id"] == user:
                raise HTTPException(409, "A different Admin must approve a draft rule")
            latest = conn.execute(select(target.c.id).where(*stamp_scope(target, row["state_code"], row["document_type"]))
                .order_by(target.c.version.desc(), target.c.id.desc()).limit(1).with_for_update()).scalar_one()
            if latest != rule_id:
                raise HTTPException(409, "Only the latest draft rule can be approved")
            conn.execute(target.update().where(target.c.id == rule_id).values(approval_status="APPROVED", checker_id=user))
        audit(user, 0, "STAMP_DUTY_RULE_APPROVED", request, {"rule_id": rule_id})
        return {"id": rule_id, "approval_status": "APPROVED"}

    def validate_execution_assignment(row):
        from app.modules.documents.public import SANCTION_PAIR_CODES
        explicit = (row.get("condition_json") or {}).get("execution_stage")
        if explicit is None:
            return
        if (explicit not in ("SANCTION", "POST_OPS", "UNASSIGNED")
                or row["stage"] != "PRE_DISBURSAL"
                or (explicit == "SANCTION" and row["doc_code"] not in SANCTION_PAIR_CODES)
                or (explicit == "POST_OPS" and row["doc_code"] in SANCTION_PAIR_CODES)):
            raise HTTPException(422, "Invalid workflow assignment: Sanction is reserved for LD-01 and LD-02; use Post-Ops or Not assigned for other pre-disbursal documents")

    class ExecutionMappingInput(BaseModel):
        product_code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
        execution_stage: str = Field(pattern="^(SANCTION|POST_OPS|POST_DISBURSAL)$")
        language: str = Field(pattern="^(EN|TE)$")
        template_ids: list[int] = Field(min_length=1, max_length=100)
        change_reason: str = Field(min_length=5, max_length=500)
        expected_version: int = Field(ge=0)

    def mapping_scope(target, data):
        return (target.c.product_code == data["product_code"],
                target.c.execution_stage == data["execution_stage"], target.c.language == data["language"])

    def check_mapping(conn, data):
        from app.modules.documents.services.execution_mapping import validate_assignment
        templates = table("documents", "template_versions")
        rows = conn.execute(select(templates).where(templates.c.id.in_(data["template_ids"]))).mappings().all()
        try:
            validate_assignment(rows, data["template_ids"], data["product_code"], data["execution_stage"], data["language"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get("/execution-mappings")
    def list_execution_mappings(product_code: str, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "execution_mappings")
        with database("documents").connect() as conn:
            rows = conn.execute(select(target).where(target.c.product_code == product_code)
                .order_by(target.c.version.desc(), target.c.id.desc())).mappings().all()
        return {"items": [dict(row) for row in rows]}

    @router.post("/execution-mappings", status_code=201)
    def create_execution_mapping(data: ExecutionMappingInput, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        if data.product_code == "PERSONAL_EMPLOYEE":
            raise HTTPException(409, "Earlier execution mappings are read-only for Personal / Employee Loan. Use Masters > Products > Documents > Generated PDF rules.")
        from sqlalchemy.exc import IntegrityError
        target = table("documents", "execution_mappings")
        values = data.model_dump(exclude={"expected_version"})
        try:
            with database("documents").begin() as conn:
                check_mapping(conn, values)
                latest = conn.execute(select(target.c.version).where(*mapping_scope(target, values))
                    .order_by(target.c.version.desc()).limit(1).with_for_update()).scalar_one_or_none() or 0
                if data.expected_version != latest:
                    raise HTTPException(409, "Mapping changed; reload")
                ident = conn.execute(target.insert().values(**values, version=latest+1, approval_status="DRAFT",
                    maker_id=user, created_at=datetime.now(timezone.utc).replace(tzinfo=None))).inserted_primary_key[0]
        except IntegrityError as exc:
            raise HTTPException(409, "Mapping changed; reload") from exc
        audit(user, 0, "EXECUTION_MAPPING_DRAFTED", request, {"id": ident, **values})
        return {"id": ident, "version": latest+1, "approval_status": "DRAFT"}

    @router.post("/execution-mappings/{mapping_id}/approve")
    def approve_execution_mapping(mapping_id: int, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "execution_mappings")
        with database("documents").begin() as conn:
            row = conn.execute(select(target).where(target.c.id == mapping_id).with_for_update()).mappings().one_or_none()
            if not row:
                raise HTTPException(404, "Mapping not found")
            if row["product_code"] == "PERSONAL_EMPLOYEE":
                raise HTTPException(409, "Earlier execution mappings are read-only for Personal / Employee Loan. Use Masters > Products > Documents > Generated PDF rules.")
            if row["approval_status"] != "DRAFT" or row["maker_id"] == user:
                raise HTTPException(409, "A different Admin must approve the draft mapping")
            latest = conn.execute(select(target.c.version).where(*mapping_scope(target, row))
                .order_by(target.c.version.desc()).limit(1).with_for_update()).scalar_one()
            if row["version"] != latest:
                raise HTTPException(409, "Only the latest draft revision may be approved")
            check_mapping(conn, row)
            conn.execute(target.update().where(target.c.id == mapping_id).values(approval_status="APPROVED",
                checker_id=user, approved_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        audit(user, 0, "EXECUTION_MAPPING_APPROVED", request, {"id": mapping_id})
        return {"id": mapping_id, "approval_status": "APPROVED"}

    def configuration_scope(target, row):
        return (target.c.product_code == row["product_code"], target.c.sub_product_code == row["sub_product_code"],
                target.c.language == row["language"])

    @router.get("/workflow-configurations")
    def list_workflow_configurations(product_code: str, sub_product_code: str, language: str, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "workflow_configurations")
        with database("documents").connect() as conn:
            rows = conn.execute(select(target).where(*configuration_scope(target, {
                "product_code": product_code, "sub_product_code": sub_product_code, "language": language
            })).order_by(target.c.version.desc())).mappings().all()
            legacy = table("documents", "execution_mappings")
            legacy_rows = conn.execute(select(legacy).where(legacy.c.product_code == product_code,
                legacy.c.language == language).order_by(legacy.c.execution_stage, legacy.c.version.desc())).mappings().all()
            approval_blocker = None
            if rows and rows[0]["approval_status"] == "DRAFT":
                latest = rows[0]
                templates = table("documents", "template_versions")
                options = conn.execute(select(templates).where(templates.c.id.in_(
                    [rule["template_id"] for rule in latest["rules"] if rule["template_id"]]))).mappings().all()
                try:
                    validate_rules(latest["rules"], {item["id"]: item for item in options}, product_code, language)
                    validate_execution_shape(latest, options)
                except ValueError as exc:
                    approval_blocker = str(exc)
        return {"items": [dict(row) for row in rows],
                "approval_blocker": approval_blocker,
                "legacy_mappings": [dict(row) for row in legacy_rows],
                "suggested_rules": personal_defaults() if product_code == "PERSONAL_EMPLOYEE" and not rows else []}

    @router.get("/applications/{application_id}/workflow-configuration")
    def application_workflow_configuration(application_id: int, language: str = "EN", user: int = Depends(actor_dependency)):
        if language not in ("EN", "TE"):
            raise HTTPException(422, "Choose English or Telugu.")
        try:
            context = context_loader(application_id, user)
        except (LookupError, PermissionError) as exc:
            raise HTTPException(404 if isinstance(exc, LookupError) else 403, "This case is unavailable.") from exc
        target = table("documents", "workflow_configurations")
        with database("documents").connect() as conn:
            row = conn.execute(select(target).where(*configuration_scope(target, {
                "product_code": context.get("product_code"),
                "sub_product_code": context.get("sub_product_code") or "STANDARD", "language": language}),
                target.c.approval_status == "APPROVED").order_by(target.c.version.desc()).limit(1)).mappings().one_or_none()
        if not row:
            return {"version": None, "rules": [], "message": "No approved document configuration for this product, sub-product and language."}
        rules = []
        for rule in row["rules"]:
            applies = (rule["condition"] == "ALWAYS"
                       or rule["condition"] == "INSURANCE_OPTED" and context.get("insurance_election") == "OPT_IN"
                       or rule["condition"] == "GUARANTOR_EXISTS" and bool(context.get("guarantor")))
            rules.append(dict(rule, applicable=applies))
        return {"version": row["version"], "rules": rules,
                "message": "Approved policy. Generated and signed evidence stays in the case document repository."}

    @router.post("/workflow-configurations", status_code=201)
    def create_workflow_configuration(data: WorkflowConfigurationInput, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        from sqlalchemy.exc import IntegrityError
        target = table("documents", "workflow_configurations")
        values = data.model_dump(exclude={"expected_version"})
        try:
            with database("documents").begin() as conn:
                latest = conn.execute(select(target.c.version).where(*configuration_scope(target, values))
                    .order_by(target.c.version.desc()).limit(1).with_for_update()).scalar_one_or_none() or 0
                if latest != data.expected_version:
                    raise HTTPException(409, "Configuration changed; reload before saving.")
                ident = conn.execute(target.insert().values(**values, version=latest+1, approval_status="DRAFT",
                    maker_id=user, created_at=datetime.now(timezone.utc).replace(tzinfo=None))).inserted_primary_key[0]
        except IntegrityError as exc:
            raise HTTPException(409, "Configuration changed; reload before saving.") from exc
        audit(user, 0, "WORKFLOW_DOCUMENT_CONFIG_DRAFTED", request, {"id": ident, **values})
        return {"id": ident, "version": latest+1, "approval_status": "DRAFT"}

    @router.post("/workflow-configurations/{config_id}/approve")
    def approve_workflow_configuration(config_id: int, request: Request, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "workflow_configurations")
        templates = table("documents", "template_versions")
        with database("documents").begin() as conn:
            row = conn.execute(select(target).where(target.c.id == config_id).with_for_update()).mappings().one_or_none()
            if not row:
                raise HTTPException(404, "Configuration not found.")
            if row["approval_status"] != "DRAFT" or row["maker_id"] == user:
                raise HTTPException(409, "A different Admin must approve the draft.")
            latest = conn.execute(select(target.c.version).where(*configuration_scope(target, row))
                .order_by(target.c.version.desc()).limit(1).with_for_update()).scalar_one()
            if row["version"] != latest:
                raise HTTPException(409, "Only the latest draft can be approved.")
            options = conn.execute(select(templates).where(templates.c.id.in_(
                [rule["template_id"] for rule in row["rules"] if rule["template_id"]]))).mappings().all()
            try:
                validate_rules(row["rules"], {item["id"]: item for item in options}, row["product_code"], row["language"])
                validate_execution_shape(row, options)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            conn.execute(target.update().where(target.c.id == config_id).values(approval_status="APPROVED",
                checker_id=user, approved_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        audit(user, 0, "WORKFLOW_DOCUMENT_CONFIG_APPROVED", request, {"id": config_id})
        return {"id": config_id, "approval_status": "APPROVED"}

    @router.get("/templates")
    def list_templates(user: int = Depends(actor_dependency), product_code: str | None = None):
        target = table("documents", "template_versions")
        stmt = select(target).order_by(target.c.doc_code, target.c.language, target.c.version.desc())
        if product_code:
            stmt = stmt.where(target.c.product_code.in_([product_code, "*"]))
        with database("documents").connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        from app.modules.documents.public import document_execution_stage
        effective = {}
        if product_code:
            for row in rows:
                if row["approval_status"] != "APPROVED":
                    continue
                key = (row["doc_code"], row["language"])
                rank = (row["product_code"] == product_code, row["version"])
                if key not in effective or rank > effective[key][0]:
                    effective[key] = (rank, row["id"])
        active_ids = {item[1] for item in effective.values()}
        return {"items": [dict(row, draft_revision=draft_revision(row), execution_stage=document_execution_stage(row),
                               effective_for_product=row["id"] in active_ids if product_code else None) for row in rows]}

    def validate_form_content(row):
        if is_pdf_form(row):
            try:
                read_form(row)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc

    @router.get("/templates/{template_id}/preview")
    def preview_template(template_id: int, application_id: int, response: Response, user: int = Depends(actor_dependency)):
        require_admin(user)
        response.headers["Cache-Control"] = "no-store"
        target = table("documents", "template_versions")
        try:
            context = context_loader(application_id, user)
        except (LookupError, PermissionError) as exc:
            raise HTTPException(404 if isinstance(exc, LookupError) else 403, "This case is unavailable.") from exc
        with database("documents").connect() as conn:
            row = conn.execute(select(target).where(target.c.id == template_id)).mappings().one_or_none()
            if not row or row["product_code"] not in ("*", context.get("product_code")):
                raise HTTPException(404, "Template not available for this case.")
            values = dict(context.get("template_values") or {})
            custom = table("documents", "application_template_values")
            for saved in conn.execute(select(custom.c.values_json).where(custom.c.application_id == application_id)).scalars():
                values.update(saved or {})
        missing = missing_template_data(row, values)
        if missing:
            failures = [{"code": "MANDATORY_FIELD_BLANK", "field": key, "message": "Complete this field."} for key in missing]
            return {"missing_fields": missing, "readiness": pack_readiness_items(failures)}
        validate_form_content(row)
        if not is_pdf_form(row) and not (row["html_body"] or "").strip():
            raise HTTPException(422, "Import template content before previewing.")
        try:
            result = merge_html_templates([dict(row)], values)
        except (ValueError, PDFRendererUnavailable) as exc:
            raise HTTPException(422, str(exc)) from exc
        import base64
        return {"pdf_base64": base64.b64encode(result["pdf"]).decode("ascii"), "missing_fields": [], "readiness": []}

    def save_current_document_template(data, request, user, template_id=None):
        """Explicit admin save. Never mutate an issued template or its pack mappings."""
        require_admin(user)
        values = data.model_dump(exclude={"expected_revision"})
        if is_source_review(values):
            raise HTTPException(422, SOURCE_REVIEW_MESSAGE)
        validate_execution_assignment(values)
        validate_form_content(values)
        if not is_pdf_form(values) and not data.html_body.strip():
            raise HTTPException(422, "Import approved document wording before saving")
        if len(data.change_reason.strip()) < 5:
            raise HTTPException(422, "Enter a change reason of at least five characters")
        target = table("documents", "template_versions")
        now = datetime.now(UTC).replace(tzinfo=None)
        with database("documents").begin() as conn:
            rows = conn.execute(select(target).where(target.c.doc_code == data.doc_code,
                target.c.product_code == data.product_code, target.c.language == data.language)
                .order_by(target.c.version.desc()).with_for_update()).mappings().all()
            current = next((row for row in rows if row["approval_status"] == "APPROVED"), rows[0] if rows else None)
            if template_id is None and current is not None:
                raise HTTPException(409, "Template already exists. Open the current template.")
            if template_id is not None and (current is None or current["id"] != template_id
                    or data.expected_revision != draft_revision(current)):
                raise HTTPException(409, "Template changed since you opened it. Refresh and reopen.")
            version = rows[0]["version"] + 1 if rows else 1
            values.update(version=version, approval_status="APPROVED", maker_id=user,
                          checker_id=user, approved_at=now, created_at=now, change_reason=data.change_reason.strip())
            try:
                result = conn.execute(target.insert().values(**values))
            except IntegrityError as exc:
                raise HTTPException(409, "Template changed. Refresh and retry.") from exc
            row = conn.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one()
            output = {"id": row["id"], "version": version, "approval_status": "APPROVED", "draft_revision": draft_revision(row)}
        audit(user, 0, "TEMPLATE_CURRENT_SAVED", request, {"template_id": output["id"],
            "previous_template_id": template_id, "change_reason": data.change_reason.strip()})
        return output

    @router.post("/templates", status_code=201)
    def create_template(data: TemplateInput, request: Request, user: int = Depends(actor_dependency), direct: bool = False):
        if direct:
            return save_current_document_template(data, request, user)
        require_admin(user)
        validate_execution_assignment(data.model_dump())
        validate_form_content(data.model_dump())
        target = table("documents", "template_versions")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("documents").begin() as conn:
            version = (conn.execute(select(target.c.version).where(target.c.doc_code == data.doc_code,
                target.c.product_code == data.product_code, target.c.language == data.language)
                .order_by(target.c.version.desc()).limit(1)).scalar_one_or_none() or 0) + 1
            values = data.model_dump()
            values.update(version=version, approval_status="DRAFT", maker_id=user, created_at=now)
            values.pop("change_reason", None)
            result = conn.execute(target.insert().values(**values, change_reason=data.change_reason))
            template_id = result.inserted_primary_key[0]
        audit(user, 0, "TEMPLATE_DRAFT_CREATED", request, {"template_id": template_id, "doc_code": data.doc_code, "version": version})
        return {"id": template_id, "version": version, "approval_status": "DRAFT"}

    @router.put("/templates/{template_id}")
    def update_template_draft(template_id: int, data: TemplateDraftUpdateInput, request: Request,
                              user: int = Depends(actor_dependency), direct: bool = False):
        if direct:
            return save_current_document_template(data, request, user, template_id)
        require_admin(user)
        validate_execution_assignment(data.model_dump())
        validate_form_content(data.model_dump())
        target = table("documents", "template_versions")
        with database("documents").begin() as conn:
            row = conn.execute(select(target).where(target.c.id == template_id).with_for_update()).mappings().one_or_none()
            if not row:
                raise HTTPException(404, "Template not found")
            if row["approval_status"] != "DRAFT":
                raise HTTPException(409, "Only drafts can be edited in place; create a new version of an approved template")
            old_revision = draft_revision(row)
            if data.expected_revision != old_revision:
                raise HTTPException(409, "Draft changed since you opened it; refresh and reopen before saving")
            if any(getattr(data, field) != row[field] for field in ("doc_code", "product_code", "language")):
                raise HTTPException(422, "Document code, product and language identify this version; use New version to change them")
            if not is_pdf_form(data.model_dump()) and not data.html_body.strip():
                raise HTTPException(422, "Import or paste the document HTML before saving")
            if len(data.change_reason.strip()) < 5:
                raise HTTPException(422, "Enter a change reason of at least 5 characters")
            values = data.model_dump(exclude={"expected_revision", "doc_code", "product_code", "language"})
            # The last editor is the maker; previous approval metadata cannot carry over.
            values.update(maker_id=user, checker_id=None, approved_at=None, change_reason=data.change_reason.strip())
            conn.execute(target.update().where(target.c.id == template_id).values(**values))
            updated = conn.execute(select(target).where(target.c.id == template_id)).mappings().one()
            new_revision = draft_revision(updated)
            version = row["version"]
            doc_code = row["doc_code"]
        audit(user, 0, "TEMPLATE_DRAFT_UPDATED", request, {
            "template_id": template_id, "doc_code": doc_code, "version": version,
            "previous_revision": old_revision, "new_revision": new_revision,
            "change_reason": data.change_reason.strip(),
        })
        return {"id": template_id, "version": version, "approval_status": "DRAFT", "draft_revision": new_revision}

    @router.post("/templates/{template_id}/approve")
    def approve_template(template_id: int, request: Request, data: TemplateApproveInput | None = None, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("documents", "template_versions")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("documents").begin() as conn:
            row = conn.execute(select(target).where(target.c.id == template_id).with_for_update()).mappings().one_or_none()
            if not row:
                raise HTTPException(404, "Template not found")
            if row["maker_id"] == user:
                raise HTTPException(409, "A different Admin must approve this template")
            if row["approval_status"] != "DRAFT":
                raise HTTPException(409, "Only a draft document template can be approved")
            if data and data.expected_revision and data.expected_revision != draft_revision(row):
                raise HTTPException(409, "Draft changed since you opened it; refresh and review before approval")
            if is_source_review(row):
                raise HTTPException(422, SOURCE_REVIEW_MESSAGE)
            validate_form_content(row)
            if not is_pdf_form(row) and not (row["html_body"] or "").strip():
                raise HTTPException(422, {
                    "message": "This draft has no HTML document content. Edit the current draft or create a new version, import the approved legal wording, save it, then ask a different Admin to approve it.",
                    "template_id": template_id,
                })
            validate_execution_assignment(row)
            conn.execute(target.update().where(target.c.id == template_id).values(approval_status="APPROVED", checker_id=user, approved_at=now))
        audit(user, 0, "TEMPLATE_APPROVED", request, {"template_id": template_id})
        return {"id": template_id, "approval_status": "APPROVED"}

    def template_field_definitions(product_code, source):
        target = table("documents", "template_versions")
        prefix = f"{source}."
        with database("documents").connect() as conn:
            rows = conn.execute(select(target.c.required_fields).where(
                target.c.product_code.in_([product_code, "*"]),
                target.c.approval_status == "APPROVED",
            )).all()
        keys = sorted({key for (fields,) in rows for key in (fields or [])
                       if isinstance(key, str) and key.startswith(prefix)})
        return [{"key": key, "label": key.removeprefix(prefix).replace("_", " ").replace(".", " · ").strip().title(),
                 "required": True} for key in keys]

    def require_template_field_access(user, context, source, *, write=False):
        role_codes = roles(user)
        if role_codes.intersection({"ADMIN", "SUPER_ADMIN"}):
            return
        allowed = {"PREOPS", "PRE_OPS"} if source == "preops" else {
            "CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER", "REGIONAL_CREDIT", "RCM", "CCO",
        }
        if not role_codes.intersection(allowed):
            raise HTTPException(403, f"{source.title()} access required to manage these document values")
        if write:
            expected_stage = "Pre-Ops" if source == "preops" else "Credit"
            if context.get("case_stage") != expected_stage:
                raise HTTPException(409, f"{source.title()} document values can only be edited during {expected_stage}")

    @router.get("/applications/{application_id}/template-fields")
    def get_application_template_fields(application_id: int, source: str, user: int = Depends(actor_dependency)):
        source = source.lower()
        if source not in {"preops", "credit"}:
            raise HTTPException(422, "Source must be preops or credit")
        try:
            context = context_loader(application_id, user)
        except (LookupError, PermissionError) as exc:
            raise HTTPException(404 if isinstance(exc, LookupError) else 403, str(exc)) from exc
        require_template_field_access(user, context, source)
        target = table("documents", "application_template_values")
        with database("documents").connect() as conn:
            saved = conn.execute(select(target).where(target.c.application_id == application_id,
                target.c.source == source)).mappings().one_or_none()
        item = dict(saved) if saved else None
        return {"source": source, "version": item["version"] if item else 0,
                "values": (item.get("values_json") or {}) if item else {},
                "fields": template_field_definitions(context.get("product_code", ""), source),
                "updated_at": item["updated_at"].isoformat() if item and item.get("updated_at") else None}

    @router.put("/applications/{application_id}/template-fields")
    def save_application_template_fields(application_id: int, source: str, data: TemplateValuesInput,
                                         request: Request, user: int = Depends(actor_dependency)):
        source = source.lower()
        if source not in {"preops", "credit"}:
            raise HTTPException(422, "Source must be preops or credit")
        try:
            context = context_loader(application_id, user)
        except (LookupError, PermissionError) as exc:
            raise HTTPException(404 if isinstance(exc, LookupError) else 403, str(exc)) from exc
        require_template_field_access(user, context, source, write=True)
        fields = template_field_definitions(context.get("product_code", ""), source)
        allowed = {item["key"] for item in fields}
        unknown = sorted(set(data.values) - allowed)
        if unknown:
            raise HTTPException(422, {"message": "Remove fields not configured by an approved template", "fields": unknown})
        values = {key: (str(value).strip() if value is not None else "") for key, value in data.values.items()}
        missing = [item["label"] for item in fields if item["required"] and not values.get(item["key"], "").strip()]
        if missing:
            raise HTTPException(422, {"message": "Complete the required document fields", "missing_fields": missing})
        target = table("documents", "application_template_values")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("documents").begin() as conn:
            existing = conn.execute(select(target).where(target.c.application_id == application_id,
                target.c.source == source).with_for_update()).mappings().one_or_none()
            current_version = int(existing["version"]) if existing else 0
            if data.expected_version != current_version:
                raise HTTPException(409, {"message": "Document values changed since you opened this form. Reload before saving.",
                                          "current_version": current_version})
            next_version = current_version + 1
            if existing:
                conn.execute(target.update().where(target.c.id == existing["id"]).values(
                    values_json=values, version=next_version, updated_by=user, updated_at=now))
            else:
                conn.execute(target.insert().values(application_id=application_id, source=source,
                    values_json=values, version=next_version, updated_by=user, updated_at=now))
        audit(user, application_id, "APPLICATION_TEMPLATE_VALUES_SAVED", request,
              {"source": source, "version": next_version, "field_count": len(values)})
        return {"application_id": application_id, "source": source, "version": next_version,
                "values": values, "updated_at": now.isoformat()}

    def pack_templates(conn, rows, context, language, stage):
        from app.modules.documents.services.execution_mapping import mapped_templates
        phase = "POST_DISBURSAL" if stage == "POST_DISBURSAL" else (
            "SANCTION" if context.get("case_stage") == "Sanction" else "POST_OPS")
        try:
            mapped = mapped_templates(conn, table("documents", "execution_mappings"), rows, context, language, phase)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if mapped is not None:
            return mapped
        if stage == "PRE_DISBURSAL":
            from app.modules.documents.public import select_sanction_templates
            return select_sanction_templates(rows, context, language, phase)
        # Legacy post-disbursal callers retain the latest applicable approved version.
        latest = {}
        for row in rows:
            key = row["doc_code"]
            rank = (row["product_code"] == context.get("product_code"), row["version"])
            if key not in latest or rank > latest[key][0]:
                latest[key] = (rank, row)
        return sorted([dict(row) for _, row in latest.values() if row["include_in_pack"]],
                      key=lambda row: (row["sort_order"], row["doc_code"]))

    @router.get("/applications/{application_id}/packs/readiness")
    def get_pack_readiness(application_id: int, language: str = "EN", user: int = Depends(actor_dependency)):
        if language not in ("EN", "TE"):
            raise HTTPException(422, "Choose EN or TE document language")
        try:
            context = context_loader(application_id, user)
        except (LookupError, PermissionError) as exc:
            raise HTTPException(404 if isinstance(exc, LookupError) else 403, str(exc)) from exc
        require_pack_generation(user, "PRE_DISBURSAL", context.get("case_stage"))
        if context.get("product_code") == "PERSONAL_EMPLOYEE":
            return {"application_id": application_id, "ready": False, "missing_count": 1,
                "items": [{"code": "USE_STAGE_WORKFLOW", "message": "Use the current Sanction or Post-Ops step to generate documents from the approved product configuration."}]}
        value_table = table("documents", "application_template_values")
        with database("documents").connect() as conn:
            collected = conn.execute(select(value_table.c.source, value_table.c.values_json).where(
                value_table.c.application_id == application_id)).all()
        template_values = dict(context.get("template_values") or {})
        has_custom_values = bool(collected)
        for _source_name, saved_values in collected:
            template_values.update(saved_values or {})
        approved_validity = (context.get("template_values") or {}).get("credit", {}).get("sanction_validity_days")
        if approved_validity is not None:
            template_values.setdefault("credit", {})["sanction_validity_days"] = approved_validity
        context["template_values"] = template_values
        template_table = table("documents", "template_versions")
        with database("documents").connect() as conn:
            rows = conn.execute(select(template_table).where(
                template_table.c.stage == "PRE_DISBURSAL", template_table.c.language == language,
                template_table.c.product_code.in_([context.get("product_code", ""), "*"]),
                template_table.c.approval_status == "APPROVED",
            ).order_by(template_table.c.sort_order)).mappings().all()
            templates = pack_templates(conn, rows, context, language, "PRE_DISBURSAL")
        templates = [row for row in templates if _condition_matches(row.get("condition_json") or {}, context)]
        for template in templates:
            configured = list(template.get("signers") or [])
            if not context.get("co_borrower") and not context.get("co_borrower_required"):
                configured = [role for role in configured if role != "co_borrower"]
            if not context.get("guarantor") and not context.get("guarantor_required"):
                configured = [role for role in configured if role != "guarantor"]
            template["signers"] = configured
        failures = validate_document_pack(context, templates)
        items = pack_readiness_items(failures)
        response = {"application_id": application_id, "ready": not items, "missing_count": len(items), "items": items}
        if diagnostics_enabled():
            response["diagnostics"] = build_pack_diagnostics(application_id, context, templates,
                template_values=template_values, has_custom_values=has_custom_values)
        return response

    @router.post("/applications/{application_id}/packs/generate", status_code=201)
    def generate_pack(application_id: int, data: GenerateInput, request: Request, user: int = Depends(actor_dependency)):
        try:
            context = context_loader(application_id, user)
        except (LookupError, PermissionError) as exc:
            raise HTTPException(404 if isinstance(exc, LookupError) else 403, str(exc)) from exc
        require_pack_generation(user, data.stage, context.get("case_stage"))
        if context.get("product_code") == "PERSONAL_EMPLOYEE":
            raise HTTPException(409, "Use the current workflow step to generate documents from the approved product configuration.")
        value_table = table("documents", "application_template_values")
        with database("documents").connect() as conn:
            collected = conn.execute(select(value_table.c.source, value_table.c.values_json).where(
                value_table.c.application_id == application_id)).all()
        template_values = dict(context.get("template_values") or {})
        source_hashes = dict(context.get("source_hashes") or {})
        for source, values in collected:
            template_values.update(values or {})
            source_hashes[f"{source}_document_fields"] = sha256(
                json.dumps(values or {}, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        # Sanction validity is derived from the checker-approved sanction dates, not a
        # manually collected field that could be blank or disagree with the policy.
        approved_validity = (context.get("template_values") or {}).get("credit", {}).get("sanction_validity_days")
        if approved_validity is not None:
            template_values.setdefault("credit", {})["sanction_validity_days"] = approved_validity
        context["template_values"] = template_values
        context["source_hashes"] = source_hashes
        pack_table = table("documents", "pack_versions")
        with database("documents").connect() as conn:
            started = any((hashes or {}).get("case_data_revision", 0) == source_hashes.get("case_data_revision", 0) for hashes in conn.execute(select(pack_table.c.source_hashes).where(pack_table.c.application_id == application_id, pack_table.c.signing_started_at.is_not(None))).scalars())
        if started:
            raise HTTPException(409, "Pack regeneration is closed after any e-sign session starts")
        template_table = table("documents", "template_versions")
        with database("documents").connect() as conn:
            templates = conn.execute(select(template_table).where(
                template_table.c.stage == data.stage, template_table.c.language == data.language,
                template_table.c.product_code.in_([context.get("product_code", ""), "*"]),
                template_table.c.approval_status == "APPROVED",
            ).order_by(template_table.c.sort_order)).mappings().all()
            templates = pack_templates(conn, templates, context, data.language, data.stage)
        templates = [row for row in templates if _condition_matches(row.get("condition_json") or {}, context)]
        for template in templates:
            configured = list(template.get("signers") or [])
            if not context.get("co_borrower") and not context.get("co_borrower_required"):
                configured = [role for role in configured if role != "co_borrower"]
            if not context.get("guarantor") and not context.get("guarantor_required"):
                configured = [role for role in configured if role != "guarantor"]
            template["signers"] = configured
        failures = validate_document_pack(context, templates)
        if not templates:
            for failure in failures:
                if failure.get("code") == "TEMPLATES_MISSING":
                    failure["message"] = (
                        "No approved document templates match product "
                        f"{context.get('product_code') or 'unknown'}, stage {data.stage}, language {data.language}. "
                        "In Masters > Products > PDF templates, configure this product (or All products), "
                        "use the same stage and language, enable Include in PDF pack, save the HTML, "
                        "and have a different Admin approve the saved version."
                    )
        if failures:
            with database("documents").begin() as conn:
                conn.execute(table("documents", "pack_versions").insert().values(
                    application_id=application_id, version=_next_pack_version(application_id), stage=data.stage,
                    language=data.language, status="BLOCKED", validation_report=failures, source_hashes={},
                    created_by=user, created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            audit(user, application_id, "PACK_GENERATION_BLOCKED", request, {"failures": failures})
            detail = {"message": "Document pack validation failed", "failures": failures}
            if diagnostics_enabled():
                detail["diagnostics"] = build_pack_diagnostics(application_id, context, templates,
                    template_values=context.get("template_values") or {}, has_custom_values=bool(collected))
            raise HTTPException(422, detail)
        product = context.get("product") or {}
        from app.modules.documents.services.document_service import sha256_json
        fingerprint = sha256_json({**({"case_data_revision": source_hashes["case_data_revision"]} if source_hashes.get("case_data_revision") else {}), "templates": [(row["id"], row.get("mapping_revision_id"), row.get("signers")) for row in templates],
            "values": context.get("template_values"),
            "font": product.get("telugu_font_path"), "letterhead": product.get("letterhead_html")})
        source_hashes["generation_fingerprint"] = fingerprint
        context["source_hashes"] = source_hashes
        with database("documents").connect() as conn:
            prior = conn.execute(select(pack_table).where(pack_table.c.application_id == application_id,
                pack_table.c.stage == data.stage, pack_table.c.language == data.language)
                .order_by(pack_table.c.version.desc()).limit(1)).mappings().one_or_none()
            if prior and prior["status"] == "GENERATED" and not prior["signing_started_at"] and (
                    prior["source_hashes"] or {}).get("generation_fingerprint") == fingerprint:
                path = storage / (prior["storage_key"] or "")
                if path.is_file() and sha256(path.read_bytes()).hexdigest() == prior["sha256"]:
                    return {"id": prior["id"], "version": prior["version"], "status": "GENERATED",
                            "sha256": prior["sha256"], "page_count": prior["page_count"], "reused": True}
        try:
            rendered = merge_html_templates(templates, context.get("template_values") or {},
                font_path=product.get("telugu_font_path"), letterhead_html=product.get("letterhead_html", ""))
        except PDFRendererUnavailable as exc:
            raise HTTPException(503, {"code": "PDF_RENDERER_UNAVAILABLE", "message": str(exc)}) from exc
        target = table("documents", "pack_versions")
        item_table = table("documents", "pack_items")
        from sqlalchemy.exc import IntegrityError
        path = None
        try:
            with database("documents").begin() as conn:
                latest = conn.execute(select(target).where(target.c.application_id == application_id)
                    .order_by(target.c.version.desc()).limit(1).with_for_update()).mappings().one_or_none()
                if any((h or {}).get("case_data_revision", 0) == source_hashes.get("case_data_revision", 0) for h in conn.execute(select(target.c.source_hashes).where(target.c.application_id == application_id, target.c.signing_started_at.is_not(None))).scalars()):
                    raise HTTPException(409, "Pack regeneration is closed after any e-sign session starts")
                if latest and latest["stage"] == data.stage and latest["language"] == data.language and latest["status"] == "GENERATED" and (latest["source_hashes"] or {}).get("case_data_revision", 0) == source_hashes.get("case_data_revision", 0):
                    old_path = storage / (latest["storage_key"] or "")
                    old_ids = conn.execute(select(item_table.c.template_version_id).where(item_table.c.pack_id == latest["id"])
                        .order_by(item_table.c.first_page)).scalars().all()
                    same_input = (latest["source_hashes"] or {}).get("generation_fingerprint") == fingerprint
                    same_bytes = (not (latest["source_hashes"] or {}).get("generation_fingerprint")
                        and all(row.get("mapping_revision_id") is None for row in templates)
                        and latest["sha256"] == rendered["sha256"] and list(old_ids) == [row["id"] for row in templates])
                    if (same_input or same_bytes) and old_path.is_file() and sha256(old_path.read_bytes()).hexdigest() == latest["sha256"]:
                        return {"id":latest["id"], "version":latest["version"], "status":"GENERATED",
                                "sha256":latest["sha256"], "page_count":latest["page_count"], "reused":True}
                version = (latest["version"] if latest else 0) + 1
                key = f"application-{application_id}-pack-v{version}-{rendered['sha256'][:12]}-{secrets.token_hex(8)}.pdf"
                path = storage / key
                path.write_bytes(rendered["pdf"])
                result = conn.execute(target.insert().values(application_id=application_id, version=version,
                    stage=data.stage, language=data.language, status="GENERATED", storage_key=key,
                    sha256=rendered["sha256"], page_count=rendered["page_count"], validation_report=[],
                    source_hashes=context.get("source_hashes") or {}, created_by=user,
                    created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
                pack_id = result.inserted_primary_key[0]
                by_id = {row["id"]: row for row in templates}
                conn.execute(item_table.insert(), [{"pack_id": pack_id, "doc_code": section["doc_code"],
                    "template_version_id": section["template_version_id"], "first_page": section["first_page"],
                    "page_count": section["page_count"], "condition_snapshot": {
                        "mapping_revision_id": by_id[section["template_version_id"]].get("mapping_revision_id"),
                        "signers": by_id[section["template_version_id"]].get("signers")}}
                    for section in rendered["sections"]])
        except IntegrityError as exc:
            if path is not None:
                path.unlink(missing_ok=True)
            raise HTTPException(409, "Another pack generation completed; refresh and retry") from exc
        audit(user, application_id, "PACK_GENERATED", request, {"pack_id": pack_id, "version": version, "sha256": rendered["sha256"]})
        return {"id": pack_id, "version": version, "status": "GENERATED", "sha256": rendered["sha256"],
                "page_count": rendered["page_count"], "sections": rendered["sections"]}

    @router.get("/applications/{application_id}/packs")
    def list_packs(application_id: int, user: int = Depends(actor_dependency)):
        context_loader(application_id, user)
        target = table("documents", "pack_versions")
        with database("documents").connect() as conn:
            rows = conn.execute(select(target).where(target.c.application_id == application_id).order_by(target.c.version.desc())).mappings().all()
        return {"items": [dict(row) for row in rows]}

    @router.get("/packs/{pack_id}")
    def pack_details(pack_id: int, user: int = Depends(actor_dependency)):
        packs, certs, sessions, signers = (table("documents", name) for name in
            ("pack_versions", "stamp_certificates", "signing_sessions", "signers"))
        with database("documents").connect() as conn:
            pack = conn.execute(select(packs).where(packs.c.id == pack_id)).mappings().one_or_none()
            if not pack: raise HTTPException(404, "Pack not found")
            context_loader(pack["application_id"], user)
            stamps = conn.execute(select(certs).where(certs.c.pack_id == pack_id).order_by(certs.c.id.desc())).mappings().all()
            session_rows = conn.execute(select(sessions).where(sessions.c.pack_id == pack_id).order_by(sessions.c.id.desc())).mappings().all()
            signer_rows = []
            for session in session_rows:
                signer_rows.extend(conn.execute(select(signers).where(signers.c.session_id == session["id"]).order_by(signers.c.signer_order)).mappings().all())
        return {"pack": dict(pack), "stamps": [dict(row) for row in stamps],
            "sessions": [dict(row) for row in session_rows], "signers": [dict(row) for row in signer_rows]}

    @router.get("/packs/{pack_id}/download")
    def download_pack(pack_id: int, user: int = Depends(actor_dependency)):
        target = table("documents", "pack_versions")
        with database("documents").connect() as conn:
            row = conn.execute(select(target).where(target.c.id == pack_id)).mappings().one_or_none()
        if not row:
            raise HTTPException(404, "Pack not found")
        context_loader(row["application_id"], user)
        if not row["storage_key"]:
            raise HTTPException(409, "This pack version is blocked and has no PDF")
        file = storage / Path(row["storage_key"]).name
        if not file.is_file():
            raise HTTPException(404, "Pack file is unavailable")
        return FileResponse(file, media_type="application/pdf", filename=file.name)

    @router.post("/applications/{application_id}/packs/{pack_id}/stamp")
    def request_stamp(application_id: int, pack_id: int, data: StampInput, request: Request, user: int = Depends(actor_dependency)):
        require_ops(user); context_loader(application_id, user)
        packs, certificates = table("documents", "pack_versions"), table("documents", "stamp_certificates")
        with database("documents").connect() as conn:
            pack = conn.execute(select(packs).where(packs.c.id == pack_id, packs.c.application_id == application_id)).mappings().one_or_none()
            existing = conn.execute(select(certificates.c.id).where(certificates.c.application_id == application_id,
                certificates.c.pack_id == pack_id, certificates.c.document_type == data.document_type,
                certificates.c.status == "SUCCESS")).first()
        if existing:
            raise HTTPException(409, "A stamp certificate already exists for this document. View the existing certificate.")
        if pack:
            from app.modules.los.public import current_revision
            if (pack.get("source_hashes") or {}).get("case_data_revision", 0) != current_revision(application_id):
                raise HTTPException(409, "This document pack is outdated. Generate the current documents.")
        if not pack or pack["status"] not in {"GENERATED", "STAMPED"}:
            raise HTTPException(409, "A generated pack is required before e-stamp")
        context = context_loader(application_id, user)
        state_code = context.get("execution_state")
        if not state_code: raise HTTPException(422, "Execution state is required from verified application/KYC data")
        rules = table("documents", "stamp_duty_rules")
        today = datetime.now(timezone.utc).date()
        with database("documents").connect() as conn:
            rule = conn.execute(select(rules).where(rules.c.state_code == state_code,
                rules.c.document_type == data.document_type, rules.c.approval_status == "APPROVED",
                rules.c.effective_from <= today).order_by(rules.c.version.desc()).limit(1)).mappings().one_or_none()
        if not rule or (rule["effective_to"] and rule["effective_to"] < today):
            raise HTTPException(409, "No currently effective approved stamp-duty rule matches the application execution state")
        formula = rule["rule_json"]
        base = Decimal(str(context.get("approved_credit", {}).get("amount") or 0))
        amount = Decimal(str(formula["amount"])) if formula.get("calculation") == "FLAT" else base * Decimal(str(formula["rate_pct"])) / Decimal("100")
        if rule["cap_amount"] is not None: amount = min(amount, Decimal(str(rule["cap_amount"])))
        amount = amount.quantize(Decimal("0.01"))
        purchaser = (context.get("template_values") or {}).get("borrower.full_name") or ""
        if not purchaser: raise HTTPException(422, "Purchaser name is missing from borrower data")
        outcome = (context.get("integration_mock") or {}).get("estamp", "success")
        result = request_estamp({"idempotency_key": f"{application_id}:{pack_id}:{data.document_type}:{rule['id']}",
            "amount": str(amount), "purchaser": purchaser, "state_code": state_code,
            "document_type": data.document_type, "issued_at": datetime.now(timezone.utc).isoformat()}, outcome=outcome)
        cert = result.get("certificate") or {}
        with database("documents").begin() as conn:
            conn.execute(certificates.insert().values(application_id=application_id, pack_id=pack_id,
                document_type=data.document_type, state_code=state_code, status=result["status"],
                certificate_number=cert.get("certificate_number"), amount=amount, purchaser=purchaser,
                issued_at=datetime.now(timezone.utc).replace(tzinfo=None) if cert else None,
                provider_reference=result["reference"], attempt_count=1, response_json={"mode": "MOCK", "status": result["status"]},
                created_by=user, created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        audit(user, application_id, "ESTAMP_" + result["status"], request, {"pack_id": pack_id, "reference": result["reference"], "amount": str(amount)})
        return result

    @router.post("/applications/{application_id}/packs/{pack_id}/signing-sessions", status_code=201)
    def start_signing(application_id: int, pack_id: int, data: SessionInput, request: Request, user: int = Depends(actor_dependency)):
        require_ops(user); context = context_loader(application_id, user)
        packs, certs = table("documents", "pack_versions"), table("documents", "stamp_certificates")
        with database("documents").connect() as conn:
            pack = conn.execute(select(packs).where(packs.c.id == pack_id, packs.c.application_id == application_id)).mappings().one_or_none()
            stamped = conn.execute(select(certs.c.id).where(certs.c.pack_id == pack_id, certs.c.status == "SUCCESS")).first()
        if pack:
            from app.modules.los.public import current_revision
            if (pack.get("source_hashes") or {}).get("case_data_revision", 0) != current_revision(application_id):
                raise HTTPException(409, "This document pack is outdated. Generate the current documents.")
        if not pack or pack["status"] not in {"GENERATED", "STAMPED"}:
            raise HTTPException(409, "Generated pack required")
        if not stamped:
            raise HTTPException(409, "Successful e-stamp must complete before e-sign")
        if pack["signing_started_at"]:
            raise HTTPException(409, "Signing already started; the pack is immutable")
        signer_values = list(context.get("signers") or [])
        if not signer_values or not any(item.get("role") == "borrower" for item in signer_values):
            raise HTTPException(422, "Borrower signer details must be complete in the saved application")
        item_table, template_table = table("documents", "pack_items"), table("documents", "template_versions")
        with database("documents").connect() as conn:
            signer_templates = conn.execute(select(template_table.c.signers).select_from(
                item_table.join(template_table, template_table.c.id == item_table.c.template_version_id)
                ).where(item_table.c.pack_id == pack_id)).scalars().all()
        required_roles = {role for configured in signer_templates for role in (configured or [])}
        configured_roles = {signer.get("role") for signer in signer_values}
        if required_roles - configured_roles:
            raise HTTPException(422, {"message": "Signer details are missing from saved application or company config", "missing_roles": sorted(required_roles - configured_roles)})
        for signer in signer_values:
            if signer["role"] not in {"borrower", "co_borrower", "guarantor", "company"} or not signer["name"]:
                raise HTTPException(422, "Each signer needs a supported role and name")
            if not (signer["mobile"] or signer["email"]):
                raise HTTPException(422, "Each signer needs their own mobile number or email")
            if signer["role"] == "company" and not signer["method"]:
                raise HTTPException(422, "Company signing method must be configured")
        expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=data.expires_in_days)
        payload = {"idempotency_key": f"{application_id}:{pack_id}:{pack['sha256']}", "document_sha256": pack["sha256"],
            "expires_at": expires.isoformat(), "signers": signer_values}
        mock = create_pack_signing_session(payload, outcome=data.outcome)
        target = table("documents", "signing_sessions")
        signer_table = table("documents", "signers")
        with database("documents").begin() as conn:
            inserted = conn.execute(target.insert().values(pack_id=pack_id, provider="MOCK",
                provider_reference=mock["reference"], callback_token_hash=sha256(secrets.token_bytes(32)).hexdigest(),
                status=mock["status"], expires_at=expires, reminder_interval_hours=24, created_by=user,
                created_at=datetime.now(timezone.utc).replace(tzinfo=None), completed_at=datetime.now(timezone.utc).replace(tzinfo=None) if mock["status"] == "SUCCESS" else None,
                signed_sha256=None,
                audit_certificate_json=mock.get("audit_certificate"), consent_json={"captured": True, "mode": "MOCK"}))
            sid = inserted.inserted_primary_key[0]
            conn.execute(signer_table.insert(), [{"session_id": sid, "signer_order": i + 1, "signer_role": signer["role"],
                "full_name": signer["name"], "mobile": signer["mobile"], "email": signer["email"],
                "method": signer["method"], "status": mock["signers"][i]["status"],
                "provider_signer_id": mock["signers"][i]["provider_signer_id"], "sent_at": datetime.now(timezone.utc).replace(tzinfo=None),
                "resend_count": 0, "signature_anchor_json": {}}
                for i, signer in enumerate(signer_values)])
            signed_at = datetime.now(timezone.utc).replace(tzinfo=None) if mock.get("signed_document") else None
            signed_sha = sha256(mock["signed_document"]).hexdigest() if mock.get("signed_document") else None
            signed_key = None
            if mock.get("signed_document"):
                original = (storage / Path(pack["storage_key"]).name).read_bytes()
                signed_pdf = add_mock_signature_stamps(original, signer_values, signed_at.isoformat())
                signed_sha = signed_pdf["sha256"]
                signed_key = f"application-{application_id}-pack-v{pack['version']}-signed-{signed_sha[:12]}.pdf"
                (storage / signed_key).write_bytes(signed_pdf["pdf"])
            if signed_sha:
                conn.execute(target.update().where(target.c.id == sid).values(signed_sha256=signed_sha))
            failed_terminal = mock["status"] in {"DECLINED", "EXPIRED"}
            conn.execute(packs.update().where(packs.c.id == pack_id).values(
                status="SIGNED" if signed_at else "REWORK" if failed_terminal else "SIGNING",
                signing_started_at=datetime.now(timezone.utc).replace(tzinfo=None), signed_at=signed_at,
                signed_sha256=signed_sha, storage_key=signed_key or pack["storage_key"],
                audit_certificate_json=mock.get("audit_certificate")))
        for index, signer in enumerate(signer_values):
            if index == 0:
                send_sign_link({"channel": data.channel, "idempotency_key": f"{mock['reference']}:{index}"})
        if mock["status"] == "SUCCESS":
            borrower = next((item for item in signer_values if item["role"] == "borrower"), None)
            if borrower:
                record_customer_esign_consent(application_id, borrower["name"], mock["reference"])
        audit(user, application_id, "ESIGN_SESSION_STARTED", request, {"pack_id": pack_id, "status": mock["status"], "signer_count": len(signer_values)})
        return {"id": sid, "status": mock["status"], "reference": mock["reference"], "signers": mock["signers"], "expires_at": expires}

    class SignerStatusInput(BaseModel):
        status: str = Field(pattern="^(Viewed|Signed|Declined|Expired)$")
        decline_reason: str | None = Field(default=None, max_length=500)
        ip_address: str | None = Field(default=None, max_length=64)
        device: dict = Field(default_factory=dict)

    @router.post("/sessions/{session_id}/signers/{signer_id}/status")
    def update_signer_status(session_id: int, signer_id: int, data: SignerStatusInput, request: Request, user: int = Depends(actor_dependency)):
        require_ops(user)
        signer_table, session_table, packs = table("documents", "signers"), table("documents", "signing_sessions"), table("documents", "pack_versions")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        borrower_signed_name = None
        signed_reference = None
        with database("documents").begin() as conn:
            row = conn.execute(select(signer_table, session_table.c.status.label("session_status"), session_table.c.pack_id,
                packs.c.application_id, packs.c.source_hashes).select_from(signer_table.join(session_table, session_table.c.id == signer_table.c.session_id)
                .join(packs, packs.c.id == session_table.c.pack_id)).where(signer_table.c.id == signer_id,
                session_table.c.id == session_id).with_for_update()).mappings().one_or_none()
            if not row: raise HTTPException(404, "Signer not found")
            context = context_loader(row["application_id"], user)
            if (row["source_hashes"] or {}).get("case_data_revision", 0) != (context.get("source_hashes") or {}).get("case_data_revision", 0):
                raise HTTPException(409, "This signing session is outdated. Generate and sign the current documents.")
            if row["session_status"] not in {"SENT", "RETRY"}: raise HTTPException(409, "Signing session is not active")
            if data.status == "Declined" and not data.decline_reason: raise HTTPException(422, "Decline reason is required")
            values = {"status": data.status, "ip_address": data.ip_address, "device_json": data.device}
            if data.status == "Viewed": values["viewed_at"] = now
            if data.status == "Signed": values["signed_at"] = now
            if data.status == "Declined": values["decline_reason"] = data.decline_reason
            conn.execute(signer_table.update().where(signer_table.c.id == signer_id).values(**values))
            signer_statuses = conn.execute(select(signer_table.c.status).where(signer_table.c.session_id == session_id)).scalars().all()
            terminal = "SUCCESS" if signer_statuses and all(state in {"Signed", "SIGNED"} for state in signer_statuses) else "DECLINED" if "Declined" in signer_statuses else "EXPIRED" if "Expired" in signer_statuses else None
            next_signer = None
            if data.status == "Signed" and not terminal:
                next_signer = conn.execute(select(signer_table).where(signer_table.c.session_id == session_id,
                    signer_table.c.signer_order == row["signer_order"] + 1, signer_table.c.status == "Locked")).mappings().one_or_none()
                if next_signer:
                    conn.execute(signer_table.update().where(signer_table.c.id == next_signer["id"]).values(
                        status="Sent", sent_at=now))
            if terminal:
                session_values = {"status": terminal, "completed_at": now if terminal == "SUCCESS" else None}
                conn.execute(session_table.update().where(session_table.c.id == session_id).values(**session_values))
                if terminal == "SUCCESS":
                    pack = conn.execute(select(packs).where(packs.c.id == row["pack_id"])).mappings().one()
                    signed_rows = conn.execute(select(signer_table).where(signer_table.c.session_id == session_id).order_by(signer_table.c.signer_order)).mappings().all()
                    borrower = next((signer for signer in signed_rows if signer["signer_role"] == "borrower"), None)
                    borrower_signed_name = borrower["full_name"] if borrower else None
                    signed_reference = f"MOCK-CALLBACK-{session_id}"
                    original = (storage / Path(pack["storage_key"]).name).read_bytes()
                    signed_pdf = add_mock_signature_stamps(original, [{"name": signer["full_name"], "method": signer["method"]} for signer in signed_rows], now.isoformat())
                    signed_key = f"application-{row['application_id']}-pack-v{pack['version']}-signed-{signed_pdf['sha256'][:12]}.pdf"
                    (storage / signed_key).write_bytes(signed_pdf["pdf"])
                    conn.execute(session_table.update().where(session_table.c.id == session_id).values(
                        signed_sha256=signed_pdf["sha256"], audit_certificate_json={"provider_reference": signed_reference, "mock": True}))
                    conn.execute(packs.update().where(packs.c.id == row["pack_id"]).values(status="SIGNED", signed_at=now,
                        signed_sha256=signed_pdf["sha256"], storage_key=signed_key,
                        audit_certificate_json={"provider_reference": signed_reference, "mock": True}))
                else:
                    conn.execute(packs.update().where(packs.c.id == row["pack_id"]).values(status="REWORK" if terminal in {"DECLINED", "EXPIRED"} else "SIGNING"))
            else: terminal = row["session_status"]
        if next_signer:
            send_sign_link({"channel": "SMS", "idempotency_key": f"{session_id}:{next_signer['id']}:sequential"})
        if terminal == "SUCCESS" and borrower_signed_name:
            record_customer_esign_consent(row["application_id"], borrower_signed_name, signed_reference)
        audit(user, row["application_id"], "ESIGN_SIGNER_" + data.status.upper(), request, {"signer_id": signer_id, "session_id": session_id, "session_status": terminal})
        return {"signer_id": signer_id, "status": data.status, "session_status": terminal}

    @router.post("/sessions/{session_id}/cancel")
    def cancel_session(session_id: int, request: Request, user: int = Depends(actor_dependency)):
        require_ops(user)
        sessions, packs = table("documents", "signing_sessions"), table("documents", "pack_versions")
        with database("documents").begin() as conn:
            row = conn.execute(select(sessions, packs.c.application_id, packs.c.id.label("pack_id")).select_from(
                sessions.join(packs, packs.c.id == sessions.c.pack_id)).where(sessions.c.id == session_id).with_for_update()).mappings().one_or_none()
            if not row: raise HTTPException(404, "Signing session not found")
            context_loader(row["application_id"], user)
            if row["status"] not in {"SENT", "RETRY"}: raise HTTPException(409, "Only an active signing session can be cancelled")
            conn.execute(sessions.update().where(sessions.c.id == session_id).values(status="CANCELLED"))
            conn.execute(packs.update().where(packs.c.id == row["pack_id"]).values(status="GENERATED"))
        audit(user, row["application_id"], "ESIGN_SESSION_CANCELLED", request, {"session_id": session_id})
        return {"session_id": session_id, "status": "CANCELLED"}

    @router.post("/signers/{signer_id}/resend")
    def resend(signer_id: int, request: Request, channel: str = "SMS", user: int = Depends(actor_dependency)):
        require_ops(user)
        signer_table, session_table, pack_table = table("documents", "signers"), table("documents", "signing_sessions"), table("documents", "pack_versions")
        with database("documents").connect() as conn:
            row = conn.execute(select(signer_table, session_table.c.id.label("sid"), session_table.c.status.label("session_status"),
                pack_table.c.application_id, pack_table.c.source_hashes).select_from(signer_table.join(session_table, session_table.c.id == signer_table.c.session_id)
                .join(pack_table, pack_table.c.id == session_table.c.pack_id)).where(signer_table.c.id == signer_id)).mappings().one_or_none()
        if not row: raise HTTPException(404, "Signer not found")
        context = context_loader(row["application_id"], user)
        if (row["source_hashes"] or {}).get("case_data_revision", 0) != (context.get("source_hashes") or {}).get("case_data_revision", 0):
            raise HTTPException(409, "This signing session is outdated. Generate and sign the current documents.")
        if row["session_status"] not in {"SENT", "RETRY"}: raise HTTPException(409, "Only an active signing session can be resent")
        send_sign_link({"channel": channel, "idempotency_key": f"{row['sid']}:{signer_id}:{row['resend_count']+1}"})
        with database("documents").begin() as conn:
            conn.execute(signer_table.update().where(signer_table.c.id == signer_id).values(resend_count=row["resend_count"] + 1, sent_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        audit(user, row["application_id"], "ESIGN_LINK_RESENT", request, {"signer_id": signer_id})
        return {"signer_id": signer_id, "status": "QUEUED"}

    return router


def _next_pack_version(application_id):
    target = table("documents", "pack_versions")
    with database("documents").connect() as conn:
        return (conn.execute(select(target.c.version).where(target.c.application_id == application_id).order_by(target.c.version.desc()).limit(1)).scalar_one_or_none() or 0) + 1


def _condition_matches(condition, context):
    if condition.get("active") is False: return False
    if condition.get("internal_only"): return False
    if condition.get("guarantor_exists") and not context.get("guarantor"): return False
    if condition.get("insurance_offered") and not context.get("insurance_offered"): return False
    if condition.get("insurance_opted_out") and context.get("insurance_election") != "OPT_OUT": return False
    if condition.get("insurance_elected") and context.get("insurance_election") != "OPT_IN": return False
    return True
