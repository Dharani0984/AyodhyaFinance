"""Fixed Personal/Employee loan pack composition, separate from execution.

Use only server-approved legal section templates. Reference PDFs supplied by
the business are samples, never an application-specific source of customer data.
"""
from hashlib import sha256
from io import BytesIO

from app.modules.documents.services.document_service import (
    merge_html_templates,
    validate_document_pack,
)
from app.modules.documents.services.pdf_form import is_pdf_form, read_form

PREFIX = "ABFPL/PL/"
AGREEMENT_CODES = tuple(PREFIX + code for code in ("LD-01", "LD-02", "LD-03", "LD-04", "LD-05", "LD-14"))
GUARANTEE_CODE = PREFIX + "LD-06"
KFS_CODE = PREFIX + "LD-02"
INSURANCE_CODE = "KOTAK/MEMBERSHIP"
PRODUCT = "PERSONAL_EMPLOYEE"


def fixed_pack_sections(context, templates, language, *, separate_kfs=False):
    """Return ordered PDF slots with section-specific data; never omit mandatory wording."""
    if context.get("product_code") != PRODUCT:
        raise ValueError("The consolidated pack is not approved for this product.")
    if language not in ("EN", "TE"):
        raise ValueError("Choose English or Telugu.")
    if context.get("insurance_offered") and context.get("insurance_election") not in ("OPT_IN", "OPT_OUT"):
        raise ValueError("Record the customer's insurance choice before document generation.")
    guarantors = list(context.get("guarantors") or ([context["guarantor"]] if context.get("guarantor") else []))
    if context.get("guarantor_required") and not guarantors:
        raise ValueError("Enter the required guarantor in Application data.")
    if guarantors:
        context = dict(context, guarantor=guarantors[0])
    ids = [person.get("party_id") for person in guarantors]
    if len(guarantors) > 1 and (None in ids or len(set(ids)) != len(ids)):
        raise ValueError("Each guarantor needs a unique party reference.")
    required = list(AGREEMENT_CODES)
    if guarantors:
        required.append(GUARANTEE_CODE)
    if context.get("insurance_election") == "OPT_IN":
        required.append(INSURANCE_CODE)
    selected = {}
    for row in templates:
        if (row.get("doc_code") not in required or row.get("approval_status") != "APPROVED"
                or row.get("language") != language or row.get("product_code") not in (PRODUCT, "*")):
            continue
        code = row["doc_code"]
        rank = (row["product_code"] == PRODUCT, row["version"])
        if code not in selected or rank > selected[code][0]:
            selected[code] = (rank, row)
    missing = [code for code in required if code not in selected]
    if missing:
        raise ValueError("Approve reusable legal section content for the selected language: " + ", ".join(missing))
    values = dict(context.get("template_values") or {})
    if guarantors:
        values["guarantor"] = guarantors[0]
    slots = {"agreement": []}
    validation_messages = []
    for code in required:
        row = selected[code][1]
        if ((row.get("condition_json") or {}).get("active") is False
                or not row.get("customer_facing") or not row.get("include_in_pack")
                or row.get("stage") != "PRE_DISBURSAL"
                or (not is_pdf_form(row) and not (row.get("html_body") or "").strip())):
            raise ValueError(f"Approved document {code} is not enabled with reusable content.")
        if code != INSURANCE_CODE and is_pdf_form(row):
            raise ValueError(f"Approved agreement section {code} must contain reusable HTML.")
        if code == INSURANCE_CODE and not is_pdf_form(row) and not (row.get("condition_json") or {}).get("insurer_replica_approved"):
            raise ValueError("Obtain insurer approval of the HTML insurance replica or supply a blank fillable PDF.")
        if is_pdf_form(row):
            read_form(row)
        slot = "insurance" if code == INSURANCE_CODE else "kfs" if code == KFS_CODE and separate_kfs else "agreement"
        for guarantor in guarantors if code == GUARANTEE_CODE else [None]:
            section_values = dict(values, **({"guarantor": guarantor} if guarantor else {}))
            # Signer policy is not derived from obsolete product template-role mappings.
            # Execution is intentionally not exposed until fixed per-party signing is implemented.
            template = dict(row, signers=[])
            failures = validate_document_pack(dict(context, template_values=section_values), [template])
            if failures:
                validation_messages.extend(failure["message"] for failure in failures)
            slots.setdefault(slot, []).append((template, section_values))
    if validation_messages:
        raise ValueError("; ".join(dict.fromkeys(validation_messages)))
    return slots


