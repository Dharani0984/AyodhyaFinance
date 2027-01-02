"""Pack validation, HTML rendering, PDF merging and immutable hashes."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from html import escape
from io import BytesIO
from itertools import pairwise
from pathlib import Path

from app.modules.documents.services.pdf_form import is_pdf_form, render_form

PLACEHOLDER = re.compile(r"{{\s*([a-zA-Z0-9_.-]+)\s*}}")
REPAYMENT_TABLE_KEY = "schedule.repayment_table"


def _decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _path(source, path):
    if isinstance(source, dict) and path in source:
        return source[path]
    current = source
    for part in str(path).split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def repayment_schedule_table(values):
    """Build a printable table from calculator rows, never from supplied HTML.

    Sanction schedules normally have periods, not calendar due dates. Show
    that explicitly instead of inventing a disbursal date or due date.
    """
    schedule = values.get("schedule") if isinstance(values, dict) else None
    rows = schedule.get("schedule") if isinstance(schedule, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1200:
        return None
    tenure = schedule.get("tenure_months")
    if tenure is not None and str(tenure) != str(len(rows)):
        return None
    dates = []
    cells = []
    for period, row in enumerate(rows, 1):
        if not isinstance(row, dict) or str(row.get("period")) != str(period):
            return None
        amounts = []
        for key in ("principal", "interest", "payment", "balance"):
            amount = _decimal(row.get(key))
            if amount is None or not amount.is_finite() or amount < 0 or amount >= Decimal("1e14"):
                return None
            amounts.append(f"{amount:.2f}")
        due = row.get("due_date")
        try:
            due = date.fromisoformat(str(due)) if due else None
        except ValueError:
            return None
        dates.append(due)
        cells.append((str(period), due.isoformat() if due else "Not fixed", *amounts))
    if any(dates) and (not all(dates) or any(a >= b for a, b in pairwise(dates))):
        return None
    headers = ("Instalment", "Due date", "Principal", "Interest", "Payment", "Closing principal")
    head = "".join(f'<th style="border:1px solid #666;padding:4px">{label}</th>' for label in headers)
    body = "".join("<tr>" + "".join(f'<td style="border:1px solid #666;padding:4px">{escape(value)}</td>' for value in row) + "</tr>" for row in cells)
    note = "" if all(dates) else "<p>Indicative schedule: calendar due dates are fixed after disbursement.</p>"
    return (note + '<table style="width:100%;border-collapse:collapse;font-size:9pt" border="1" cellpadding="4">'
            f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")


def template_value(values, key, *, pdf_form=False):
    if key == REPAYMENT_TABLE_KEY and not pdf_form:
        return repayment_schedule_table(values)
    return _path(values, key)


SOURCE_REVIEW_MESSAGE = "This Word source is review-only. Complete the field mapping and legal layout review before approving or issuing it."


def is_source_review(template):
    """Local conversion output is not approved legal content, even if mislabelled."""
    return bool((template.get("condition_json") or {}).get("source_review_only")
                or "data-source-review-only" in (template.get("html_body") or "").lower())


def template_data_keys(template):
    keys = set(template.get("required_fields") or [])
    if is_pdf_form(template):
        keys.update(key for key in (template.get("condition_json") or {}).get("pdf_field_map", {}).values() if key)
    else:
        keys.update(PLACEHOLDER.findall(template.get("html_body") or ""))
    return sorted(keys)


def missing_template_data(template, values):
    missing = []
    for key in template_data_keys(template):
        value = template_value(values, key, pdf_form=is_pdf_form(template))
        if value is None or isinstance(value, str) and not value.strip():
            missing.append(key)
    return missing


def has_guarantor(context):
    """Accept identified parties from the current list or the legacy section."""
    return bool(context.get("guarantor")) or any(
        isinstance(person, dict) and person.get("party_id")
        and str(person.get("full_name") or person.get("name") or "").strip()
        for person in (context.get("guarantors") or []))


def validate_document_pack(context: dict, templates: list[dict]) -> list[dict]:
    """Return every blocking validation issue; never silently fills a blank legal field."""
    failures = []

    def fail(code, message, field=None):
        failures.append({"code": code, "message": message, **({"field": field} if field else {})})

    application = context.get("application") or {}
    approved = context.get("approved_credit") or {}
    fees = context.get("locked_fee_breakup") or {}
    schedule = context.get("schedule") or {}
    kyc = context.get("kyc") or {}
    product = context.get("product") or {}

    if not templates:
        fail("TEMPLATES_MISSING", "No approved templates are available for this product and language.")
    for template in templates:
        if template.get("approval_status") != "APPROVED":
            fail("TEMPLATE_NOT_APPROVED", f"Template {template.get('doc_code')} is not approved.", template.get("doc_code"))
        if is_source_review(template):
            fail("TEMPLATE_SOURCE_REVIEW", SOURCE_REVIEW_MESSAGE, template.get("doc_code"))
        values = context.get("template_values") or {}
        missing = missing_template_data(template, values)
        if missing:
            fail("PLACEHOLDER_UNRESOLVED", f"Template {template.get('doc_code')} contains unresolved fields: {', '.join(missing)}.", template.get("doc_code"))
        required_fields = template.get("required_fields") or []
        for key in required_fields:
            value = template_value(context.get("template_values") or {}, key, pdf_form=is_pdf_form(template))
            if value is None or (isinstance(value, str) and not value.strip()):
                fail("MANDATORY_FIELD_BLANK", f"Required field {key} is blank for {template.get('doc_code')}.", key)
        available_signers = {signer.get("role") for signer in context.get("signers", [])}
        for signer_role in template.get("signers") or []:
            if signer_role not in available_signers:
                fail("SIGNER_DETAILS_MISSING", f"Signer details for {signer_role} are missing for {template.get('doc_code')}.", signer_role)

    if not application.get("application_number"):
        fail("APPLICATION_NUMBER_MISSING", "Application number is missing.", "application.application_number")
    if not approved:
        fail("CREDIT_DECISION_MISSING", "An approved credit decision is required.", "approved_credit")
    nominal = _decimal(approved.get("annual_interest_rate"))
    calculator_apr = _decimal(schedule.get("apr_pct"))
    if calculator_apr is None:
        fail("APR_NOT_CALCULATED", "APR must be returned by the approved schedule calculator.", "schedule.apr_pct")
    elif nominal is not None and calculator_apr + Decimal("0.000001") < nominal:
        fail("APR_BELOW_NOMINAL", "Calculated APR cannot be below the nominal annual interest rate.", "schedule.apr_pct")

    lower, upper = _decimal(product.get("rate_min_pa")), _decimal(product.get("rate_max_pa"))
    if lower is None or upper is None:
        fail("RATE_CORRIDOR_MISSING", "Approved product rate corridor is not configured.", "product.rate_min_pa/rate_max_pa")
    elif nominal is not None and (nominal < lower or nominal > upper) and not context.get("approved_deviation"):
        fail("RATE_OUTSIDE_CORRIDOR", "Approved interest rate is outside the product corridor and has no approved deviation.", "approved_credit.annual_interest_rate")

    rows = schedule.get("schedule") or []
    scheduled_total = sum((_decimal(row.get("payment")) or Decimal("0") for row in rows), Decimal("0"))
    declared_total = _decimal(schedule.get("total_repayment"))
    if not rows or declared_total is None or scheduled_total.quantize(Decimal("0.01")) != declared_total.quantize(Decimal("0.01")):
        fail("SCHEDULE_TOTAL_MISMATCH", "Total repayment must equal the sum of all scheduled payments.", "schedule.total_repayment")

    for source_key, approved_key, field in (("amount", "amount", "amount"),
        ("tenure_months", "tenure_months", "tenure_months"), ("emi", "emi", "emi")):
        expected = approved.get(approved_key)
        actual = schedule.get(source_key) if source_key == "emi" else (fees.get("gross_sanctioned_amount") if source_key == "amount" else schedule.get(source_key))
        if expected is None or actual is None:
            fail("APPROVED_TERM_MISSING", f"Approved {field} or generated value is missing.", field)
        elif field in {"amount", "emi"}:
            left, right = _decimal(expected), _decimal(actual)
            if left is None or right is None or left.quantize(Decimal("0.01")) != right.quantize(Decimal("0.01")):
                fail("APPROVED_TERM_MISMATCH", f"Generated {field} does not match the approved credit decision.", field)
        elif int(expected) != int(actual):
            fail("APPROVED_TERM_MISMATCH", "Generated tenure does not match the approved credit decision.", field)

    if not context.get("fee_breakup_locked"):
        fail("FEE_BREAKUP_NOT_LOCKED", "A locked fee breakup is required before pack generation.", "locked_fee_breakup")
    fee_expected = context.get("approved_fee_breakup") or {}
    for key in ("total_fees", "net_disbursal", "gross_sanctioned_amount"):
        left, right = _decimal(fees.get(key)), _decimal(fee_expected.get(key))
        if left is None or right is None or left.quantize(Decimal("0.01")) != right.quantize(Decimal("0.01")):
            fail("FEE_BREAKUP_MISMATCH", f"Locked {key.replace('_', ' ')} does not match the approved credit fee snapshot.", f"locked_fee_breakup.{key}")

    for key in ("full_name", "pan", "current_address"):
        application_value, kyc_value = application.get(key), kyc.get(key)
        if not application_value or not kyc_value:
            fail("KYC_FIELD_MISSING", f"Borrower {key.replace('_', ' ')} is required from KYC.", f"kyc.{key}")
        elif str(application_value).strip().casefold() != str(kyc_value).strip().casefold():
            fail("KYC_FIELD_MISMATCH", f"Borrower {key.replace('_', ' ')} does not match the verified KYC record.", f"kyc.{key}")

    if context.get("guarantor_required") and not has_guarantor(context):
        fail("GUARANTOR_REQUIRED", "The approved product requires a guarantor, but no guarantor is present.", "guarantor")
    return failures


class PDFRendererUnavailable(RuntimeError):
    """No supported HTML-to-PDF renderer could start or render the document."""


def chromium_pdf(html):
    # The existing React workspace installs Playwright and Windows already ships Edge.
    # Pass HTML through stdin and PDF through stdout; never put customer data in command arguments.
    script = Path(__file__).resolve().parents[5] / "frontend" / "scripts" / "render-document-pdf.mjs"
    node = shutil.which("node")
    if not node or not script.is_file():
        raise PDFRendererUnavailable("PDF renderer unavailable. Install frontend dependencies (npm ci) and Microsoft Edge, or configure WeasyPrint.")
    try:
        process = subprocess.run([node, str(script)], input=html.encode("utf-8"),
                                 capture_output=True, timeout=90, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PDFRendererUnavailable("PDF rendering could not start or timed out. Check the installed browser and retry.") from exc
    if process.returncode or not process.stdout.startswith(b"%PDF-"):
        raise PDFRendererUnavailable("PDF rendering failed. Ensure Microsoft Edge is installed and run npm ci in frontend, then retry.")
    return process.stdout


def select_pdf_renderer():
    mode = os.getenv("DOCUMENT_PDF_RENDERER", "auto").lower()
    if mode == "chromium":
        return chromium_pdf
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:
        if mode == "auto" and sys.platform == "win32":
            return chromium_pdf
        raise PDFRendererUnavailable("PDF renderer unavailable. Install WeasyPrint native libraries or configure DOCUMENT_PDF_RENDERER=chromium.") from exc

    def render(html):
        from weasyprint import default_url_fetcher
        def fetch(url):
            if url.startswith("data:"):
                return default_url_fetcher(url)
            raise ValueError("Remote and local file assets are disabled")
        try:
            return HTML(string=html, base_url=None, url_fetcher=fetch).write_pdf()
        except OSError as exc:
            raise PDFRendererUnavailable("PDF renderer native dependencies are unavailable.") from exc
    return render


def merge_html_templates(templates: list[dict], template_values: dict, *, font_path: str | None = None,
                         letterhead_html: str = "", pdf_renderer=None, section_values=None) -> dict:
    """Render each HTML template, merge pages and add document bookmarks and a pack footer."""
    if not templates:
        raise ValueError("At least one approved template is required")
    if any(is_source_review(template) for template in templates):
        raise ValueError(SOURCE_REVIEW_MESSAGE)
    font_path = font_path or os.getenv("DOCUMENT_TELUGU_FONT_PATH")
    if pdf_renderer is None and any(not is_pdf_form(template) for template in templates):
        pdf_renderer = select_pdf_renderer()

    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    if section_values is not None and len(section_values) != len(templates):
        raise ValueError("Each approved section requires one set of saved values.")
    rendered = []
    for index, template in enumerate(templates):
        values = template_values if section_values is None else section_values[index]
        if is_pdf_form(template):
            rendered.append((template, render_form(template, values, _path)))
            continue
        body = template.get("html_body") or ""
        def replace(match, values=values):
            key = match.group(1)
            value = template_value(values, key)
            if value is None or (isinstance(value, str) and not value.strip()):
                raise ValueError(f"Unresolved or blank template field: {key}")
            # Only the server-built schedule table is markup. Every ordinary
            # field (including text supplied by a borrower) is escaped as before.
            return value if key == REPAYMENT_TABLE_KEY else escape(str(value))
        html_body = PLACEHOLDER.sub(replace, body)
        rendered.append((template, pdf_renderer(f"<!doctype html><html><head><meta charset='utf-8'><style>{_font_css(font_path)}</style></head><body>{letterhead_html}{html_body}</body></html>")))

    # A standalone insurer form retains the insurer's catalog and optional
    # content layers. Do not merge pages, add a footer, or recreate its layout.
    if len(rendered) == 1 and is_pdf_form(rendered[0][0]):
        template, content = rendered[0]
        total = len(PdfReader(BytesIO(content)).pages)
        return {"pdf": content, "sha256": sha256(content).hexdigest(), "page_count": total,
                "sections": [{"doc_code": template.get("doc_code"), "title": template.get("title"),
                              "first_page": 1, "page_count": total,
                              "template_version_id": template.get("id")}],
                "generated_at": datetime.now(timezone.utc).isoformat()}

    writer = PdfWriter()
    sections = []
    untouched_pages = set()
    for template, payload in rendered:
        reader = PdfReader(BytesIO(payload))
        first = len(writer.pages)
        for page in reader.pages:
            writer.add_page(page)
        if is_pdf_form(template):
            untouched_pages.update(range(first + 1, len(writer.pages) + 1))
        writer.add_outline_item(title=str(template.get("title") or template.get("doc_code")), page_number=first)
        sections.append({"doc_code": template.get("doc_code"), "title": template.get("title"),
                         "first_page": first + 1, "page_count": len(reader.pages), "template_version_id": template.get("id")})

    total = len(writer.pages)
    if total == 0:
        raise ValueError("Generated pack has no pages")
    font_name = "Helvetica"
    if font_path and Path(font_path).is_file():
        try:
            pdfmetrics.registerFont(TTFont("DocumentFooter", font_path)); font_name = "DocumentFooter"
        except Exception:
            font_name = "Helvetica"
    section_by_page = {}
    for section in sections:
        for page_number in range(section["first_page"], section["first_page"] + section["page_count"]):
            section_by_page[page_number] = section["doc_code"]
    for page_number, page in enumerate(writer.pages, 1):
        if page_number in untouched_pages:
            continue
        media = page.mediabox
        width, height = float(media.width), float(media.height)
        overlay_bytes = BytesIO()
        pdf = canvas.Canvas(overlay_bytes, pagesize=(width, height))
        pdf.setFont(font_name, 7)
        pdf.drawString(32, 18, str(section_by_page.get(page_number, "")))
        pdf.drawRightString(width - 32, 18, f"Page {page_number} of {total}")
        pdf.save(); overlay_bytes.seek(0)
        page.merge_page(PdfReader(overlay_bytes).pages[0])
    output = BytesIO(); writer.write(output)
    content = output.getvalue()
    return {"pdf": content, "sha256": sha256(content).hexdigest(), "page_count": total, "sections": sections,
            "generated_at": datetime.now(timezone.utc).isoformat()}


def _font_css(font_path):
    if not font_path:
        return "@page{size:A4;margin:22mm 16mm 18mm}"
    font = Path(font_path)
    if not font.is_file():
        raise PDFRendererUnavailable("Configured document font is missing. Check DOCUMENT_TELUGU_FONT_PATH.")
    safe = "data:font/ttf;base64," + base64.b64encode(font.read_bytes()).decode("ascii")
    return "@font-face{font-family:DocumentTelugu;src:url('" + safe + "')} body{font-family:DocumentTelugu,sans-serif} @page{size:A4;margin:22mm 16mm 18mm}"


def calculate_schedule_total(schedule: dict) -> Decimal:
    return sum((_decimal(row.get("payment")) or Decimal("0") for row in schedule.get("schedule", [])), Decimal("0")).quantize(Decimal("0.01"))


def sha256_json(value):
    return sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()




def add_mock_signature_stamps(pdf_bytes: bytes, signers: list[dict], signed_at: str) -> dict:
    """Create a valid, visibly MOCK-stamped PDF for deterministic development outcomes."""
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    reader = PdfReader(BytesIO(pdf_bytes))
    writer = PdfWriter()
    labels = [f"MOCK SIGNED · {item.get('name', '')} · {signed_at} · {item.get('method', '')}" for item in signers]
    for original in reader.pages:
        page = writer.add_page(original)
        media = page.mediabox
        overlay_buffer = BytesIO()
        pdf = canvas.Canvas(overlay_buffer, pagesize=(float(media.width), float(media.height)))
        pdf.setFont("Helvetica", 6)
        for index, label in enumerate(labels):
            pdf.drawString(32, 28 + index * 8, label[:180])
        pdf.save(); overlay_buffer.seek(0)
        page.merge_page(PdfReader(overlay_buffer).pages[0])
    out = BytesIO(); writer.write(out); content = out.getvalue()
    return {"pdf": content, "sha256": sha256(content).hexdigest(), "page_count": len(writer.pages)}


__all__ = ["add_mock_signature_stamps", "calculate_schedule_total", "merge_html_templates", "sha256_json", "validate_document_pack"]
