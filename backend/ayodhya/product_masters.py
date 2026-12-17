"""Versioned product, charge and document checklist masters."""
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
import uuid

from app.modules.audit.public import make_event, publish_event
from app.modules.product_policy.public import publish_snapshot
from app.shared.rule_registry import normalize_document_code


DRAFT = "DRAFT_PENDING_APPROVAL"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
SUPERSEDED = "SUPERSEDED"
MAKERS = {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"}
CHECKERS = {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"}


def create_product_master_router(database, table, actor_dependency, identify):
    router = APIRouter(prefix="/api/masters", tags=["Product and Lending Masters"])
    now = lambda: datetime.now(timezone.utc).replace(tzinfo=None)

    class DecisionInput(BaseModel):
        remarks: str = Field(default="", max_length=500)

    def require_role(user, allowed):
        codes = {row["code"] for row in identify(user)}
        if not codes.intersection(allowed):
            raise HTTPException(403, "Product master access denied")

    def read_table(name):
        return table("los", name)

    def row_dict(row):
        return {key: row[key] for key in row.keys()}

    def audit_master(user, entity, entity_id, action, old_value=None, new_value=None):
        if entity in {"product", "charge"}:
            resource_table = read_table("product_versions" if entity == "product" else "charge_versions")
            if new_value is None or "version" not in new_value:
                with database("los").connect() as connection:
                    snapshot = connection.execute(select(resource_table).where(resource_table.c.id == entity_id)).mappings().one_or_none()
                if snapshot is not None:
                    new_value = row_dict(snapshot)
            if new_value:
                publish_snapshot(entity, new_value)
        roles = ",".join(sorted({item["code"] for item in identify(user)})) or "UNKNOWN"
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user, actor_name=f"Employee {user}",
            actor_role=roles, occurred_at=now().isoformat(), module="product_policy", entity=entity,
            entity_id=str(entity_id), action=action, old_value=old_value, new_value=new_value))

    def check_date_window(start, end):
        if end and end < start:
            raise HTTPException(422, "Effective-to date must be on or after effective-from date")

    class ProductInput(BaseModel):
        product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
        sub_product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
        product_name: str = Field(min_length=2, max_length=120)
        category: str = Field(pattern="^(SECURED|UNSECURED|VEHICLE|REVOLVING)$")
        rate_min_pa: Decimal | None = Field(default=None, ge=0, le=1000)
        rate_max_pa: Decimal | None = Field(default=None, ge=0, le=1000)
        interest_min_per_100_month: Decimal | None = Field(default=None, ge=0, le=1000)
        interest_max_per_100_month: Decimal | None = Field(default=None, ge=0, le=1000)
        amount_min: Decimal | None = Field(default=None, ge=0)
        amount_max: Decimal | None = Field(default=None, ge=0)
        tenure_min: int | None = Field(default=None, ge=1)
        tenure_max: int | None = Field(default=None, ge=1)
        tenure_unit: str | None = Field(default=None, max_length=16)
        tenure_min_unit: str | None = Field(default=None, max_length=16)
        tenure_max_unit: str | None = Field(default=None, max_length=16)
        tenure_type: str | None = Field(default=None, max_length=32)
        repayment_type: str = Field(pattern="^(EMI|BULLET|INTEREST_ONLY|BNPL)$")
        effective_from: date
        effective_to: date | None = None
        configuration: dict[str, object] = Field(default_factory=dict)
        change_reason: str = Field(min_length=5, max_length=500)

        @model_validator(mode="after")
        def validate_ranges(self):
            for lower, upper, label in ((self.rate_min_pa, self.rate_max_pa, "rate"),
                (self.interest_min_per_100_month, self.interest_max_per_100_month, "interest per ₹100"),
                (self.amount_min, self.amount_max, "amount")):
                if lower is not None and upper is not None and upper < lower:
                    raise ValueError(f"Maximum {label} must be greater than or equal to minimum {label}")
            if self.amount_min is not None and self.amount_min <= 0:
                raise ValueError("Minimum amount must be greater than zero")
            min_unit = self.tenure_min_unit or self.tenure_unit
            max_unit = self.tenure_max_unit or self.tenure_unit
            if self.tenure_min is not None and self.tenure_max is not None and min_unit == max_unit and self.tenure_max < self.tenure_min:
                raise ValueError("Maximum tenure must be greater than or equal to minimum tenure")
            check_date_window(self.effective_from, self.effective_to)
            if (self.tenure_min is not None and not self.tenure_min_unit) or (self.tenure_max is not None and not self.tenure_max_unit):
                raise ValueError("Set a unit for each configured tenure bound")
            return self

    def product_values(data, user, version):
        config = dict(data.configuration)
        config.update({"product_name": data.product_name, "category": data.category,
            "rate_min_pa": float(data.rate_min_pa) if data.rate_min_pa is not None else None,
            "rate_max_pa": float(data.rate_max_pa) if data.rate_max_pa is not None else None,
            "interest_min_per_100_month": float(data.interest_min_per_100_month) if data.interest_min_per_100_month is not None else None,
            "interest_max_per_100_month": float(data.interest_max_per_100_month) if data.interest_max_per_100_month is not None else None,
            "amount_min": float(data.amount_min) if data.amount_min is not None else None,
            "amount_max": float(data.amount_max) if data.amount_max is not None else None,
            "tenure_min": data.tenure_min, "tenure_max": data.tenure_max,
            "tenure_min_unit": data.tenure_min_unit, "tenure_max_unit": data.tenure_max_unit,
            "tenure_type": data.tenure_type, "repayment_type": data.repayment_type,
            "policy_limits_pending": True, "workflow_requirements_pending_business_approval": True})
        return {"product_code": data.product_code, "sub_product_code": data.sub_product_code,
            "product_name": data.product_name, "category": data.category, "rate_min_pa": data.rate_min_pa,
            "rate_max_pa": data.rate_max_pa, "interest_min_per_100_month": data.interest_min_per_100_month,
            "interest_max_per_100_month": data.interest_max_per_100_month, "amount_min": data.amount_min,
            "amount_max": data.amount_max, "tenure_min": data.tenure_min, "tenure_max": data.tenure_max,
            "tenure_unit": data.tenure_unit, "tenure_min_unit": data.tenure_min_unit,
            "tenure_max_unit": data.tenure_max_unit, "tenure_type": data.tenure_type,
            "repayment_type": data.repayment_type, "effective_from": data.effective_from,
            "effective_to": data.effective_to, "configuration": config, "version": version,
            "published_at": None, "approval_status": DRAFT, "created_by": user,
            "approved_by": None, "approved_at": None, "decision_reason": data.change_reason,
            "is_active": True}

    def product_mappings(connection, product_id):
        charge_map, charge = read_table("product_charge_mappings"), read_table("charge_versions")
        doc_map, doc = read_table("product_document_mappings"), read_table("document_checklist_versions")
        charges = connection.execute(select(charge_map.c.charge_version_id, charge_map.c.is_applicable,
            charge.c.charge_code, charge.c.name, charge.c.version, charge.c.status).select_from(
                charge_map.join(charge, charge.c.id == charge_map.c.charge_version_id)
            ).where(charge_map.c.product_version_id == product_id).order_by(charge.c.charge_code)).mappings().all()
        docs = connection.execute(select(doc_map.c.document_version_id, doc_map.c.needs_review,
            doc.c.document_type, doc.c.name, doc.c.version, doc.c.status, doc.c.mandatory).select_from(
                doc_map.join(doc, doc.c.id == doc_map.c.document_version_id)
            ).where(doc_map.c.product_version_id == product_id).order_by(doc.c.document_type)).mappings().all()
        return {"charges": [dict(x) for x in charges], "documents": [dict(x) for x in docs]}

    def effective_product_ids(rows, day):
        effective_ids = {}
        for product in sorted(rows, key=lambda row: row["version"], reverse=True):
            if (product["is_active"] and product["approval_status"] == APPROVED and product["published_at"]
                and product["effective_from"] <= day and (not product["effective_to"] or product["effective_to"] >= day)):
                effective_ids.setdefault((product["product_code"], product["sub_product_code"]), product["id"])
        return set(effective_ids.values())

    @router.get("/products")
    def list_products(user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        products = read_table("product_versions")
        with database("los").connect() as connection:
            rows = connection.execute(select(products).order_by(products.c.product_code, products.c.sub_product_code,
                products.c.version.desc())).mappings().all()
        effective = effective_product_ids(rows, date.today())
        return {"items": [{**row_dict(row), "is_effective": row["id"] in effective} for row in rows]}

    @router.get("/products/{product_code}/{sub_product_code}/history")
    def product_history(product_code: str, sub_product_code: str, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        products = read_table("product_versions")
        with database("los").connect() as connection:
            rows = connection.execute(select(products).where(products.c.product_code == product_code,
                products.c.sub_product_code == sub_product_code).order_by(products.c.version.desc())).mappings().all()
        return {"items": [row_dict(x) for x in rows]}

    @router.post("/products", status_code=201)
    def create_product(data: ProductInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        products = read_table("product_versions")
        with database("los").begin() as connection:
            version = connection.scalar(select(func.max(products.c.version)).where(products.c.product_code == data.product_code,
                products.c.sub_product_code == data.sub_product_code)) or 0
            result = connection.execute(products.insert().values(**product_values(data, user, version + 1)))
            row = connection.execute(select(products).where(products.c.id == result.inserted_primary_key[0])).mappings().one()
        audit_master(user, "product", row["id"], "CREATE", new_value=row_dict(row))
        return row_dict(row)

    @router.put("/products/{version_id}")
    def revise_product(version_id: int, data: ProductInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        products, charge_map, doc_map = read_table("product_versions"), read_table("product_charge_mappings"), read_table("product_document_mappings")
        with database("los").begin() as connection:
            source = connection.execute(select(products).where(products.c.id == version_id)).mappings().one_or_none()
            if source is None:
                raise HTTPException(404, "Product version not found")
            if (source["product_code"], source["sub_product_code"]) != (data.product_code, data.sub_product_code):
                raise HTTPException(422, "A product version cannot be reassigned to another product code")
            version = connection.scalar(select(func.max(products.c.version)).where(products.c.product_code == data.product_code,
                products.c.sub_product_code == data.sub_product_code)) or source["version"]
            values = product_values(data, user, version + 1)
            result = connection.execute(products.insert().values(**values))
            new_id = result.inserted_primary_key[0]
            connection.execute(products.update().where(products.c.id == version_id,
                products.c.approval_status == DRAFT).values(approval_status=SUPERSEDED))
            copied_charges = []
            for mapping in connection.execute(select(charge_map).where(charge_map.c.product_version_id == version_id)).mappings():
                item = {"charge_version_id": mapping["charge_version_id"], "is_applicable": mapping["is_applicable"]}
                copied_charges.append(item)
                connection.execute(charge_map.insert().values(product_version_id=new_id, **item, created_at=now()))
            for mapping in connection.execute(select(doc_map).where(doc_map.c.product_version_id == version_id)).mappings():
                connection.execute(doc_map.insert().values(product_version_id=new_id,
                    document_version_id=mapping["document_version_id"], needs_review=mapping["needs_review"], created_at=now()))
            row = connection.execute(select(products).where(products.c.id == new_id)).mappings().one()
        audit_master(user, "product", row["id"], "UPDATE", old_value={"source_version_id": version_id}, new_value=row_dict(row))
        publish_snapshot("charge_mappings", {"product_version_id": row["id"], "items": copied_charges})
        return row_dict(row)

    @router.delete("/products/{version_id}")
    def deactivate_product(version_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        products = read_table("product_versions")
        with database("los").begin() as connection:
            result = connection.execute(products.update().where(products.c.id == version_id,
                products.c.is_active.is_(True)).values(is_active=False, decision_reason="Deactivated by product administrator"))
            if result.rowcount != 1:
                raise HTTPException(404, "Active product version not found")
        audit_master(user, "product", version_id, "DELETE", new_value={"is_active": False})
        return {"id": version_id, "is_active": False}

    @router.post("/products/{version_id}/approve")
    def approve_product(version_id: int, data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        products = read_table("product_versions")
        with database("los").begin() as connection:
            row = connection.execute(select(products).where(products.c.id == version_id).with_for_update()).mappings().one_or_none()
            if row is None:
                raise HTTPException(404, "Product version not found")
            if row["approval_status"] != DRAFT or not row["is_active"]:
                raise HTTPException(409, "Only pending product versions can be approved")
            if row["created_by"] is not None and row["created_by"] == user:
                raise HTTPException(409, "Maker and checker must be different employees")
            required = ["category", "rate_min_pa", "rate_max_pa", "interest_min_per_100_month",
                "interest_max_per_100_month", "amount_min", "amount_max", "repayment_type", "tenure_type"]
            if any(row[key] is None for key in required):
                raise HTTPException(422, "Complete every product value before approval")
            if row["tenure_type"] not in {"UNTIL_GOLD_REDEMPTION", "DRAWDOWN_TERM"} and (row["tenure_min"] is None and row["tenure_max"] is None):
                if row["tenure_type"] != "FLEXIBLE":
                    raise HTTPException(422, "Enter at least one tenure bound or select a non-standard tenure type")
            charge_map, charges = read_table("product_charge_mappings"), read_table("charge_versions")
            document_map, documents = read_table("product_document_mappings"), read_table("document_checklist_versions")
            applicable_charges = connection.execute(select(charges.c.charge_code, charges.c.name, charges.c.status).select_from(
                charge_map.join(charges, charges.c.id == charge_map.c.charge_version_id)
            ).where(charge_map.c.product_version_id == version_id, charge_map.c.is_applicable.is_(True))).mappings().all()
            mapped_documents = connection.execute(select(documents.c.name, documents.c.status, documents.c.document_type,
                documents.c.effective_from, documents.c.effective_to, documents.c.allowed_formats,
                documents.c.max_size_mb).select_from(
                document_map.join(documents, documents.c.id == document_map.c.document_version_id)
            ).where(document_map.c.product_version_id == version_id)).mappings().all()
            if not applicable_charges:
                raise HTTPException(409, "Select at least one applicable charge for this product")
            pending_charges = [item["name"] for item in applicable_charges if item["status"] != APPROVED]
            if pending_charges:
                raise HTTPException(409, "Approve these selected charges first: " + ", ".join(pending_charges))
            if not mapped_documents:
                raise HTTPException(409, "Select the required approved document checklist for this product")
            pending_documents = [item["name"] for item in mapped_documents if item["status"] != APPROVED]
            if pending_documents:
                raise HTTPException(409, "Approve these selected document checklist items first: " + ", ".join(pending_documents))
            configuration = dict(row["configuration"] or {})
            effective_day = max(date.today(), row["effective_from"])
            unavailable = [item["name"] for item in mapped_documents
                if item["effective_from"] > effective_day
                or (item["effective_to"] and item["effective_to"] < effective_day)
                or not item["allowed_formats"] or not item["max_size_mb"] or item["max_size_mb"] <= 0]
            if unavailable:
                raise HTTPException(409, "Correct effective dates or upload limits for: " + ", ".join(unavailable))
            mapped_codes = {normalize_document_code(item["document_type"]) for item in mapped_documents}
            if len(mapped_codes) != len(mapped_documents):
                raise HTTPException(409, "Select only one checklist version per document category")
            missing = sorted({normalize_document_code(code) for code in configuration.get("required_documents") or []} - mapped_codes)
            if missing:
                raise HTTPException(409, "Map all mandatory product documents before publishing: " + ", ".join(missing))
            configuration["policy_limits_pending"] = False
            configuration["workflow_requirements_pending_business_approval"] = False
            stamp = now()
            connection.execute(products.update().where(products.c.id == version_id).values(
                approval_status=APPROVED, approved_by=user, approved_at=stamp, published_at=stamp,
                decision_reason=data.remarks or row["decision_reason"], configuration=configuration))
            approved = row_dict(connection.execute(select(products).where(products.c.id == version_id)).mappings().one())
        audit_master(user, "product", version_id, "APPROVE_PUBLISH", old_value={"approval_status": DRAFT}, new_value=approved)
        return approved

    @router.post("/products/{version_id}/reject")
    def reject_product(version_id: int, data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        return decide_version("product_versions", version_id, data.remarks, user, False)

    @router.get("/products/{version_id}/mappings")
    def get_product_mappings(version_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        products = read_table("product_versions")
        with database("los").connect() as connection:
            if not connection.scalar(select(products.c.id).where(products.c.id == version_id)):
                raise HTTPException(404, "Product version not found")
            return product_mappings(connection, version_id)

    class ChargeMappingsInput(BaseModel):
        items: list[dict] = Field(max_length=200)

    @router.put("/products/{version_id}/charges")
    def set_product_charges(version_id: int, data: ChargeMappingsInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        products, mappings, charges = read_table("product_versions"), read_table("product_charge_mappings"), read_table("charge_versions")
        with database("los").begin() as connection:
            product = connection.execute(select(products).where(products.c.id == version_id).with_for_update()).mappings().one_or_none()
            if product is None: raise HTTPException(404, "Product version not found")
            if product["approval_status"] != DRAFT or not product["is_active"]: raise HTTPException(409, "Only a product draft can be edited")
            connection.execute(mappings.delete().where(mappings.c.product_version_id == version_id))
            for item in data.items:
                charge_id = item.get("charge_version_id")
                if not isinstance(charge_id, int) or not connection.scalar(select(charges.c.id).where(charges.c.id == charge_id)):
                    raise HTTPException(422, "Each charge mapping needs an existing charge version")
                connection.execute(mappings.insert().values(product_version_id=version_id, charge_version_id=charge_id,
                    is_applicable=bool(item.get("is_applicable", True)), created_at=now()))
        publish_snapshot("charge_mappings", {"product_version_id": version_id, "items": data.items})
        return {"product_version_id": version_id, "items": data.items}

    class DocumentMappingsInput(BaseModel):
        items: list[dict] = Field(max_length=300)

    @router.put("/products/{version_id}/documents")
    def set_product_documents(version_id: int, data: DocumentMappingsInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        products, mappings, documents = read_table("product_versions"), read_table("product_document_mappings"), read_table("document_checklist_versions")
        with database("los").begin() as connection:
            product = connection.execute(select(products).where(products.c.id == version_id).with_for_update()).mappings().one_or_none()
            if product is None: raise HTTPException(404, "Product version not found")
            if product["approval_status"] != DRAFT or not product["is_active"]: raise HTTPException(409, "Only a product draft can be edited")
            selected_codes = set()
            for item in data.items:
                document_id = item.get("document_version_id")
                doc = connection.execute(select(documents).where(documents.c.id == document_id)).mappings().one_or_none() if type(document_id) is int else None
                if doc is None:
                    raise HTTPException(422, "Each document mapping needs an existing checklist version")
                if doc["status"] not in {DRAFT, APPROVED}:
                    raise HTTPException(422, f'{doc["name"]} is not an approved or pending checklist version')
                code = normalize_document_code(doc["document_type"])
                if code in selected_codes:
                    raise HTTPException(422, f'Select only one checklist version for {doc["name"]}')
                selected_codes.add(code)
            connection.execute(mappings.delete().where(mappings.c.product_version_id == version_id))
            for item in data.items:
                connection.execute(mappings.insert().values(product_version_id=version_id, document_version_id=item["document_version_id"],
                    needs_review=bool(item.get("needs_review", False)), created_at=now()))
        audit_master(user, "product_document_mapping", version_id, "UPDATE", new_value={"items": data.items})
        return {"product_version_id": version_id, "items": data.items}

    def decide_version(table_name, version_id, remarks, user, approve):
        target = read_table(table_name)
        with database("los").begin() as connection:
            row = connection.execute(select(target).where(target.c.id == version_id)).mappings().one_or_none()
            if row is None: raise HTTPException(404, "Master version not found")
            if row["status"] != DRAFT: raise HTTPException(409, "Only pending master versions can be rejected")
            if row["created_by"] is not None and row["created_by"] == user:
                raise HTTPException(409, "Maker and checker must be different employees")
            if not remarks.strip(): raise HTTPException(422, "Enter approval or rejection remarks")
            connection.execute(target.update().where(target.c.id == version_id).values(
                status=APPROVED if approve else REJECTED, approved_by=user, approved_at=now(), change_reason=remarks))
            decided = row_dict(connection.execute(select(target).where(target.c.id == version_id)).mappings().one())
        audit_master(user, "charge" if table_name == "charge_versions" else "document_checklist", version_id,
            "APPROVE" if approve else "REJECT", old_value={"status": DRAFT}, new_value=decided)
        return decided

    @router.get("/charges")
    def list_charges(user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        charges = read_table("charge_versions")
        with database("los").connect() as connection:
            rows = connection.execute(select(charges).order_by(charges.c.charge_code, charges.c.version.desc())).mappings().all()
        return {"items": [row_dict(x) for x in rows]}

    @router.get("/charges/{charge_code}/history")
    def charge_history(charge_code: str, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        charges = read_table("charge_versions")
        with database("los").connect() as connection:
            rows = connection.execute(select(charges).where(charges.c.charge_code == charge_code).order_by(charges.c.version.desc())).mappings().all()
        return {"items": [row_dict(x) for x in rows]}

    class ChargeInput(BaseModel):
        charge_code: str = Field(min_length=2, max_length=48, pattern="^[A-Z][A-Z0-9_]*$")
        name: str = Field(min_length=2, max_length=160)
        calc_type: str = Field(pattern="^(PERCENT|FLAT|ACTUALS|PER_EVENT|PERCENT_PER_MONTH)$")
        value: Decimal | None = Field(default=None, ge=0)
        gst_applicable: bool
        gst_inclusive: bool
        payable_stage: str = Field(pattern="^(DISBURSAL_DEDUCTION|EVENT|CLOSURE)$")
        refundable: bool
        max_cap: Decimal | None = Field(default=None, ge=0)
        rules: dict[str, object] = Field(default_factory=dict)
        description: str | None = Field(default=None, max_length=500)
        effective_from: date
        effective_to: date | None = None
        change_reason: str = Field(min_length=5, max_length=500)

        @model_validator(mode="after")
        def valid_amount(self):
            if self.calc_type != "ACTUALS" and self.value is None:
                raise ValueError("Set a value unless this is an ACTUALS charge")
            check_date_window(self.effective_from, self.effective_to)
            return self

    def next_version(connection, target, key_column, key_value):
        return (connection.scalar(select(func.max(target.c.version)).where(key_column == key_value)) or 0) + 1

    def charge_values(data, user, version):
        return {"charge_code": data.charge_code, "version": version, "name": data.name, "calc_type": data.calc_type,
            "value": data.value, "gst_applicable": data.gst_applicable, "gst_inclusive": data.gst_inclusive,
            "payable_stage": data.payable_stage, "refundable": data.refundable, "max_cap": data.max_cap,
            "rules": data.rules, "description": data.description, "status": DRAFT,
            "effective_from": data.effective_from, "effective_to": data.effective_to,
            "change_reason": data.change_reason, "created_by": user, "approved_by": None, "approved_at": None, "created_at": now()}

    @router.post("/charges", status_code=201)
    def create_charge(data: ChargeInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        target = read_table("charge_versions")
        with database("los").begin() as connection:
            values = charge_values(data, user, next_version(connection, target, target.c.charge_code, data.charge_code))
            result = connection.execute(target.insert().values(**values))
            created = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "charge", created["id"], "CREATE", new_value=created)
        return created

    @router.put("/charges/{version_id}")
    def revise_charge(version_id: int, data: ChargeInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        target = read_table("charge_versions")
        with database("los").begin() as connection:
            source = connection.execute(select(target).where(target.c.id == version_id)).mappings().one_or_none()
            if source is None: raise HTTPException(404, "Charge version not found")
            if source["charge_code"] != data.charge_code: raise HTTPException(422, "Charge code cannot change across versions")
            values = charge_values(data, user, next_version(connection, target, target.c.charge_code, data.charge_code))
            result = connection.execute(target.insert().values(**values))
            if source["status"] == DRAFT:
                connection.execute(target.update().where(target.c.id == version_id).values(status=SUPERSEDED))
            revised = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "charge", revised["id"], "UPDATE", old_value={"source_version_id": version_id}, new_value=revised)
        return revised

    @router.delete("/charges/{version_id}")
    def deactivate_charge(version_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        target = read_table("charge_versions")
        with database("los").begin() as connection:
            result = connection.execute(target.update().where(target.c.id == version_id,
                target.c.status != "INACTIVE").values(status="INACTIVE"))
            if not result.rowcount: raise HTTPException(404, "Charge version not found")
        audit_master(user, "charge", version_id, "DELETE", new_value={"status": "INACTIVE"})
        return {"id": version_id, "status": "INACTIVE"}

    @router.post("/charges/{version_id}/approve")
    def approve_charge(version_id: int, data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        return decide_version("charge_versions", version_id, data.remarks or "Approved", user, True)

    @router.post("/charges/{version_id}/reject")
    def reject_charge(version_id: int, data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        return decide_version("charge_versions", version_id, data.remarks, user, False)

    class DocumentInput(BaseModel):
        document_type: str = Field(min_length=2, max_length=48, pattern="^[A-Z][A-Z0-9_]*$")
        name: str = Field(min_length=2, max_length=180)
        mandatory: bool
        applicant_type: str = Field(min_length=2, max_length=24)
        allowed_formats: list[str] = Field(min_length=1, max_length=20)
        max_size_mb: Decimal = Field(gt=0, le=1000)
        needs_review: bool = False
        effective_from: date
        effective_to: date | None = None
        change_reason: str = Field(min_length=5, max_length=500)

        @model_validator(mode="after")
        def validate_document(self):
            allowed = {"pdf", "jpg", "jpeg", "png", "tif", "tiff", "doc", "docx", "xls", "xlsx"}
            self.allowed_formats = [x.lower().lstrip(".") for x in self.allowed_formats]
            if any(x not in allowed for x in self.allowed_formats):
                raise ValueError("Unsupported document file format")
            check_date_window(self.effective_from, self.effective_to)
            return self

    def document_values(data, user, version):
        return {"document_type": data.document_type, "version": version, "name": data.name,
            "mandatory": data.mandatory, "applicant_type": data.applicant_type.upper(),
            "allowed_formats": data.allowed_formats, "max_size_mb": data.max_size_mb,
            "needs_review": data.needs_review, "status": DRAFT, "effective_from": data.effective_from,
            "effective_to": data.effective_to, "change_reason": data.change_reason,
            "created_by": user, "approved_by": None, "approved_at": None, "created_at": now()}

    @router.get("/documents")
    def list_documents(user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        documents = read_table("document_checklist_versions")
        products, mappings = read_table("product_versions"), read_table("product_document_mappings")
        day = date.today()
        with database("los").connect() as connection:
            rows = connection.execute(select(documents).order_by(documents.c.document_type, documents.c.version.desc())).mappings().all()
            product_rows = connection.execute(select(products).order_by(products.c.version.desc())).mappings().all()
            effective_ids = effective_product_ids(product_rows, day)
            links = connection.execute(select(mappings.c.document_version_id, mappings.c.product_version_id,
                products.c.product_code, products.c.sub_product_code, products.c.product_name,
                products.c.version, products.c.approval_status, products.c.is_active).select_from(
                mappings.join(products, products.c.id == mappings.c.product_version_id))).mappings().all()
        by_document = {}
        documents_by_id = {row["id"]: row for row in rows}
        for link in links:
            item = dict(link)
            item["effective"] = item["product_version_id"] in effective_ids
            doc = documents_by_id[item["document_version_id"]]
            item["upload_available"] = bool(item["effective"] and doc["status"] == APPROVED
                and doc["effective_from"] <= day and (not doc["effective_to"] or doc["effective_to"] >= day)
                and doc["allowed_formats"] and doc["max_size_mb"] and doc["max_size_mb"] > 0)
            by_document.setdefault(item.pop("document_version_id"), []).append(item)
        return {"items": [{**row_dict(row), "mapped_products": by_document.get(row["id"], [])} for row in rows]}

    @router.get("/documents/{document_type}/history")
    def document_history(document_type: str, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        documents = read_table("document_checklist_versions")
        with database("los").connect() as connection:
            rows = connection.execute(select(documents).where(documents.c.document_type == document_type).order_by(documents.c.version.desc())).mappings().all()
        return {"items": [row_dict(x) for x in rows]}

    @router.post("/documents", status_code=201)
    def create_document(data: DocumentInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        target = read_table("document_checklist_versions")
        with database("los").begin() as connection:
            version = next_version(connection, target, target.c.document_type, data.document_type)
            result = connection.execute(target.insert().values(**document_values(data, user, version)))
            created = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "document_checklist", created["id"], "CREATE", new_value=created)
        return created

    @router.put("/documents/{version_id}")
    def revise_document(version_id: int, data: DocumentInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        target = read_table("document_checklist_versions")
        with database("los").begin() as connection:
            source = connection.execute(select(target).where(target.c.id == version_id)).mappings().one_or_none()
            if source is None: raise HTTPException(404, "Document checklist version not found")
            if source["document_type"] != data.document_type: raise HTTPException(422, "Document type cannot change across versions")
            version = next_version(connection, target, target.c.document_type, data.document_type)
            result = connection.execute(target.insert().values(**document_values(data, user, version)))
            if source["status"] == DRAFT:
                connection.execute(target.update().where(target.c.id == version_id).values(status=SUPERSEDED))
            revised = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "document_checklist", revised["id"], "UPDATE", old_value={"source_version_id": version_id}, new_value=revised)
        return revised

    @router.delete("/documents/{version_id}")
    def deactivate_document(version_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS)
        target = read_table("document_checklist_versions")
        with database("los").begin() as connection:
            result = connection.execute(target.update().where(target.c.id == version_id,
                target.c.status != "INACTIVE").values(status="INACTIVE"))
            if not result.rowcount: raise HTTPException(404, "Document checklist version not found")
        audit_master(user, "document_checklist", version_id, "DELETE", new_value={"status":"INACTIVE"})
        return {"id": version_id, "status": "INACTIVE"}

    @router.post("/documents/{version_id}/approve")
    def approve_document(version_id: int, data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        return decide_version("document_checklist_versions", version_id, data.remarks or "Approved", user, True)

    @router.post("/documents/{version_id}/reject")
    def reject_document(version_id: int, data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        return decide_version("document_checklist_versions", version_id, data.remarks, user, False)

    return router
