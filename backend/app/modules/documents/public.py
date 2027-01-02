"""Public entry points for document pack management."""
from app.modules.documents.services.document_service import PDFRendererUnavailable

def create_router(actor_dependency, identify, context_loader):
    from app.modules.documents.api.router import create_router as build
    return build(actor_dependency, identify, context_loader)


def is_application_pack_signed(application_id):
    from sqlalchemy import select
    from app.shared.db import database, table
    packs = table("documents", "pack_versions")
    from app.modules.los.public import current_revision
    rev = current_revision(application_id)
    with database("documents").connect() as conn:
        rows = conn.execute(select(packs.c.source_hashes).where(packs.c.application_id == application_id,
            packs.c.status == "SIGNED")).scalars().all()
    return any((row or {}).get("case_data_revision", 0) == rev for row in rows)

__all__ = ["create_router", "is_application_pack_signed", "approved_kfs_stamp_amount", "render_approved_sanction_documents", "render_configured_sanction_documents", "prepare_workflow_documents", "prepare_configured_postops", "has_approved_postops_policy", "render_post_disbursal", "render_configured_postops", "select_sanction_templates", "PDFRendererUnavailable", "consolidated_sanction_readiness", "consolidated_sanction_preview", "render_consolidated_sanction_for_issue"]


def _active_approved_stamp_rule(state_code, document_type):
    from datetime import date

    from sqlalchemy import select

    from app.shared.db import database, table

    rules = table("documents", "stamp_duty_rules")
    today = date.today()
    with database("documents").connect() as conn:
        rule = conn.execute(select(rules).where(
            rules.c.state_code == state_code, rules.c.document_type == document_type,
            rules.c.approval_status == "APPROVED", rules.c.effective_from <= today
        ).order_by(rules.c.version.desc(), rules.c.id.desc()).limit(1)).mappings().one_or_none()
    return rule if rule and (not rule["effective_to"] or rule["effective_to"] >= today) else None


def approved_kfs_stamp_amount(state_code, sanctioned_amount):
    """Resolve only currently approved KFS stamp duty, using the existing master."""
    from decimal import Decimal

    rule = _active_approved_stamp_rule(state_code, "KFS")
    if not rule:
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


SANCTION_PAIR_CODES = ("ABFPL/PL/LD-01", "ABFPL/PL/LD-02")
# Existing catalogue codes have known purposes; other documents must be
# explicitly assigned by an administrator before entering the LOS workflow.
DEFAULT_POST_OPS_CODES = ("ABFPL/PL/LD-10", "ABFPL/PL/LD-14")


def document_execution_stage(row):
    if row.get("stage") != "PRE_DISBURSAL":
        return "POST_DISBURSAL"
    explicit = (row.get("condition_json") or {}).get("execution_stage")
    if explicit is not None:
        return explicit
    if row.get("doc_code") in SANCTION_PAIR_CODES:
        return "SANCTION"
    if row.get("doc_code") in DEFAULT_POST_OPS_CODES:
        return "POST_OPS"
    return "UNASSIGNED"


def select_sanction_templates(rows, context, language, execution_stage="SANCTION"):
    """Resolve current approved product assignments before filtering by execution phase."""
    from app.modules.documents.api.router import _condition_matches
    product = context.get("product_code")
    selected = {}
    for row in rows:
        if (row.get("approval_status") != "APPROVED"
                or row.get("language") != language or row.get("product_code") not in (product, "*")):
            continue
        key = row["doc_code"]
        rank = (row["product_code"] == product, row["version"])
        prior = selected.get(key)
        if prior is None or rank > prior[0]:
            selected[key] = (rank, dict(row))
    # Do not resurrect an older version or a wildcard when the newest approved
    # product-specific version was disabled or reassigned to another phase.
    result = [row for _, row in selected.values()
              if row.get("stage") == "PRE_DISBURSAL"
              and row.get("customer_facing") and row.get("include_in_pack")
              and document_execution_stage(row) == execution_stage
              and (row["doc_code"] in SANCTION_PAIR_CODES) == (execution_stage == "SANCTION")
              and _condition_matches(row.get("condition_json") or {}, context)]
    for row in result:
        roles = list(row.get("signers") or [])
        for role in ("co_borrower", "guarantor"):
            if not context.get(role) and not context.get(role + "_required"):
                roles = [item for item in roles if item != role]
        row["signers"] = roles
    return sorted(result, key=lambda row: (row["sort_order"], row["doc_code"]))


