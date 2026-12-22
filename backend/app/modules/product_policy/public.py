"""Supported product-policy queries and decisions for other modules."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.shared.db import database, table
from app.shared.product_document_mapping import current_master_rows, mapped_document_rows, master_applies
from app.shared.events.bus import event_bus
from .services.policy_engine import ProductUnavailable
from app.shared.events.contracts import (
    POLICY_DECISION_RECORDED, POLICY_DECISION_RECORDED_VERSION,
    PRODUCT_POLICY_SNAPSHOT_UPDATED, PRODUCT_POLICY_SNAPSHOT_UPDATED_VERSION,
    PolicyDecisionRecordedV1, ProductPolicySnapshotUpdatedV1,
)
from fastapi.encoders import jsonable_encoder
from app.modules.audit.public import make_event, publish_event
from app.modules.product_policy.services.policy_engine import (
    _resolve, calculate_emi_schedule, calculate_fees, calculate_tat, evaluate_eligibility,
)

def check_eligibility(application, test_mode=False, actor_id=None):
    result = evaluate_eligibility(application, test_mode)
    record_decision(application, "ELIGIBILITY", result, actor_id)
    return result

def calculate_fee_breakup(application, test_mode=False):
    """Return the policy-engine fee quote without creating a decision record."""
    return calculate_fees(application, test_mode)

def calculate_application_fees(application, test_mode=False, actor_id=None):
    result = calculate_fee_breakup(application, test_mode)
    record_decision(application, "FEES", result, actor_id)
    return result

def calculate_schedule(principal, annual_rate_pct, tenure_months, repayment_type="EMI", application=None, actor_id=None, *, record=True):
    policies = {}
    product = None
    if application is not None:
        if application.get("product_code"):
            product, policies, _ = _resolve(application)
            rate = Decimal(str(annual_rate_pct))
            if product.get("rate_min_pa") is not None and rate < Decimal(str(product["rate_min_pa"])):
                raise ValueError("Annual rate is below the product's approved minimum")
            if product.get("rate_max_pa") is not None and rate > Decimal(str(product["rate_max_pa"])):
                raise ValueError("Annual rate exceeds the product's approved maximum")
            repayment_type = product.get("repayment_type") or repayment_type
    apr_initial_amount = None
    if application is not None and application.get("product_code"):
        fee_snapshot = calculate_fees(application | {"sanctioned_amount": str(principal),
            "annual_interest_rate": str(annual_rate_pct), "tenure_months": tenure_months,
            "repayment_type": repayment_type})
        apr_initial_amount = Decimal(str(fee_snapshot["net_disbursal"]))
        if apr_initial_amount <= 0:
            raise ValueError("Policy charges leave no net amount for the APR calculation")
    result = calculate_emi_schedule(principal, annual_rate_pct, tenure_months, repayment_type, apr_initial_amount)
    if product:
        result["policy_versions"] = {"product": product["version"], **{key: row["version"] for key, row in policies.items()}}
        result["is_draft"] = product["approval_status"] != "APPROVED" or any(row["status"] != "APPROVED" for row in policies.values())
    if application is not None and record:
        record_decision(application, "SCHEDULE", result, actor_id)
    return result

def fee_breakups_match(accepted, proposed):
    """Compare the immutable economic terms of an accepted KFS fee snapshot."""
    fields = ("charges", "total_fees", "total_charges", "net_disbursal",
              "gross_sanctioned_amount", "policy_versions", "apr_pct")
    return all(accepted.get(key) == proposed.get(key) for key in fields
               if key in accepted or key in proposed)

def validate_net_payout(fee_breakup, payout_amount):
    from decimal import Decimal
    expected = Decimal(str(fee_breakup["net_disbursal"]))
    if Decimal(str(payout_amount)) != expected:
        raise ValueError(f"Payout amount must equal net disbursal ({expected:.2f})")
    return expected

def calculate_stage_tat(start, hours, branch_id, application=None, actor_id=None):
    result = calculate_tat(start, hours, branch_id)
    if application is not None:
        record_decision(application, "TAT", {"due_at": result.isoformat(), "hours": hours, "branch_id": branch_id}, actor_id)
    return result

def record_decision(application, decision_type, output, actor_id=None):
    target = table("product_policy", "decisions")
    snapshot = dict(application)
    versions = output.get("policy_versions", {}) if isinstance(output, dict) else {}
    draft = bool(output.get("is_draft", False)) if isinstance(output, dict) else False
    with database("product_policy").begin() as connection:
        result = connection.execute(target.insert().values(
            application_id=application.get("application_id") or application.get("id"), decision_type=decision_type,
            input_snapshot=snapshot, output=output, policy_versions=versions, is_draft=draft,
            created_at=datetime.now(timezone.utc).replace(tzinfo=None), created_by=actor_id,
        ))
        decision_id = result.inserted_primary_key[0]
    application_id = application.get("application_id") or application.get("id")
    if application_id is not None:
        event_bus.publish(POLICY_DECISION_RECORDED, POLICY_DECISION_RECORDED_VERSION, PolicyDecisionRecordedV1(
            decision_id=str(decision_id), application_id=int(application_id), decision_type=decision_type,
            policy_version=str(versions), result=output))
    publish_event(make_event(event_id=f"policy-decision-{decision_id}", actor_id=actor_id,
        actor_name=f"Employee {actor_id}" if actor_id is not None else "System", actor_role="POLICY_ENGINE",
        occurred_at=datetime.now(timezone.utc).isoformat(), module="product_policy", entity="policy_decision",
        entity_id=str(decision_id), action=decision_type, new_value={"policy_versions": versions, "result": output}))
    return decision_id

def publish_snapshot(resource, payload):
    """Publish a versioned catalog snapshot for the policy-owned read store."""
    event_bus.publish(PRODUCT_POLICY_SNAPSHOT_UPDATED, PRODUCT_POLICY_SNAPSHOT_UPDATED_VERSION,
        ProductPolicySnapshotUpdatedV1(resource=resource, payload=jsonable_encoder(payload)))

def consume_snapshot(event):
    """Apply an owner-published product, charge, mapping or policy snapshot."""
    resource = event.resource
    payload = event.payload
    if resource == "charge_mappings":
        target = table("product_policy", "charge_mappings")
        product_id = int(payload["product_version_id"])
        with database("product_policy").begin() as connection:
            connection.execute(target.delete().where(target.c.product_version_id == product_id))
            for mapping in payload.get("items", []):
                connection.execute(target.insert().values(product_version_id=product_id,
                    charge_version_id=int(mapping["charge_version_id"]), is_applicable=bool(mapping.get("is_applicable", True))))
        return
    target_name = {"product":"products", "charge":"charges", "policy":"policies"}.get(resource)
    if not target_name:
        raise ValueError(f"Unsupported product-policy snapshot resource: {resource}")
    target = table("product_policy", target_name)
    values = {key: value for key, value in payload.items() if key in target.c}
    if not values:
        return
    identity = {
        "product": ("product_code", "sub_product_code", "version"),
        "charge": ("charge_code", "version"),
        "policy": ("product_code", "policy_key", "version"),
    }[resource]
    with database("product_policy").begin() as connection:
        existing_id = None
        if all(key in values for key in identity):
            existing_id = connection.scalar(select(target.c.id).where(*(
                getattr(target.c, key) == values[key] for key in identity)))
        if existing_id is None and values.get("id") is not None:
            existing_id = connection.scalar(select(target.c.id).where(target.c.id == values["id"]))
        if existing_id is not None:
            connection.execute(target.update().where(target.c.id == existing_id).values(
                **{key: value for key, value in values.items() if key != "id"}))
        else:
            # Preserve the owner's id when available. If independently created
            # read-store rows already occupy it, let the local sequence allocate
            # a safe id; the natural key remains the stable identity.
            id_taken = values.get("id") is not None and connection.scalar(
                select(target.c.id).where(target.c.id == values["id"])) is not None
            insert_values = dict(values)
            if id_taken:
                insert_values.pop("id", None)
            connection.execute(target.insert().values(**insert_values))

def subscribe_snapshot_consumer():
    event_bus.subscribe(PRODUCT_POLICY_SNAPSHOT_UPDATED, PRODUCT_POLICY_SNAPSHOT_UPDATED_VERSION, consume_snapshot)


def reconcile_policy_snapshots():
    """Repair policy rows missed by the in-process snapshot event bus.

    Policy Master owns ``policy_master`` in the LOS database, while the policy
    engine reads ``product_policy_policies``. Events keep those tables current
    during normal operation, but an event can be lost across a process restart
    or if its consumer fails after the owner transaction commits. Replaying the
    authoritative rows on startup is idempotent and preserves policy status and
    maker-checker metadata; it never approves or deletes a policy.
    """
    source = table("los", "policy_master")
    target = table("product_policy", "policies")
    with database("los").connect() as connection:
        source_rows = connection.execute(select(source)).mappings().all()

    inserted = updated = 0
    with database("product_policy").begin() as connection:
        for source_row in source_rows:
            source_values = dict(source_row)
            values = {key: value for key, value in source_values.items() if key in target.c}
            row = connection.execute(select(target.c.id).where(
                target.c.product_code == source_values["product_code"],
                target.c.policy_key == source_values["policy_key"],
                target.c.version == source_values["version"])).first()
            if row is None:
                id_taken = connection.scalar(select(target.c.id).where(
                    target.c.id == source_values["id"])) is not None
                if id_taken:
                    values.pop("id", None)
                connection.execute(target.insert().values(**values))
                inserted += 1
            else:
                # Preserve a read-store id if it differs; policy decisions may
                # already refer to that id.
                target_id = row[0]
                connection.execute(target.update().where(target.c.id == target_id).values(
                    **{key: value for key, value in values.items() if key != "id"}))
                updated += 1
    return {"source_rows": len(source_rows), "inserted": inserted, "updated": updated}

def get_product(product_code, sub_product_code="STANDARD", version=None):
    products = table("product_policy", "products")
    query = select(products).where(products.c.product_code == product_code,
        products.c.sub_product_code == sub_product_code, products.c.is_active.is_(True))
    if version is not None: query = query.where(products.c.version == version)
    else: query = query.order_by(products.c.version.desc())
    with database("product_policy").connect() as connection:
        row = connection.execute(query).first()
    return dict(row._mapping) if row else None


def list_application_products(as_of_date=None):
    """Return effective approved products; callers receive no product-policy tables."""
    from datetime import date
    products = table("product_policy", "products")
    day = date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date or date.today()
    with database("product_policy").connect() as connection:
        rows = connection.execute(select(products).where(products.c.is_active.is_(True))
            .order_by(products.c.product_code, products.c.sub_product_code, products.c.version.desc())).mappings().all()
    latest = {}
    for item in rows:
        row = dict(item)
        if row.get("approval_status") != "APPROVED":
            continue
        if row.get("effective_from") and row["effective_from"] > day:
            continue
        if row.get("effective_to") and row["effective_to"] < day:
            continue
        key = (row["product_code"], row["sub_product_code"])
        latest.setdefault(key, row)
    return [{key: row.get(key) for key in ("id", "product_code", "sub_product_code", "version",
             "product_name", "category", "amount_min", "amount_max", "tenure_min", "tenure_max",
             "configuration")} for row in latest.values()]


def get_application_product(product_code, sub_product_code, as_of_date=None):
    from datetime import date
    from app.modules.product_policy.services.policy_engine import _resolve
    application = {"product_code": product_code, "sub_product_code": sub_product_code,
                   "as_of_date": as_of_date or date.today().isoformat()}
    product, policies, day = _resolve(application, test_mode=False)
    configuration = dict(product.get("configuration") or {})
    legacy_products = table("los", "product_versions")
    with database("los").connect() as connection:
        legacy = connection.execute(select(legacy_products.c.id, legacy_products.c.configuration).where(
            legacy_products.c.product_code == product_code,
            legacy_products.c.sub_product_code == sub_product_code,
            legacy_products.c.published_at.is_not(None),
            legacy_products.c.is_active.is_(True),
            legacy_products.c.approval_status == "APPROVED",
            legacy_products.c.version == product["version"],
        ).order_by(legacy_products.c.version.desc())).first()
    if legacy and legacy[1]:
        configuration.update(dict(legacy[1]))
    catalog = get_document_catalog(product["product_code"], product["sub_product_code"], day, version=product["version"])
    # Independent mandatory assignments are part of both Sales and Pre-Ops readiness,
    # even if a mapped document master later becomes unavailable.
    if any(item.get("mapping_revision") is not None or item.get("master_managed") for item in catalog):
        from app.shared.rule_registry import normalize_document_code
        required = {normalize_document_code(code) for code in configuration.get("required_documents") or []}
        required.update(normalize_document_code(item["document_code"]) for item in catalog if item["mandatory"] and (not item.get("master_config") or "BORROWER" in item["master_config"]["applies_to"]))
        configuration["required_documents"] = sorted(required)
    return {
        "id": product["id"], "product_code": product["product_code"],
        "sub_product_code": product["sub_product_code"], "version": product["version"],
        "legacy_product_version_id": legacy[0] if legacy else None,
        "product_name": product.get("product_name"), "category": product.get("category"),
        "rate_min_pa": product.get("rate_min_pa"), "rate_max_pa": product.get("rate_max_pa"),
        "amount_min": product.get("amount_min"), "amount_max": product.get("amount_max"),
        "tenure_min": product.get("tenure_min"), "tenure_max": product.get("tenure_max"),
        "configuration": configuration,
        "document_checklist": [item for item in catalog if item["upload_available"]],
        "document_configuration": catalog,
        "post_sanction_documents": get_post_sanction_documents(product),
        "policies": {key: (row.get("policy_value") if isinstance(row.get("policy_value"), dict)
                           else {"value": row.get("policy_value")}) for key, row in policies.items()},
        "policy_versions": {key: row.get("version") for key, row in policies.items()},
        "as_of_date": day.isoformat(),
    }


def get_document_catalog(product_code, sub_product_code, as_of_date=None, *, version=None):
    """Return mapped document versions with availability; never authorize a draft."""
    from datetime import date
    from decimal import Decimal, InvalidOperation
    day = date.fromisoformat(as_of_date) if isinstance(as_of_date, str) else as_of_date or date.today()
    products = table("los", "product_versions")
    query = select(products).where(products.c.product_code == product_code,
        products.c.sub_product_code == sub_product_code, products.c.approval_status == "APPROVED",
        products.c.is_active.is_(True), products.c.published_at.is_not(None),
        products.c.effective_from <= day,
        (products.c.effective_to.is_(None) | (products.c.effective_to >= day)))
    if version is not None:
        query = query.where(products.c.version == version)
    with database("los").connect() as connection:
        product = connection.execute(query.order_by(products.c.version.desc()).limit(1)).mappings().one_or_none()
        if product is None:
            return []
        rows = mapped_document_rows(connection, lambda name: table("los", name), product, day)
    result = []
    for row in sorted(rows, key=lambda item: item["document_type"]):
        status = row["status"]
        if status == "DRAFT_PENDING_APPROVAL":
            reason = "Awaiting document master approval"
        elif status != "APPROVED":
            reason = "Document master is " + str(status).lower().replace("_", " ")
        elif row["effective_from"] > day or (row["effective_to"] and row["effective_to"] < day):
            reason = "Outside document effective dates"
        else:
            try:
                configured = bool(row["allowed_formats"]) and Decimal(str(row["max_size_mb"])) > 0
            except (InvalidOperation, ValueError):
                configured = False
            reason = None if configured else "Upload formats or size limit not configured"
        result.append({"document_code": row["document_type"], "code": row["document_type"],
            "name": row["name"], "mandatory": row["mandatory"], "applicant_type": row["applicant_type"],
            "allowed_formats": row["allowed_formats"], "max_size_mb": row["max_size_mb"],
            "needs_review": row["needs_review"], "version": row["version"], "status": status,
            "mapping_revision": row["mapping_revision"],
            "master_managed": row.get("master_managed", False),
            "master_config": row.get("master_config"),
            "upload_available": reason is None, "configuration_reason": reason})
    return result


def get_post_sanction_documents(product):
    """Display only; Step 6 owns execution and signing."""
    from datetime import date
    documents = table("los", "document_checklist_versions")
    with database("los").connect() as connection:
        return [{"document_code": row["document_type"], "name": row["name"],
                 "mandatory": row["mandatory"], **row["master_config"]}
                for row in current_master_rows(connection, documents, date.today())
                if row["master_config"]["phase"] == "POST_SANCTION"
                and master_applies(row["master_config"], product)]


def get_document_checklist(product_code, sub_product_code, as_of_date=None):
    """Only effective, approved, configured mapped documents may be uploaded."""
    return [item for item in get_document_catalog(product_code, sub_product_code, as_of_date)
            if item["upload_available"]]


def create_router(actor_dependency):
    from app.modules.product_policy.api.router import create_router as build
    return build(actor_dependency)

__all__ = ["ProductUnavailable", "reconcile_policy_snapshots", "calculate_application_fees", "calculate_fee_breakup", "fee_breakups_match", "validate_net_payout", "calculate_emi_schedule", "calculate_schedule",
           "calculate_stage_tat", "check_eligibility", "consume_snapshot", "create_router", "get_product",
           "get_application_product", "get_document_checklist", "list_application_products",
           "publish_snapshot", "record_decision", "subscribe_snapshot_consumer"]
