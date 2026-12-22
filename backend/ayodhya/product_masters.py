"""Versioned product, charge and document checklist masters."""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
import uuid

from app.modules.audit.public import make_event, publish_event
from app.modules.product_policy.public import publish_snapshot
from app.shared.rule_registry import normalize_document_code
from app.shared.product_document_mapping import mapped_document_rows, mapping_revision, master_applies


DRAFT = "DRAFT_PENDING_APPROVAL"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
SUPERSEDED = "SUPERSEDED"
MAKERS = {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"}
CHECKERS = {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"}
MASTER_ADMINS = {"SUPER_ADMIN", "ADMIN"}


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

    class DirectChargeMapping(BaseModel):
        charge_version_id: int = Field(gt=0)
        is_applicable: bool = True

    class DirectDocumentMapping(BaseModel):
        document_version_id: int = Field(gt=0)
        needs_review: bool = False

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
        effective_from: date = Field(default_factory=date.today)
        effective_to: date | None = None
        configuration: dict[str, object] = Field(default_factory=dict)
        charge_items: list[DirectChargeMapping] | None = Field(default=None, max_length=200)
        document_items: list[DirectDocumentMapping] | None = Field(default=None, max_length=300)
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
        products = read_table("product_versions")
        product = connection.execute(select(products).where(products.c.id == product_id)).mappings().one()
        charges = connection.execute(select(charge_map.c.charge_version_id, charge_map.c.is_applicable,
            charge.c.charge_code, charge.c.name, charge.c.version, charge.c.status).select_from(
                charge_map.join(charge, charge.c.id == charge_map.c.charge_version_id)
            ).where(charge_map.c.product_version_id == product_id).order_by(charge.c.charge_code)).mappings().all()
        docs = mapped_document_rows(connection, read_table, product, date.today())
        return {"charges": [dict(x) for x in charges], "documents": docs,
            "independent_mapping": mapping_revision(connection, read_table, product["product_code"], product["sub_product_code"], date.today()) is not None}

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
    def revise_product(version_id: int, data: ProductInput, user: int = Depends(actor_dependency), direct: bool = False):
        require_role(user, MASTER_ADMINS if direct else MAKERS)
        products, charge_map, doc_map = read_table("product_versions"), read_table("product_charge_mappings"), read_table("product_document_mappings")
        with database("los").begin() as connection:
            source = connection.execute(select(products).where(products.c.id == version_id)).mappings().one_or_none()
            if source is None:
                raise HTTPException(404, "Product version not found")
            if (source["product_code"], source["sub_product_code"]) != (data.product_code, data.sub_product_code):
                raise HTTPException(422, "A product version cannot be reassigned to another product code")
            if direct:
                lock_variant(connection, data.product_code, data.sub_product_code)
                rows = connection.execute(select(products).where(products.c.product_code == data.product_code,
                    products.c.sub_product_code == data.sub_product_code).order_by(products.c.version.desc()).with_for_update()).mappings().all()
                current_ids = effective_product_ids(rows, date.today())
                current = next((row for row in rows if row["id"] in current_ids), next((row for row in rows if row["is_active"]), None))
                if current is None or current["id"] != version_id:
                    raise HTTPException(409, "The product changed. Refresh and open the current product.")
                data = data.model_copy(update={"effective_from": date.today(), "effective_to": None,
                    "configuration": dict(current["configuration"] or {})})
            version = connection.scalar(select(func.max(products.c.version)).where(products.c.product_code == data.product_code,
                products.c.sub_product_code == data.sub_product_code)) or source["version"]
            values = product_values(data, user, version + 1)
            try:
                result = connection.execute(products.insert().values(**values))
            except IntegrityError as exc:
                raise HTTPException(409, "The product changed. Refresh and retry.") from exc
            new_id = result.inserted_primary_key[0]
            if not direct:
                connection.execute(products.update().where(products.c.id == version_id,
                    products.c.approval_status == DRAFT).values(approval_status=SUPERSEDED))
            existing_charges = [dict(mapping) for mapping in connection.execute(select(charge_map).where(
                charge_map.c.product_version_id == version_id)).mappings()]
            existing_documents = [dict(mapping) for mapping in connection.execute(select(doc_map).where(
                doc_map.c.product_version_id == version_id)).mappings()]
            selected_charges = [item.model_dump() for item in data.charge_items] if direct and data.charge_items is not None else existing_charges
            selected_documents = [item.model_dump() for item in data.document_items] if direct and data.document_items is not None else existing_documents
            independent = direct and mapping_revision(connection, read_table,
                    data.product_code, data.sub_product_code, date.today())
            if independent and data.document_items is not None:
                raise HTTPException(409, "Use the independent customer document mapping for this product.")
            copied_charges = []
            seen_charges = set()
            charge_table = read_table("charge_versions")
            for mapping in selected_charges:
                item = {"charge_version_id": mapping["charge_version_id"], "is_applicable": mapping["is_applicable"]}
                if direct:
                    charge = connection.execute(select(charge_table).where(charge_table.c.id == item["charge_version_id"])).mappings().one_or_none()
                    if not charge or charge["status"] != APPROVED or charge["effective_from"] > date.today() or (
                            charge["effective_to"] and charge["effective_to"] < date.today()):
                        raise HTTPException(422, "Select current approved charges.")
                    if charge["charge_code"] in seen_charges:
                        raise HTTPException(422, "Select only one record per charge.")
                    seen_charges.add(charge["charge_code"])
                copied_charges.append(item)
                connection.execute(charge_map.insert().values(product_version_id=new_id, **item, created_at=now()))
            document_table = read_table("document_checklist_versions")
            seen_docs = set()
            for mapping in selected_documents:
                if direct and not independent:
                    doc = connection.execute(select(document_table).where(document_table.c.id == mapping["document_version_id"])).mappings().one_or_none()
                    if not doc or doc["status"] != APPROVED:
                        raise HTTPException(422, "Select current approved checklist documents.")
                    code = normalize_document_code(doc["document_type"])
                    if code in seen_docs:
                        raise HTTPException(422, "Select only one record per document category.")
                    seen_docs.add(code)
                connection.execute(doc_map.insert().values(product_version_id=new_id,
                    document_version_id=mapping["document_version_id"], needs_review=mapping["needs_review"], created_at=now()))
            row = connection.execute(select(products).where(products.c.id == new_id)).mappings().one()
            if direct:
                row = publish_product(connection, products, row, user, data.change_reason)
        audit_master(user, "product", row["id"], "SAVE_CURRENT" if direct else "UPDATE",
            old_value=row_dict(source), new_value=row_dict(row))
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

    def publish_product(connection, products, row, user, remarks):
        version_id = row["id"]
        required = ["category", "rate_min_pa", "rate_max_pa", "interest_min_per_100_month",
            "interest_max_per_100_month", "amount_min", "amount_max", "repayment_type", "tenure_type"]
        if any(row[key] is None for key in required):
            raise HTTPException(422, "Complete every product value before approval")
        if row["tenure_type"] not in {"UNTIL_GOLD_REDEMPTION", "DRAWDOWN_TERM", "FLEXIBLE"} and row["tenure_min"] is None and row["tenure_max"] is None:
            raise HTTPException(422, "Enter at least one tenure bound or select a non-standard tenure type")
        charge_map, charges = read_table("product_charge_mappings"), read_table("charge_versions")
        applicable_charges = connection.execute(select(charges.c.charge_code, charges.c.name, charges.c.status).select_from(
            charge_map.join(charges, charges.c.id == charge_map.c.charge_version_id)
        ).where(charge_map.c.product_version_id == version_id, charge_map.c.is_applicable.is_(True))).mappings().all()
        mapped_documents = mapped_document_rows(connection, read_table, row, max(date.today(), row["effective_from"]))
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
        required_codes = {normalize_document_code(code) for code in configuration.get("required_documents") or []}
        if any(item.get("mapping_revision") and not item["mandatory"] and normalize_document_code(item["document_type"]) in required_codes for item in mapped_documents):
            raise HTTPException(409, "Update independent document mapping to mark product-required documents mandatory")
        configuration["policy_limits_pending"] = False
        configuration["workflow_requirements_pending_business_approval"] = False
        stamp = now()
        connection.execute(products.update().where(products.c.id == version_id).values(
            approval_status=APPROVED, approved_by=user, approved_at=stamp, published_at=stamp,
            decision_reason=remarks or row["decision_reason"], configuration=configuration))
        approved = row_dict(connection.execute(select(products).where(products.c.id == version_id)).mappings().one())
        return approved

    @router.post("/products/{version_id}/approve")
    def approve_product(version_id: int, data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        products = read_table("product_versions")
        with database("los").connect() as connection:
            source = connection.execute(select(products.c.product_code, products.c.sub_product_code).where(products.c.id == version_id)).first()
        if source is None:
            raise HTTPException(404, "Product version not found")
        with database("los").begin() as connection:
            lock_variant(connection, source[0], source[1])
            row = connection.execute(select(products).where(products.c.id == version_id).with_for_update()).mappings().one()
            if row["approval_status"] != DRAFT or not row["is_active"]:
                raise HTTPException(409, "Only pending product versions can be approved")
            if row["created_by"] is not None and row["created_by"] == user:
                raise HTTPException(409, "Maker and checker must be different employees")
            approved = publish_product(connection, products, row, user, data.remarks)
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
            if mapping_revision(connection, read_table, product["product_code"], product["sub_product_code"], date.today()):
                raise HTTPException(409, "Use Product Document Mapping to edit this variant's independently approved checklist")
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

    class MappingItem(BaseModel):
        document_version_id: int = Field(gt=0)
        mandatory: bool = True
        needs_review: bool = False

    class MappingRevisionInput(BaseModel):
        items: list[MappingItem] = Field(min_length=1, max_length=300)
        product_version_id: int = Field(gt=0)
        expected_pending_id: int | None = None
        expected_active_id: int | None = None
        change_reason: str = Field(min_length=5, max_length=500)

    def lock_variant(connection, code, subcode):
        products = read_table("product_versions")
        connection.execute(select(products.c.id).where(products.c.product_code == code,
            products.c.sub_product_code == subcode).order_by(products.c.version).limit(1).with_for_update()).first()

    def current_product(connection, code, subcode, lock=False):
        products = read_table("product_versions")
        scope = select(products).where(products.c.product_code == code, products.c.sub_product_code == subcode)
        if lock:
            # Lock a stable variant row, not the latest version or latest mapping.
            lock_variant(connection, code, subcode)
        day = date.today()
        query = scope.where(products.c.approval_status == APPROVED, products.c.is_active.is_(True),
            products.c.published_at.is_not(None), products.c.effective_from <= day,
            (products.c.effective_to.is_(None) | (products.c.effective_to >= day)))
        result = connection.execute(query.order_by(products.c.version.desc()).limit(1).with_for_update() if lock
            else query.order_by(products.c.version.desc()).limit(1)).mappings().one_or_none()
        if not result:
            raise HTTPException(409, "Approve an effective product version before configuring its independent document mapping")
        return result

    def required_variant_codes(connection, product):
        products = read_table("product_versions")
        configs = connection.execute(select(products.c.configuration).where(
            products.c.product_code == product["product_code"], products.c.sub_product_code == product["sub_product_code"],
            products.c.approval_status == APPROVED, products.c.is_active.is_(True), products.c.published_at.is_not(None),
            (products.c.effective_to.is_(None) | (products.c.effective_to >= date.today())))).scalars()
        return {normalize_document_code(code) for config in configs for code in (config or {}).get("required_documents") or []}

    def validate_mapping_items(connection, product, items, approving=False):
        documents = read_table("document_checklist_versions")
        by_id = {row["id"]: row for row in connection.execute(select(documents).where(
            documents.c.id.in_([item["document_version_id"] for item in items]))).mappings()}
        codes = set()
        required = required_variant_codes(connection, product)
        for item in items:
            doc = by_id.get(item["document_version_id"])
            if not doc:
                raise HTTPException(422, "Each mapping must reference an existing document version")
            code = normalize_document_code(doc["document_type"])
            if code in codes:
                raise HTTPException(422, f'Select only one version of {doc["name"]}')
            codes.add(code)
            if code in required and not item["mandatory"]:
                raise HTTPException(422, f'{doc["name"]} is mandatory under approved product policy')
            if doc["status"] not in ({APPROVED} if approving else {APPROVED, DRAFT}):
                raise HTTPException(409, f'Approve document master {doc["name"]} before publishing the mapping')
            if approving and (doc["effective_from"] > date.today() or
                (doc["effective_to"] and doc["effective_to"] < date.today()) or
                not doc["allowed_formats"] or not doc["max_size_mb"] or doc["max_size_mb"] <= 0):
                raise HTTPException(409, f'Correct effective dates or upload limits for {doc["name"]}')
        missing = sorted(required - codes)
        if missing:
            raise HTTPException(422, "Map all mandatory product documents: " + ", ".join(missing))

    def independent_mapping_state(connection, product):
        revisions = read_table("product_document_mapping_revisions")
        code, subcode = product["product_code"], product["sub_product_code"]
        active = mapping_revision(connection, read_table, code, subcode, date.today())
        pending = mapping_revision(connection, read_table, code, subcode, status=DRAFT)
        rows = mapped_document_rows(connection, read_table, product, date.today())
        items = [{"document_version_id": row["document_version_id"], "mandatory": bool(row["mandatory"]),
                  "needs_review": bool(row["needs_review"])} for row in rows]
        history = connection.execute(select(revisions).where(revisions.c.product_code == code,
            revisions.c.sub_product_code == subcode).order_by(revisions.c.revision.desc())).mappings().all()
        return {"product_version_id": product["id"], "product_version": product["version"],
            "required_codes": sorted(required_variant_codes(connection, product)), "active_items": items,
            "active_revision": row_dict(active) if active else None, "pending_revision": row_dict(pending) if pending else None,
            "history": [row_dict(row) for row in history]}

    @router.get("/document-mappings/{product_code}/{sub_product_code}")
    def independent_mapping(product_code: str, sub_product_code: str, user: int = Depends(actor_dependency)):
        require_role(user, MAKERS | CHECKERS)
        with database("los").connect() as connection:
            return independent_mapping_state(connection, current_product(connection, product_code, sub_product_code))

    @router.post("/document-mappings/{product_code}/{sub_product_code}", status_code=201)
    def submit_mapping(product_code: str, sub_product_code: str, data: MappingRevisionInput, user: int = Depends(actor_dependency), direct: bool = False):
        require_role(user, MASTER_ADMINS if direct else MAKERS)
        if direct and len(data.change_reason.strip()) < 5:
            raise HTTPException(422, "Enter a change reason of at least five characters")
        revisions = read_table("product_document_mapping_revisions")
        with database("los").begin() as connection:
            product = current_product(connection, product_code, sub_product_code, lock=True)
            state = independent_mapping_state(connection, product)
            active, pending = state["active_revision"], state["pending_revision"]
            if (product["id"] != data.product_version_id or (active or {}).get("id") != data.expected_active_id
                    or (pending or {}).get("id") != data.expected_pending_id):
                raise HTTPException(409, "Mapping changed. Reload the product document mapping and review again")
            if direct and pending:
                raise HTTPException(409, "A pending mapping must be decided independently before saving the current mapping")
            if pending and pending["maker_id"] != user:
                raise HTTPException(409, "Another maker has a pending revision. Ask the checker to decide it first")
            items = [item.model_dump() for item in data.items]
            validate_mapping_items(connection, product, items, approving=direct)
            version = connection.scalar(select(func.max(revisions.c.revision)).where(
                revisions.c.product_code == product_code, revisions.c.sub_product_code == sub_product_code)) or 0
            if pending:
                connection.execute(revisions.update().where(revisions.c.id == pending["id"]).values(
                    status=SUPERSEDED, decided_at=now(), decision_reason="Replaced by maker revision"))
            result = connection.execute(revisions.insert().values(product_code=product_code, sub_product_code=sub_product_code,
                revision=version + 1, source_product_version_id=product["id"], status=APPROVED if direct else DRAFT, items=items,
                previous_items=state["active_items"], maker_id=user, change_reason=data.change_reason, created_at=now(),
                **({"checker_id": user, "decided_at": now(), "effective_from": date.today(), "decision_reason": data.change_reason} if direct else {})))
            saved = row_dict(connection.execute(select(revisions).where(revisions.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "document_mapping_revision", saved["id"], "SAVE_CURRENT" if direct else "SUBMIT",
                     old_value=active, new_value=saved)
        return saved

    @router.post("/document-mappings/{product_code}/{sub_product_code}/{revision_id}/{decision}")
    def decide_mapping(product_code: str, sub_product_code: str, revision_id: int, decision: str,
                       data: DecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, CHECKERS)
        if decision not in {"approve", "reject"} or not data.remarks.strip():
            raise HTTPException(422, "Choose approve or reject and enter remarks")
        revisions = read_table("product_document_mapping_revisions")
        with database("los").begin() as connection:
            product = current_product(connection, product_code, sub_product_code, lock=True)
            row = connection.execute(select(revisions).where(revisions.c.id == revision_id,
                revisions.c.product_code == product_code, revisions.c.sub_product_code == sub_product_code).with_for_update()).mappings().one_or_none()
            if not row or row["status"] != DRAFT:
                raise HTTPException(409, "Only pending mapping revisions can be decided")
            if row["maker_id"] == user:
                raise HTTPException(409, "Maker and checker must be different employees")
            if decision == "approve":
                if row["source_product_version_id"] != product["id"]:
                    raise HTTPException(409, "Product version changed. Reject this revision and submit a fresh mapping")
                validate_mapping_items(connection, product, row["items"], approving=True)
            connection.execute(revisions.update().where(revisions.c.id == revision_id).values(
                status=APPROVED if decision == "approve" else REJECTED, checker_id=user, decided_at=now(),
                effective_from=date.today() if decision == "approve" else None, decision_reason=data.remarks))
            saved = row_dict(connection.execute(select(revisions).where(revisions.c.id == revision_id)).mappings().one())
        audit_master(user, "document_mapping_revision", revision_id, decision.upper(), old_value={"status": DRAFT}, new_value=saved)
        return saved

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
        effective_from: date = Field(default_factory=date.today)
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

    def current_catalog_row(connection, target, key_column, key_value):
        rows = connection.execute(select(target).where(key_column == key_value)
            .order_by(target.c.version.desc()).with_for_update()).mappings().all()
        day = date.today()
        return next((row for row in rows if row["status"] == APPROVED and row["effective_from"] <= day
            and (row["effective_to"] is None or row["effective_to"] >= day)), rows[0] if rows else None)

    def direct_catalog_values(values, user):
        return {**values, "status": APPROVED, "effective_from": date.today(), "effective_to": None,
                "approved_by": user, "approved_at": now()}

    def charge_values(data, user, version):
        return {"charge_code": data.charge_code, "version": version, "name": data.name, "calc_type": data.calc_type,
            "value": data.value, "gst_applicable": data.gst_applicable, "gst_inclusive": data.gst_inclusive,
            "payable_stage": data.payable_stage, "refundable": data.refundable, "max_cap": data.max_cap,
            "rules": data.rules, "description": data.description, "status": DRAFT,
            "effective_from": data.effective_from, "effective_to": data.effective_to,
            "change_reason": data.change_reason, "created_by": user, "approved_by": None, "approved_at": None, "created_at": now()}

    @router.post("/charges", status_code=201)
    def create_charge(data: ChargeInput, user: int = Depends(actor_dependency), direct: bool = False):
        require_role(user, MASTER_ADMINS if direct else MAKERS)
        target = read_table("charge_versions")
        with database("los").begin() as connection:
            current = current_catalog_row(connection, target, target.c.charge_code, data.charge_code) if direct else None
            values = charge_values(data, user, next_version(connection, target, target.c.charge_code, data.charge_code))
            if direct:
                if current is not None:
                    raise HTTPException(409, "This record already exists. Open it to edit.")
                values = direct_catalog_values(values, user)
            try:
                result = connection.execute(target.insert().values(**values))
            except IntegrityError as exc:
                raise HTTPException(409, "This record changed. Refresh and retry.") from exc
            created = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "charge", created["id"], "CREATE", new_value=created)
        return created

    @router.put("/charges/{version_id}")
    def revise_charge(version_id: int, data: ChargeInput, user: int = Depends(actor_dependency), direct: bool = False):
        require_role(user, MASTER_ADMINS if direct else MAKERS)
        target = read_table("charge_versions")
        with database("los").begin() as connection:
            current = current_catalog_row(connection, target, target.c.charge_code, data.charge_code) if direct else None
            source = connection.execute(select(target).where(target.c.id == version_id)).mappings().one_or_none()
            if source is None: raise HTTPException(404, "Charge version not found")
            if source["charge_code"] != data.charge_code: raise HTTPException(422, "Charge code cannot change across versions")
            values = charge_values(data, user, next_version(connection, target, target.c.charge_code, data.charge_code))
            if direct:
                if current is None or current["id"] != version_id:
                    raise HTTPException(409, "This record changed. Refresh and edit the current record.")
                values = direct_catalog_values(values, user)
            try:
                result = connection.execute(target.insert().values(**values))
            except IntegrityError as exc:
                raise HTTPException(409, "This record changed. Refresh and retry.") from exc
            if not direct and source["status"] == DRAFT:
                connection.execute(target.update().where(target.c.id == version_id).values(status=SUPERSEDED))
            revised = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "charge", revised["id"], "SAVE_CURRENT" if direct else "UPDATE", old_value=row_dict(source), new_value=revised)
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

    class SimpleDocumentConfig(BaseModel):
        phase: Literal["KYC_PRE_SANCTION", "POST_SANCTION"]
        category: str = Field(min_length=2, max_length=80)
        sub_category: str = Field(default="", max_length=100)
        applies_to: list[Literal["BORROWER", "CO_BORROWER", "GUARANTOR"]] = Field(min_length=1, max_length=3)
        products: list[str] = Field(default_factory=list, max_length=200)
        active: bool = True

    def validate_simple_document(connection, data):
        config = data.master_config.model_dump()
        products = read_table("product_versions")
        rows = connection.execute(select(products)).mappings().all()
        known = {row["product_code"] for row in rows} | {
            f'{row["product_code"]}|{row["sub_product_code"]}' for row in rows}
        if set(config["products"]) - known:
            raise HTTPException(422, {"field": "products", "message": "Select a known product."})
        if len(set(config["applies_to"])) != len(config["applies_to"]):
            raise HTTPException(422, {"field": "applies_to", "message": "Select each party only once."})
        effective_ids = effective_product_ids(rows, date.today())
        code = normalize_document_code(data.document_type)
        documents = read_table("document_checklist_versions")
        if any(normalize_document_code(existing) == code and existing != data.document_type
               for existing in connection.scalars(select(documents.c.document_type).distinct())):
            raise HTTPException(422, {"field": "name", "message": "An equivalent document already exists. Edit that record."})
        for row in rows:
            if row["id"] not in effective_ids:
                continue
            if code in required_variant_codes(connection, row) and (
                not data.mandatory or not master_applies(config, row) or config["phase"] != "KYC_PRE_SANCTION"
                or "BORROWER" not in config["applies_to"]
            ):
                raise HTTPException(422, {"field": "mandatory", "message":
                    f'{row["product_name"]} policy requires this borrower document. Keep it active and mandatory.'})
        return config

    class DocumentInput(BaseModel):
        document_type: str = Field(min_length=2, max_length=48, pattern="^[A-Z][A-Z0-9_]*$")
        name: str = Field(min_length=2, max_length=180)
        mandatory: bool
        applicant_type: str = Field(min_length=2, max_length=24)
        allowed_formats: list[str] = Field(min_length=1, max_length=20)
        max_size_mb: Decimal = Field(gt=0, le=1000)
        needs_review: bool = False
        master_config: SimpleDocumentConfig | None = None
        effective_from: date = Field(default_factory=date.today)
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
            independent_ids = set()
            independent_links = []
            for product in product_rows:
                if product["id"] not in effective_ids:
                    continue
                revision = mapping_revision(connection, read_table, product["product_code"], product["sub_product_code"], day)
                if revision:
                    independent_ids.add(product["id"])
                    independent_links.extend({"document_version_id": item["document_version_id"],
                        "product_version_id": product["id"], "product_code": product["product_code"],
                        "sub_product_code": product["sub_product_code"], "product_name": product["product_name"],
                        "version": product["version"], "approval_status": product["approval_status"],
                        "is_active": product["is_active"], "mapping_revision": revision["revision"],
                        "mandatory": item["mandatory"]} for item in revision["items"])
            links = [link for link in links if link["product_version_id"] not in independent_ids] + independent_links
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
    def create_document(data: DocumentInput, user: int = Depends(actor_dependency), direct: bool = False):
        require_role(user, MASTER_ADMINS if direct else MAKERS)
        if data.master_config is not None and not direct:
            raise HTTPException(403, "Only a master administrator can save document configuration directly.")
        target = read_table("document_checklist_versions")
        with database("los").begin() as connection:
            current = current_catalog_row(connection, target, target.c.document_type, data.document_type) if direct else None
            version = next_version(connection, target, target.c.document_type, data.document_type)
            values = document_values(data, user, version)
            if direct:
                if current is not None:
                    raise HTTPException(409, "This record already exists. Open it to edit.")
                values = direct_catalog_values(values, user)
                if data.master_config is not None:
                    if "master_config" not in target.c:
                        raise HTTPException(503, "Apply the LOS database migration before editing documents.")
                    values["master_config"] = validate_simple_document(connection, data)
                    values["applicant_type"] = data.master_config.applies_to[0]
            try:
                result = connection.execute(target.insert().values(**values))
            except IntegrityError as exc:
                raise HTTPException(409, "This record changed. Refresh and retry.") from exc
            created = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "document_checklist", created["id"], "CREATE", new_value=created)
        return created

    @router.put("/documents/{version_id}")
    def revise_document(version_id: int, data: DocumentInput, user: int = Depends(actor_dependency), direct: bool = False):
        require_role(user, MASTER_ADMINS if direct else MAKERS)
        if data.master_config is not None and not direct:
            raise HTTPException(403, "Only a master administrator can save document configuration directly.")
        target = read_table("document_checklist_versions")
        with database("los").begin() as connection:
            current = current_catalog_row(connection, target, target.c.document_type, data.document_type) if direct else None
            source = connection.execute(select(target).where(target.c.id == version_id)).mappings().one_or_none()
            if source is None: raise HTTPException(404, "Document checklist version not found")
            if source["document_type"] != data.document_type: raise HTTPException(422, "Document type cannot change across versions")
            if source.get("master_config") and data.master_config is None:
                raise HTTPException(409, "Edit the current Documents master record.")
            version = next_version(connection, target, target.c.document_type, data.document_type)
            values = document_values(data, user, version)
            if direct:
                if current is None or current["id"] != version_id:
                    raise HTTPException(409, "This record changed. Refresh and edit the current record.")
                values = direct_catalog_values(values, user)
                if data.master_config is not None:
                    if "master_config" not in target.c:
                        raise HTTPException(503, "Apply the LOS database migration before editing documents.")
                    values["master_config"] = validate_simple_document(connection, data)
                    values["applicant_type"] = data.master_config.applies_to[0]
            try:
                result = connection.execute(target.insert().values(**values))
            except IntegrityError as exc:
                raise HTTPException(409, "This record changed. Refresh and retry.") from exc
            if not direct and source["status"] == DRAFT:
                connection.execute(target.update().where(target.c.id == version_id).values(status=SUPERSEDED))
            revised = row_dict(connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one())
        audit_master(user, "document_checklist", revised["id"], "SAVE_CURRENT" if direct else "UPDATE", old_value=row_dict(source), new_value=revised)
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