def require_sanction_pair(approved):
    by_code = {row["doc_code"]: row for row in approved}
    missing = [code for code in SANCTION_PAIR_CODES if code not in by_code]
    if missing:
        raise ValueError("Approve the respective Sanction Order (LD-01) and KFS (LD-02) templates in the selected language; missing: " + ", ".join(missing))
    return [by_code[code] for code in SANCTION_PAIR_CODES]


def prepare_workflow_documents(context, language, execution_stage="SANCTION"):
    from sqlalchemy import select
    from app.shared.db import database, table
    from app.modules.documents.services.document_service import validate_document_pack
    from app.modules.documents.services.execution_mapping import mapped_templates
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
        approved = mapped_templates(conn, table("documents", "execution_mappings"), rows, context, language, execution_stage)
    validity = (context.get("template_values") or {}).get("credit", {}).get("sanction_validity_days")
    if validity is not None:
        values.setdefault("credit", {})["sanction_validity_days"] = validity
    context = dict(context, template_values=values)
    if approved is None:
        approved = select_sanction_templates(rows, context, language, execution_stage)
    if execution_stage == "SANCTION":
        approved = require_sanction_pair(approved)
    if not approved:
        raise ValueError(f"No applicable approved PDF mapping for {context['product_code']} / {execution_stage} / {language}. Open Masters > Products > Documents > Generated PDF rules; select approved templates and have a different Admin approve the mapping.")
    failures = validate_document_pack(context, approved)
    if failures:
        raise ValueError("; ".join(item["message"] for item in failures))
    return context, approved


def render_approved_sanction_documents(context, language, execution_stage="SANCTION"):
    from app.modules.documents.services.document_service import merge_html_templates
    context, approved = prepare_workflow_documents(context, language, execution_stage)
    values = context["template_values"]
    product = context.get("product") or {}
    return [(row, merge_html_templates([row], values, font_path=product.get("telugu_font_path"),
        letterhead_html=product.get("letterhead_html", ""))["pdf"]) for row in approved]


def render_configured_sanction_documents(context, language):
    from app.modules.documents.services.sanction_policy import render_configured_sanction_documents as render
    return render(context, language)


def prepare_configured_postops(context, language):
    from app.modules.documents.services.postops_policy import prepare_configured_postops as prepare
    return prepare(context, language)


def render_configured_postops(context, language):
    from app.modules.documents.services.postops_policy import render_configured_postops as render
    return render(context, language)


def has_approved_postops_policy(context, language):
    """Legacy cases adopt the independent mapping once one is approved."""
    from sqlalchemy import select
    from app.shared.db import database, table
    configs = table("documents", "workflow_configurations")
    with database("documents").connect() as conn:
        return conn.execute(select(configs.c.id).where(configs.c.product_code == context["product_code"],
            configs.c.sub_product_code == (context.get("sub_product_code") or "STANDARD"),
            configs.c.language == language, configs.c.approval_status == "APPROVED").limit(1)).first() is not None


def render_post_disbursal(context, language):
    from app.modules.documents.services.postops_policy import render_post_disbursal as render
    return render(context, language)


def prepare_consolidated_sanction(context, language, *, separate_kfs=False):
    """Use the same approved content and saved inputs for readiness and rendering."""
    from sqlalchemy import select
    from app.shared.db import database, table
    from app.modules.documents.services.consolidated_sanction import (
        AGREEMENT_CODES,
        GUARANTEE_CODE,
        INSURANCE_CODE,
        fixed_pack_sections,
    )
    from app.modules.documents.services.fixed_sanction_formats import load_release_formats
    from app.modules.documents.services.sanction_policy import merge_collected_values
    rows = load_release_formats(language)
    if rows is None:
        required = list(AGREEMENT_CODES)
        if context.get("guarantors") or context.get("guarantor") or context.get("guarantor_required"):
            required.append(GUARANTEE_CODE)
        if context.get("insurance_election") == "OPT_IN":
            required.append(INSURANCE_CODE)
        raise ValueError("The final company-approved Personal / Employee Loan format is not installed. "
                         f"Missing {language} source sections: {', '.join(required)}. "
                         "Ask the release administrator to install the reviewed blank formats; no template-master setup is required.")
    values = table("documents", "application_template_values")
    with database("documents").connect() as connection:
        collected = connection.execute(select(values.c.source, values.c.values_json).where(
            values.c.application_id == context["application"]["id"])).all()
    context = dict(context, template_values=merge_collected_values(context.get("template_values") or {}, collected))
    try:
        return context, fixed_pack_sections(context, rows, language, separate_kfs=separate_kfs)
    except ValueError as exc:
        prefix = "Approve reusable legal section content for the selected language: "
        if str(exc).startswith(prefix):
            missing = str(exc)[len(prefix):]
            raise ValueError(f"Installed release lacks required sections: {missing}. Ask the release administrator for the reviewed blank legal formats.") from None
        raise


