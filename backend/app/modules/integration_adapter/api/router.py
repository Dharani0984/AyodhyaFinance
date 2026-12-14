"""Provider MOCK controls, masked call viewer, and hashed negative-list APIs."""
import csv
import hashlib
import io
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.modules.integration_adapter.public import (
    get_mock_outcomes, provider_configuration, set_mock_outcome,
)
from app.modules.audit.public import make_event, publish_event
from app.shared.db import database, table

PROVIDERS = {
    "aadhaar": {"success", "mismatch", "failure", "timeout"},
    "pan": {"success", "mismatch", "failure", "timeout"},
    "bank_account": {"success", "mismatch", "failure", "timeout"},
    "credit_bureau": {"pass", "refer", "fail", "mismatch", "failure", "timeout", "retry"},
    "bank_statement": {"success", "mismatch", "failure", "timeout"},
    "cersai": {"success", "match", "failure", "timeout", "disabled"},
}


def mock_outcome_change_allowed(environment, provider_mode):
    return str(environment or "").strip().lower() != "production" and str(provider_mode or "").upper() == "MOCK"


def create_router(actor_dependency, identify):
    router = APIRouter(prefix="/api/integration", tags=["Integration Adapter"])

    def roles(user):
        return {item["code"] for item in identify(user)}

    def require_super_admin(user):
        if "SUPER_ADMIN" not in roles(user):
            raise HTTPException(403, "Testing tools are available to Super Admin only")

    def testing_environment_available():
        return os.getenv("ENVIRONMENT", "").strip().lower() != "production"

    def require_preops_or_admin(user):
        if not roles(user).intersection({"PREOPS", "ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Pre-Ops or Admin access is required")

    def require_admin(user):
        if not roles(user).intersection({"ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Administrator access is required")

    def adapter_table(name):
        """Return adapter storage with a safe, actionable setup error."""
        try:
            return table("integration_adapter", name)
        except RuntimeError as exc:
            raise HTTPException(
                503,
                "Integration Adapter database is not configured. Set "
                "INTEGRATION_ADAPTER_DATABASE_URL in backend/.env and restart FastAPI.",
            ) from exc
        except SQLAlchemyError as exc:
            raise HTTPException(
                503,
                "Integration Adapter database is unavailable or its tables are missing. "
                "Check INTEGRATION_ADAPTER_DATABASE_URL, run "
                "scripts\\migrate.ps1 (migration 0001), then restart FastAPI.",
            ) from exc

    def audit(user, action, entity_id, values):
        role_codes = sorted(row["code"] for row in identify(user))
        publish_event(make_event(event_id=uuid.uuid4().hex, actor_id=user,
            actor_name=f"Employee {user}", actor_role=",".join(role_codes) or "UNKNOWN",
            occurred_at=datetime.now(timezone.utc).isoformat(), module="integration_adapter",
            entity="configuration", entity_id=str(entity_id), action=action, branch_id=None,
            old_value={}, new_value=values))

    class OutcomeInput(BaseModel):
        outcome: str = Field(min_length=2, max_length=32)

    class NegativeListInput(BaseModel):
        match_type: str = Field(pattern="^(PAN|MOBILE)$")
        value: str = Field(min_length=4, max_length=24)
        reason: str = Field(min_length=3, max_length=500)

    @router.get("/mock-control")
    def mock_control(user: int = Depends(actor_dependency)):
        require_super_admin(user)
        if not testing_environment_available():
            return {"available": False, "reason": "Testing tools are disabled in production", "providers": {}}
        configured = get_mock_outcomes()
        provider_configurations = {provider: provider_configuration(provider) for provider in PROVIDERS}
        providers = {provider: {"configuration": provider_configurations[provider],
                           "outcome": configured.get(provider, sorted(outcomes)[0]),
                           "outcomes": sorted(outcomes)}
                for provider, outcomes in PROVIDERS.items() if provider_configurations[provider]["mode"] == "MOCK"}
        available = bool(providers)
        return {"available": available, "reason": None if available else "No providers are configured in MOCK mode",
                "providers": providers}

    @router.put("/mock-control/{provider}")
    def update_mock_control(provider: str, data: OutcomeInput, user: int = Depends(actor_dependency)):
        require_super_admin(user)
        if not testing_environment_available():
            raise HTTPException(409, "Testing-only mock outcomes cannot be changed in production")
        key, outcome = provider.lower(), data.outcome.lower()
        if key not in PROVIDERS or outcome not in PROVIDERS[key]:
            raise HTTPException(422, "Outcome is not supported for this MOCK provider")
        mode = provider_configuration(key)["mode"]
        if mode == "PROD":
            raise HTTPException(409, "Mock outcomes cannot be changed when provider mode is PROD")
        if not mock_outcome_change_allowed(os.getenv("ENVIRONMENT"), mode):
            raise HTTPException(409, "Mock outcomes can only be changed when this provider is in MOCK mode")
        set_mock_outcome(key, outcome)
        controls = table("integration_adapter", "mock_controls")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("integration_adapter").begin() as connection:
            existing = connection.execute(select(controls.c.provider).where(controls.c.provider == key)).first()
            values = {"outcome": outcome, "updated_by": user, "updated_at": now}
            if existing:
                connection.execute(controls.update().where(controls.c.provider == key).values(**values))
            else:
                connection.execute(controls.insert().values(provider=key, **values))
        audit(user, "MOCK_OUTCOME_CHANGED", key, {"provider": key, "outcome": outcome})
        return {"provider": key, "outcome": outcome}

    @router.get("/api-calls")
    def api_calls(limit: int = 100, user: int = Depends(actor_dependency)):
        require_admin(user)
        if not 1 <= limit <= 500:
            raise HTTPException(422, "Limit must be between 1 and 500")
        calls = table("integration_adapter", "api_call_log")
        with database("integration_adapter").connect() as connection:
            rows = connection.execute(select(calls).order_by(calls.c.id.desc()).limit(limit)).mappings().all()
        return {"items": [dict(row) for row in rows], "pii_masked": True}

    @router.get("/negative-list")
    def list_negative_list(user: int = Depends(actor_dependency)):
        require_preops_or_admin(user)
        entries = adapter_table("negative_list")
        with database("integration_adapter").connect() as connection:
            rows = connection.execute(select(entries).where(entries.c.status == "ACTIVE").order_by(entries.c.id.desc())).mappings().all()
        return {"items": [dict(row) for row in rows]}

    @router.post("/negative-list", status_code=201)
    def create_negative_list(data: NegativeListInput, user: int = Depends(actor_dependency)):
        require_admin(user)
        value = data.value.strip().upper()
        if data.match_type == "PAN" and (len(value) != 10 or not value[:5].isalpha() or not value[5:9].isdigit() or not value[9].isalpha()):
            raise HTTPException(422, "PAN must match the valid PAN format")
        if data.match_type == "MOBILE" and (len(value) != 10 or not value.isdigit()):
            raise HTTPException(422, "Mobile must contain exactly 10 digits")
        entries = adapter_table("negative_list")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        row = {"match_type": data.match_type, "value_hash": hashlib.sha256(value.encode()).hexdigest(),
               "value_masked": "***" + value[-4:], "reason": data.reason.strip(), "status": "ACTIVE",
               "created_by": user, "created_at": now, "updated_at": now}
        with database("integration_adapter").begin() as connection:
            result = connection.execute(entries.insert().values(**row))
            row["id"] = result.inserted_primary_key[0]
        audit(user, "NEGATIVE_LIST_ENTRY_CREATED", row["id"], {"match_type": row["match_type"], "value_masked": row["value_masked"]})
        return row

    @router.post("/negative-list/bulk", status_code=201)
    async def bulk_negative_list(file: UploadFile = File(...), user: int = Depends(actor_dependency)):
        require_admin(user)
        if not (file.filename or "").lower().endswith(".csv"):
            raise HTTPException(415, "Upload a CSV with match_type,value,reason columns")
        content = await file.read(1024 * 1024 + 1)
        await file.close()
        if len(content) > 1024 * 1024:
            raise HTTPException(413, "Negative-list CSV must be 1 MB or smaller")
        try:
            rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
        except (UnicodeDecodeError, csv.Error) as exc:
            raise HTTPException(422, "CSV must be valid UTF-8") from exc
        if not rows or not {"match_type", "value", "reason"}.issubset(rows[0]):
            raise HTTPException(422, "CSV requires match_type,value,reason headers")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        entries = adapter_table("negative_list")
        safe_rows = []
        for row in rows:
            match_type, value = row["match_type"].strip().upper(), row["value"].strip().upper()
            if match_type not in {"PAN", "MOBILE"} or not value or not row["reason"].strip():
                raise HTTPException(422, "Every row needs a valid match_type, value, and reason")
            if (match_type == "PAN" and (len(value) != 10 or not value[:5].isalpha() or not value[5:9].isdigit() or not value[9].isalpha())) or (match_type == "MOBILE" and (len(value) != 10 or not value.isdigit())):
                raise HTTPException(422, "CSV contains an invalid PAN or mobile value")
            safe_rows.append({"match_type": match_type, "value_hash": hashlib.sha256(value.encode()).hexdigest(),
                "value_masked": "***" + value[-4:], "reason": row["reason"].strip()[:500], "status": "ACTIVE",
                "created_by": user, "created_at": now, "updated_at": now})
        with database("integration_adapter").begin() as connection:
            connection.execute(entries.insert(), safe_rows)
        audit(user, "NEGATIVE_LIST_BULK_CREATED", "bulk", {"created": len(safe_rows)})
        return {"created": len(safe_rows), "values_stored": "SHA-256 only"}

    @router.delete("/negative-list/{entry_id}")
    def remove_negative_list(entry_id: int, user: int = Depends(actor_dependency)):
        require_admin(user)
        entries = adapter_table("negative_list")
        with database("integration_adapter").begin() as connection:
            changed = connection.execute(entries.update().where(entries.c.id == entry_id,
                entries.c.status == "ACTIVE").values(status="INACTIVE", updated_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        if not changed.rowcount:
            raise HTTPException(404, "Negative-list entry not found")
        audit(user, "NEGATIVE_LIST_ENTRY_REMOVED", entry_id, {"status": "INACTIVE"})
        return {"status": "INACTIVE"}

    return router
