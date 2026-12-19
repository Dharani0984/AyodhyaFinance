"""Public entry points for document pack management."""
from app.modules.documents.services.document_service import PDFRendererUnavailable

def create_router(actor_dependency, identify, context_loader):
    from app.modules.documents.api.router import create_router as build
    return build(actor_dependency, identify, context_loader)


def is_application_pack_signed(application_id):
    from sqlalchemy import select
    from app.shared.db import database, table
    packs = table("documents", "pack_versions")
    with database("documents").connect() as conn:
        row = conn.execute(select(packs.c.id).where(packs.c.application_id == application_id,
            packs.c.status == "SIGNED").limit(1)).first()
    return bool(row)

__all__ = ["create_router", "is_application_pack_signed", "approved_kfs_stamp_amount", "render_approved_sanction_documents", "select_sanction_templates", "PDFRendererUnavailable"]


def approved_kfs_stamp_amount(state_code, sanctioned_amount):
    """Resolve only currently approved KFS stamp duty, using the existing master."""
    from datetime import date
    from decimal import Decimal
    from sqlalchemy import select
    from app.shared.db import database, table
    rules = table("documents", "stamp_duty_rules")
    today = date.today()
    with database("documents").connect() as conn:
        rule = conn.execute(select(rules).where(
            rules.c.state_code == state_code, rules.c.document_type == "KFS",
            rules.c.approval_status == "APPROVED", rules.c.effective_from <= today
        ).order_by(rules.c.version.desc()).limit(1)).mappings().one_or_none()
    if not rule or (rule["effective_to"] and rule["effective_to"] < today):
        raise ValueError("Configure an effective approved KFS stamp duty rule for this state")
    formula = rule["rule_json"]
    if formula.get("calculation") == "FLAT":
        amount = Decimal(str(formula["amount"]))
    elif formula.get("rate_pct") is not None:
        amount = Decimal(str(sanctioned_amount)) * Decimal(str(formula["rate_pct"])) / Decimal("100")
    else:
        raise ValueError("Invalid approved stamp duty rule")
    if rule["cap_amount"] is not None:
        amount = min(amount, Decimal(str(rule["cap_amount"])))
    return amount.quantize(Decimal("0.01"))


def select_sanction_templates(rows, context, language, execution_stage="SANCTION"):
    """One approved version per code, product-specific before wildcard."""
    from app.modules.documents.api.router import _condition_matches
    product = context.get("product_code")
    selected = {}
    for row in rows:
        condition = row.get("condition_json") or {}
        if (row.get("approval_status") != "APPROVED" or row.get("stage") != "PRE_DISBURSAL"
                or row.get("language") != language or row.get("product_code") not in (product, "*")
                or not row.get("customer_facing") or not row.get("include_in_pack")
                or condition.get("execution_stage", "SANCTION") != execution_stage
                or not _condition_matches(condition, context)):
            continue
        key = row["doc_code"]
        rank = (row["product_code"] == product, row["version"])
        prior = selected.get(key)
        if prior is None or rank > prior[0]:
            selected[key] = (rank, dict(row))
    result = [row for _, row in selected.values()]
    for row in result:
        roles = list(row.get("signers") or [])
        for role in ("co_borrower", "guarantor"):
            if not context.get(role) and not context.get(role + "_required"):
                roles = [item for item in roles if item != role]
        row["signers"] = roles
    return sorted(result, key=lambda row: (row["sort_order"], row["doc_code"]))


SANCTION_PAIR_CODES = ("ABFPL/PL/LD-01", "ABFPL/PL/LD-02")


def require_sanction_pair(approved):
    by_code = {row["doc_code"]: row for row in approved}
    missing = [code for code in SANCTION_PAIR_CODES if code not in by_code]
    if missing:
        raise ValueError("Approve the respective Sanction Order (LD-01) and KFS (LD-02) templates in the selected language; missing: " + ", ".join(missing))
    return [by_code[code] for code in SANCTION_PAIR_CODES]


def render_approved_sanction_documents(context, language, execution_stage="SANCTION"):
    from sqlalchemy import select
    from app.shared.db import database, table
    from app.modules.documents.services.document_service import validate_document_pack, merge_html_templates
    values = dict(context.get("template_values") or {})
    value_table = table("documents", "application_template_values")
    templates = table("documents", "template_versions")
    with database("documents").connect() as conn:
        for saved in conn.execute(select(value_table.c.values_json).where(
                value_table.c.application_id == context["application"]["id"])).scalars():
            values.update(saved or {})
        rows = conn.execute(select(templates).where(
            templates.c.product_code.in_([context["product_code"], "*"]),
            templates.c.language == language, templates.c.approval_status == "APPROVED")).mappings().all()
    validity = (context.get("template_values") or {}).get("credit", {}).get("sanction_validity_days")
    if validity is not None:
        values.setdefault("credit", {})["sanction_validity_days"] = validity
    context = dict(context, template_values=values)
    approved = select_sanction_templates(rows, context, language, execution_stage)
    if execution_stage == "SANCTION":
        approved = require_sanction_pair(approved)
    failures = validate_document_pack(context, approved)
    if failures:
        raise ValueError("; ".join(item["message"] for item in failures))
    product = context.get("product") or {}
    return [(row, merge_html_templates([row], values, font_path=product.get("telugu_font_path"),
        letterhead_html=product.get("letterhead_html", ""))["pdf"]) for row in approved]