def consolidated_sanction_readiness(context, language, *, separate_kfs=False):
    from app.modules.documents.services.consolidated_sanction import fixed_signer_plan
    context, sections = prepare_consolidated_sanction(context, language, separate_kfs=separate_kfs)
    signers, blockers = fixed_signer_plan(context, sections)
    stamp = {}
    # The consolidated agreement is the stamped instrument; a separate KFS
    # and insurer form retain their own approved content. Never infer duty.
    try:
        stamp["agreement"] = consolidated_stamp_rule(context, "AGREEMENT")
    except ValueError as exc:
        blockers.append(str(exc))
    return {"ready": True, "signing_requirements_complete": not blockers, "execution_blockers": blockers,
        "slots": [{"name": slot, "signers": signers[slot], "stamp_rule": stamp.get(slot),
            "sections": [{"code": row["doc_code"], "name": row["title"], "template_id": row["id"]}
                         for row, _ in items]} for slot, items in sections.items()]}


def consolidated_stamp_rule(context, document_type):
    """Read current approved stamp master; zero must be an explicit rule."""
    from decimal import Decimal, InvalidOperation

    state_code = context.get("execution_state")
    if not state_code:
        raise ValueError("Confirm the execution state in Application KYC before signing.")
    rule = _active_approved_stamp_rule(state_code, document_type)
    if not rule:
        raise ValueError(f"Configure an active approved {document_type} stamp rule for the execution state.")
    try:
        formula = rule["rule_json"]
        kind = formula.get("calculation")
        if kind == "FLAT":
            amount = Decimal(str(formula["amount"]))
        elif kind == "PERCENT_OF_SANCTION":
            rate = Decimal(str(formula["rate_pct"]))
            principal = Decimal(str(context["approved_credit"]["amount"]))
            if not rate.is_finite() or not 0 <= rate <= 100 or not principal.is_finite() or principal <= 0:
                raise ValueError()
            amount = principal * rate / 100
        else:
            raise ValueError()
        if not amount.is_finite() or amount < 0:
            raise ValueError()
        if rule["cap_amount"] is not None:
            cap = Decimal(str(rule["cap_amount"]))
            if not cap.is_finite() or cap < 0:
                raise ValueError()
            amount = min(amount, cap)
        amount = amount.quantize(Decimal("0.01"))
    except (InvalidOperation, KeyError, TypeError, ValueError, AttributeError):
        raise ValueError(f"Correct the approved {document_type} stamp rule in Masters.") from None
    return {"id": rule["id"], "version": rule["version"], "state_code": state_code,
            "document_type": document_type, "amount": str(amount), "required": amount > 0}


def consolidated_sanction_preview(context, language, slot, *, separate_kfs=False):
    from app.modules.documents.services.consolidated_sanction import mark_review_pdf, render_pack_slot

    context, sections = prepare_consolidated_sanction(context, language, separate_kfs=separate_kfs)
    if slot not in sections:
        raise ValueError("This document does not apply to the current case and language.")
    result = render_pack_slot(context, slot, sections[slot])
    # Do not write anything extra on an insurer's original form.
    return result if slot == "insurance" else mark_review_pdf(result)


def render_consolidated_sanction_for_issue(context, language, *, separate_kfs=False):
    """Render approved, unmarked original PDFs; no review bytes are reused."""
    from app.modules.documents.services.consolidated_sanction import (
        fixed_signer_plan,
        render_pack_slot,
    )

    context, sections = prepare_consolidated_sanction(context, language, separate_kfs=separate_kfs)
    signers, blockers = fixed_signer_plan(context, sections)
    if blockers:
        raise ValueError("; ".join(blockers))
    stamp = consolidated_stamp_rule(context, "AGREEMENT")
    return {"revision": context.get("source_hashes", {}).get("case_data_revision"),
            "schedule": context.get("schedule"), "insurance_election_id": context.get("insurance_election_id"),
            "documents": [{"slot": slot, "signers": signers[slot],
                          "stamp_rule": stamp if slot == "agreement" else None,
                          **render_pack_slot(context, slot, items)}
                          for slot, items in sections.items()]}
