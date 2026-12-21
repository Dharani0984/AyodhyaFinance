"""Resolve independent, approved product mappings to immutable template version IDs."""
from sqlalchemy import select

PAIR = {"ABFPL/PL/LD-01", "ABFPL/PL/LD-02"}


def validate_assignment(rows, ids, product, stage, language):
    by_id = {row["id"]: row for row in rows}
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Select at least one distinct approved template version")
    result = []
    for ident in ids:
        row = by_id.get(ident)
        if not row or row["approval_status"] != "APPROVED" or not row.get("html_body", "").strip():
            raise ValueError(f"Template {ident} must have approved HTML wording")
        if row["product_code"] not in (product, "*") or row["language"] != language:
            raise ValueError(f"Template {ident} is for another product or language")
        if row["stage"] != ("POST_DISBURSAL" if stage == "POST_DISBURSAL" else "PRE_DISBURSAL") or not row["customer_facing"] or not row["include_in_pack"]:
            raise ValueError(f"Template {ident} is not eligible for this phase")
        if (row["doc_code"] in PAIR) != (stage == "SANCTION"):
            raise ValueError("Sanction is reserved for the Sanction Order and KFS")
        result.append(dict(row))
    codes = {row["doc_code"] for row in result}
    if len(codes) != len(result) or (stage == "SANCTION" and codes != PAIR):
        raise ValueError("Choose one version per document; Sanction requires both Sanction Order and KFS")
    return result


def mapped_templates(conn, mappings, rows, context, language, stage):
    """Return None only when no approved mapping exists (legacy compatibility)."""
    from app.modules.documents.api.router import _condition_matches
    product = context["product_code"]
    mapping = conn.execute(select(mappings).where(mappings.c.product_code == product,
        mappings.c.execution_stage == stage, mappings.c.language == language,
        mappings.c.approval_status == "APPROVED").order_by(mappings.c.version.desc()).limit(1)).mappings().one_or_none()
    if not mapping:
        pending = conn.execute(select(mappings.c.id).where(mappings.c.product_code == product,
            mappings.c.execution_stage == stage, mappings.c.language == language).limit(1)).first()
        if pending:
            raise ValueError(f"PDF mapping for {product} / {stage} / {language} is pending checker approval")
        return None
    selected = validate_assignment(rows, mapping["template_ids"], product, stage, language)
    result = []
    for row in selected:
        if not _condition_matches(row.get("condition_json") or {}, context):
            continue
        roles = list(row.get("signers") or [])
        for role in ("co_borrower", "guarantor"):
            if not context.get(role) and not context.get(role + "_required"):
                roles = [item for item in roles if item != role]
        row.update(signers=roles, mapping_revision_id=mapping["id"])
        result.append(row)
    return result