def render_pack_slot(context, slot, sections, *, pdf_renderer=None):
    product = context.get("product") or {}
    return merge_html_templates([row for row, _ in sections], {},
                section_values=[values for _, values in sections],
                font_path=product.get("telugu_font_path"),
                letterhead_html="" if slot == "insurance" else product.get("letterhead_html", ""),
                pdf_renderer=pdf_renderer)


def render_fixed_pack(context, templates, language, *, separate_kfs=False, pdf_renderer=None):
    slots = fixed_pack_sections(context, templates, language, separate_kfs=separate_kfs)
    return {slot: render_pack_slot(context, slot, sections, pdf_renderer=pdf_renderer)
            for slot, sections in slots.items()}


def fixed_signer_plan(context, slots):
    """Describe actual parties, never collapse several people into one role."""
    blockers = []
    roster = {}
    def party(role, item, key):
        name = str(item.get("full_name") or item.get("name") or "").strip()
        if not name or not key or key in roster:
            blockers.append(f"Confirm the name and unique party reference for {role}.")
            return None
        roster[key] = {"key": key, "role": role, "name": name}
        return roster[key]

    borrower = party("Borrower", context.get("application") or {}, "borrower")
    def group(role, source, legacy, required):
        people = context.get(source) or []
        if not people and context.get(legacy):
            # Historic singular records remain visible but cannot silently stand
            # in for a list of independently identified signing parties.
            blockers.append(f"Confirm {role} identities in Co-applicants and guarantors.")
            return []
        if required and not people:
            blockers.append(f"Add the required {role} in Application.")
        result = []
        for person in people:
            identifier = str(person.get("party_id") or "").strip()
            entry = party(role, person, f"{source}:{identifier}" if identifier else "")
            if entry:
                result.append(entry)
        return result

    co = group("Co-applicant", "co_applicants", "co_borrower", context.get("co_borrower_required"))
    guarantors = group("Guarantor", "guarantors", "guarantor", context.get("guarantor_required"))
    company_signers = [s for s in context.get("signers") or [] if s.get("role") == "company"]
    company = party("Company", company_signers[0] if len(company_signers) == 1 else {}, "company")
    primary = [borrower] if borrower else []
    signers = {"agreement": primary + co + guarantors + ([company] if company else [])}
    if "kfs" in slots:
        signers["kfs"] = primary + co
    if "insurance" in slots:
        signers["insurance"] = primary[:]
        if co:
            # Existing election schema has no reliable joint-life party selection.
            # Do not guess from a co-applicant's presence or first row.
            blockers.append("Confirm the insured co-applicant selection with the insurance provider; joint-life details are not recorded.")
    return signers, blockers


def mark_review_pdf(result):
    """Mark agreement/KFS preview bytes themselves, not just the download name."""
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas

    writer = PdfWriter(clone_from=PdfReader(BytesIO(result["pdf"])))
    for page in writer.pages:
        overlay = BytesIO()
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        pdf = canvas.Canvas(overlay, pagesize=(width, height))
        pdf.setFillColorRGB(0.55, 0.1, 0.1)
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawCentredString(width / 2, height - 15, "REVIEW ONLY - NOT ISSUED FOR SIGNING")
        pdf.save()
        page.merge_page(PdfReader(BytesIO(overlay.getvalue())).pages[0])
    output = BytesIO()
    writer.write(output)
    content = output.getvalue()
    return dict(result, pdf=content, sha256=sha256(content).hexdigest())
