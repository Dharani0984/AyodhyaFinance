"""Local, non-issuable PL/LAP and insurance prefill review; never writes to the database.

Run from the project root. A real case requires the local development database,
an active admin employee ID and a private output folder. No provider calls.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from scripts.review_pl_word_sources import CSS, ROW_CANDIDATES, review_source

AMOUNT = "approved_credit.amount"
TENURE = "approved_credit.tenure_months"
RATE = "approved_credit.annual_interest_rate"
EMI = "approved_credit.emi"
APR = "schedule.apr_pct"
NET = "fee_breakup.net_disbursal"
TOTAL = "schedule.total_repayment"
LAN = "application.loan_account_number"
APP = "application.application_number"
# Ordered anonymous markers, after inspection of the exact LAP row label.
# Other markers (amount in words, multiple parties, dates, alternative clauses)
# deliberately remain unresolved.
LAP_ROWS = {
    "LD-01": {"Application / KFS proposal / account": (APP, None, LAN),
              "Loan amount / permitted end-use": AMOUNT, "Tenor / repayment": (TENURE, TENURE, EMI),
              "Interest rate / APR": (RATE, APR), "Total principal and interest / net proceeds": (TOTAL, NET)},
    "LD-02": dict(ROW_CANDIDATES["LD-02"]),
    "LD-03": {"Amount / declared purpose": AMOUNT, "Tenor / EMI / due date": (TENURE, EMI, TENURE),
              "Interest / APR": (RATE, APR), "Total principal and interest": TOTAL},
    "LD-05": {"Principal amount": AMOUNT, "Interest rate / commencement": RATE},
    "LD-06": {"Sanctioned principal": AMOUNT, "Loan Account / Agreement": LAN},
    "LD-07": {"Sanctioned / previously disbursed": AMOUNT},
    "LD-08": {"Loan Account / Agreement": LAN},
    "LD-10": {"Loan amount / tenor": (AMOUNT, TENURE), "Sum assured / benefit basis": "insurance.sum_assured",
              "Premium including applicable taxes": "insurance.premium_total"},
    "LD-12": {"Interest / APR": (RATE, APR), "Loan account / agreement date": LAN},
}

# PL mappings are scoped to the inspected blank source row and token order.
# Future payout, date, consent, schedule and signature evidence remains unfilled.
PL_ROWS = {code: dict(rows) for code, rows in ROW_CANDIDATES.items()}
PL_ROWS["LD-01"].update({
    "Application reference / date": APP, "Permitted purpose / tenor": ("application.purpose", TENURE),
    "Borrower": {"[Name]": "borrower.full_name", "[Address]": "borrower.current_address",
                 "[●]": ("borrower.email", "borrower.mobile")},
    "EMI / number / due date": (EMI, TENURE, None, None),
})
PL_ROWS["LD-03"].update({"Sanctioned amount / purpose": (AMOUNT, None, "application.purpose"),
                         "EMI / number / due date": (EMI, TENURE, None)})
PL_ROWS["LD-06"].update({
    "Borrower / Co-Borrower; Loan Account No.": (None, None, LAN),
    "Interest rate; APR": (RATE, APR), "Tenor; EMI; number of EMIs": (TENURE, EMI, TENURE),
})
PL_ROWS["LD-07"] = {"Sanctioned amount": AMOUNT, "A  Sanctioned amount": AMOUNT,
                    "H  Net disbursement A − B − C − D − E − F − G": NET}
PL_ROWS["LD-10"] = {"Sanctioned amount / tenor": (AMOUNT, TENURE),
                    "Sum assured / basis": "insurance.sum_assured",
                    "Premium": (None, None, "insurance.premium_total")}
PL_ROWS["LD-11"] = {"Loan Account No.": LAN}
PL_ROWS["LD-12"] = {"Loan Account No.": LAN, "Interest / APR": (RATE, APR),
                    "Tenor / EMI / monthly due day": (TENURE, EMI, None)}

# Only explicit saved case fields. Never select a policy, bank account, joint life
# or consent based on a sample's checked boxes or hard-coded customer values.
INSURANCE_KEYS = {
    "policy_number": ("insurance.master_policy_number",),
    "sum_assured": ("insurance.sum_assured",),
    "premium": ("insurance.premium_total",),
    "cover_term": ("insurance.cover_term_months",),
    "loan_term": (TENURE,),
    "interest_rate": (RATE,),
    "loan_account_no": ("application.loan_account_number",),
    "customer_id": ("application.customer_number",),
    "member_name": ("borrower.full_name",),
    "member_dob": ("borrower.date_of_birth",),
    "member_gender": ("borrower.gender",),
    "member_address": ("borrower.current_address",),
    "member_contact_no": ("borrower.mobile", "borrower.mobile_number"),
    "member_email": ("borrower.email", "borrower.email_address"),
    "nominee_name": ("insurance.nominee.name",),
    "nominee_dob": ("insurance.nominee.date_of_birth",),
    "nominee_mobile_no": ("insurance.nominee.mobile",),
    "nominee_address": ("insurance.nominee.address",),
    "nominee_relationship": ("insurance.nominee.relationship",),
}
MANUAL_INSURANCE = {
    "e_communication_consent", "data_consent", "declaration_place", "declaration_date",
    "assignment_place", "assignment_date", "assignment_witness_place", "assignment_witness_date",
    "filled_by", "scribe_full_name", "scribe_place", "scribe_date", "witness_place",
    "witness_date", "witness_signatory", "nominee_address_same",
}
TOKEN = re.compile(r"{{\s*([A-Za-z0-9_.-]+)\s*}}")


def scalar(values, key):
    item = values
    for part in key.split("."):
        if not isinstance(item, dict):
            return None
        item = item.get(part)
    if item is None or isinstance(item, (dict, list, tuple, bool)):
        return None
    return str(item) if str(item).strip() else None


class InsuranceFields(HTMLParser):
    """Inventory control names and privately identify sample literals for redaction."""
    def __init__(self):
        super().__init__()
        self.names = {}
        self.sample_values = set()
        self.in_sample_textarea = False

    def handle_starttag(self, tag, attrs):
        if tag not in {"input", "select", "textarea"}:
            return
        data = dict(attrs)
        name = data.get("name")
        if tag == "textarea":
            self.in_sample_textarea = True
        if (tag == "input" and data.get("type") not in {"radio", "checkbox"}
                and re.search(r"name|address|contact|mobile|email|account_no|customer_id|policy_number|ifsc", name or "")):
            val = data.get("value") or ""
            if len(val.strip()) > 5:
                self.sample_values.add(val.strip())
        if name and re.fullmatch(r"[a-zA-Z0-9_]{1,100}", name):
            self.names[name] = None


    def handle_endtag(self, tag):
        if tag == "textarea":
            self.in_sample_textarea = False

    def handle_data(self, data):
        if self.in_sample_textarea and len(data.strip()) > 5:
            self.sample_values.add(data.strip())


def insurance_review(path, values):
    parser = InsuranceFields()
    parser.feed(path.read_text(encoding="utf-8"))
    rows = []
    for name in parser.names:
        keys = INSURANCE_KEYS.get(name, ())
        key = next((k for k in keys if scalar(values, k) is not None), keys[0] if keys else None)
        value = scalar(values, key) if key else None
        status = ("MANUAL_EVIDENCE" if name in MANUAL_INSURANCE else
                  "SOURCE_NOT_MAPPED" if not key else "AVAILABLE" if value is not None else "MISSING_CASE_VALUE")
        rows.append({"field": name, "data_key": key, "status": status, "value": value})
    return rows


class InsuranceLayout(HTMLParser):
    """Preserve the supplied form layout in an inert, private review copy."""

    TAGS = frozenset({"div", "span", "p", "h1", "h2", "h3", "ol", "ul", "li", "b", "strong",
            "small", "footer", "sup", "br", "label", "table", "tr", "td", "th", "section"})
    ATTRS = frozenset({"class", "id", "for", "style", "colspan", "rowspan"})
    UNSAFE_CSS = re.compile(r"url\s*\(|@import|expression\s*\(|javascript:|<|\\", re.IGNORECASE)

    def __init__(self, rows, sample_values):
        super().__init__()
        self.rows = {r["field"]: r for r in rows}
        self.sample_values = sorted(sample_values, key=len, reverse=True)
        self.parts = []
        self.styles = []
        self.hidden = 0
        self.in_style = False
        self.in_body = False
        self.in_textarea = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag in {"script", "iframe", "object", "embed"}:
            self.hidden += 1
            return
        if self.hidden:
            return
        if tag == "style":
            self.in_style = True
            return
        if tag == "body":
            self.in_body = True
            return
        if not self.in_body:
            return
        if tag == "img":
            self.parts.append('<span class="review-logo">[Insurer logo asset pending]</span>')
            return
        tag = {"a": "span", "form": "section"}.get(tag, tag)
        if tag in {"input", "textarea"}:
            row = self.rows.get(data.get("name"), {})
            value = row.get("value") if row.get("status") == "AVAILABLE" else None
            attrs_out = self.safe_attrs(data)
            if tag == "textarea":
                self.parts.append(f'<textarea disabled{attrs_out}>{escape(str(value or ""))}</textarea>')
                self.in_textarea = True
                return
            kind = data.get("type", "text")
            if kind in {"radio", "checkbox"}:
                checked = (data.get("name") == "member_gender" and kind == "radio"
                           and value is not None and str(value).casefold() == str(data.get("value")).casefold())
                self.parts.append(f'<input disabled type="{kind}"{attrs_out}{" checked" if checked else ""}>')
            else:
                self.parts.append(f'<input disabled type="text"{attrs_out} value="{escape(str(value or ""), quote=True)}">')
            return
        if tag in self.TAGS:
            self.parts.append(f"<{tag}{self.safe_attrs(data)}>")

    def safe_attrs(self, data):
        return "".join(f' {key}="{escape(str(value), quote=True)}"' for key, value in data.items()
                       if key in self.ATTRS and value is not None and
                       (key != "style" or not self.UNSAFE_CSS.search(value)))

    def handle_endtag(self, tag):
        if tag in {"script", "iframe", "object", "embed"} and self.hidden:
            self.hidden -= 1
            return
        if self.hidden:
            return
        if tag == "style":
            self.in_style = False
            return
        if tag == "body":
            self.in_body = False
        if tag == "textarea":
            self.in_textarea = False
            return
        if not self.in_body:
            return
        tag = {"form": "section", "a": "span"}.get(tag, tag)
        if tag in self.TAGS and tag != "br":
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if self.hidden or self.in_textarea:
            return
        if self.in_style:
            if not self.UNSAFE_CSS.search(data):
                self.styles.append(data)
        elif self.in_body:
            for value in self.sample_values:
                data = data.replace(value, "[Review field]")
            self.parts.append(escape(data))


def insurance_layout_review(path, rows):
    source = path.read_text(encoding="utf-8")
    fields = InsuranceFields()
    fields.feed(source)
    parser = InsuranceLayout(rows, fields.sample_values)
    parser.feed(source)
    css = ('@page { size: A4; margin: 12mm; } '
           '.review-banner { color: #a32; font: bold 14px Arial; padding: 10px; border: 1px solid #a32; } '
           '.review-logo { font: 12px Arial; }')
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><style>'
            + "".join(parser.styles) + css + '</style></head><body>'
            '<div class="review-banner" data-source-review-only="true">REVIEW ONLY - NOT FOR SIGNING. '
            'Missing fields and insurer approval must be resolved.</div>'
            + "".join(parser.parts) + "</body></html>")


def review_document(path, code, values, *, product, row_candidates):
    _, inventory = review_source(path, code, product=product, row_candidates=row_candidates)
    bindings = {}
    for field in inventory["fields"]:
        key = field["candidate_data_key"]
        value = scalar(values, key) if key else None
        field["prefill_status"] = ("REVIEW_REQUIRED" if not key else
                                   "MISSING_CASE_VALUE" if value is None else "AVAILABLE")
        if key and value is not None:
            bindings[field["ref"]] = {"source_text": field["source_text"], "data_key": key}
    mapping = {"source_sha256": inventory["source_sha256"], "doc_code": inventory["doc_code"],
               "bindings": bindings}
    html, _ = review_source(path, code, mapping, product=product, row_candidates=row_candidates)
    # The conversion emits placeholders only for these source-bound occurrences.
    safe_keys = {binding["data_key"] for binding in bindings.values()}
    html = TOKEN.sub(lambda m: escape(scalar(values, m[1])) if m[1] in safe_keys else m[0], html)
    return html, inventory


def review_lap(path, code, values):
    return review_document(path, code, values, product="LAP", row_candidates=LAP_ROWS)


def load_case(application_id, employee_id, *, product_code="LAP_MORTGAGE"):
    # This is a database administrator's local CLI, not a login/authentication
    # endpoint. Still require an active admin and the existing LOS context loader.
    from app.shared import db  # noqa: F401 - loads backend/.env
    if os.getenv("ENVIRONMENT", "").lower() not in {"development", "dev", "test", "testing"}:
        raise ValueError("Review is restricted to development or test.")
    from app.modules.identity_org.public import role_codes
    from app.modules.los.public import load_document_context
    if not role_codes(employee_id).intersection({"ADMIN", "SUPER_ADMIN"}):
        raise ValueError("An active administrator is required for local case review.")
    try:
        context = load_document_context(application_id, employee_id)
    except Exception:  # noqa: BLE001 - local CLI must not leak database or customer details
        raise ValueError("Could not read the local case. Check application ID and database configuration.") from None
    if product_code not in {"LAP_MORTGAGE", "PERSONAL_EMPLOYEE"}:
        raise ValueError("Unsupported review product.")
    if context.get("product_code") != product_code:
        name = "LAP" if product_code == "LAP_MORTGAGE" else "Personal / Employee Loan"
        raise ValueError(f"Choose a {name} application. Do not mix product formats.")
    if not context.get("fee_breakup_locked"):
        raise ValueError("Issue the sanction to lock the fee breakup before prefill review.")
    return context.get("template_values") or {}


def page(fragment):
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><style>'
            + CSS + '</style></head><body>' + fragment + '</body></html>')


def write_review(src, ins, out, values, *, product="LAP", reference_page_count=None):
    if out.exists():
        raise ValueError("Choose a new private output directory.")
    if "private-documents" not in out.resolve().parts:
        raise ValueError("Output must be inside a private-documents folder, never a tracked source directory.")
    if product not in {"LAP", "PL"}:
        raise ValueError("Choose PL or LAP.")
    paths = sorted(src.glob("LAP_*.docx" if product == "LAP" else "[0-9][0-9]_*.docx"))
    if not paths:
        raise ValueError(f"No numbered {product} Word sources found.")
    row_candidates = LAP_ROWS if product == "LAP" else PL_ROWS
    pattern = r"LAP_(0[1-9]|1[0-7])_.+\.docx" if product == "LAP" else r"(0[1-9]|1[0-3])_.+\.docx"
    sections = []
    results = []
    used = set()
    for path in paths:
        match = re.fullmatch(pattern, path.name)
        if not match:
            raise ValueError(f"Unexpected {product} section name.")
        code = "LD-" + match[1]
        if code in used:
            raise ValueError(f"Duplicate {product} section; select a single edition.")
        used.add(code)
        html, inventory = review_document(path, code, values, product=product, row_candidates=row_candidates)
        counts = Counter(field["prefill_status"] for field in inventory["fields"])
        sections.append({"code": code, "counts": dict(counts)})
        results.append((code, html, inventory))
    declaration = src / ("LAP-HL-sod-DECLARATIONS.docx" if product == "LAP" else "Personal Loan DECLARATIONS.docx")
    if declaration.is_file():
        code = "DECLARATIONS"
        html, inventory = review_document(declaration, code, values, product=product, row_candidates=row_candidates)
        sections.append({"code": code, "counts": dict(Counter(f["prefill_status"] for f in inventory["fields"]))})
        results.append((code, html, inventory))
        paths.append(declaration)
    insurance = insurance_review(ins, values)
    out.mkdir(parents=True, mode=0o700)
    for code, html, inventory in results:
        (out / f"{code}.review.html").write_text(page(html), encoding="utf-8")
        (out / f"{code}.fields.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    # Avoid copying the filled sample: create a neutral field review, not an insurer form.
    rows = "".join("<tr>" + "".join(f"<td>{escape(str(x or ''))}</td>" for x in
        (r["field"], r["data_key"], r["status"], r["value"])) + "</tr>" for r in insurance)
    (out / "insurance-field-review.html").write_text(page(
        '<section data-source-review-only="true"><div class="review">REVIEW ONLY - NOT AN INSURANCE FORM</div>'
        '<table><tr><th>Field</th><th>Source</th><th>Status</th><th>Case value</th></tr>' + rows + "</table></section>"),
        encoding="utf-8")
    (out / "insurance-layout.review.html").write_text(insurance_layout_review(ins, insurance), encoding="utf-8")
    summary = {"status": "REVIEW_ONLY", "sections": sections,
               "insurance": [{k: v for k, v in row.items() if k != "value"} for row in insurance],
               "unclassified_files": [p.name for p in src.glob("*.docx") if p not in paths],
               "product": product,
               "main_agreement": ("NOT_SUPPLIED: LD-14 is property declaration, not the LAP Loan Agreement"
                                  if product == "LAP" else "NOT_SUPPLIED: approved blank main Loan Agreement required"),
               "reference_page_count": reference_page_count,
               "missing_case_keys": sorted({field["candidate_data_key"]
                   for _, _, inventory in results for field in inventory["fields"]
                   if field["prefill_status"] == "MISSING_CASE_VALUE"} |
                   {row["data_key"] for row in insurance if row["status"] == "MISSING_CASE_VALUE"}),
               "missing_numbered_sections": sorted({f"LD-{i:02d}" for i in range(1, 18 if product == "LAP" else 14)} - used)}
    (out / "review-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    parser.add_argument("insurance_html", type=Path)
    parser.add_argument("output_directory", type=Path)
    parser.add_argument("--product", choices=["LAP", "PL"], default="LAP")
    parser.add_argument("--reference-pdf", type=Path, help="Optional filled reference: count pages only, never reuse its content.")
    parser.add_argument("--application-id", type=int)
    parser.add_argument("--employee-id", type=int)
    args = parser.parse_args()
    if bool(args.application_id) != bool(args.employee_id):
        parser.error("Provide both application ID and administrator employee ID, or neither for inventory-only review.")
    try:
        product_code = "LAP_MORTGAGE" if args.product == "LAP" else "PERSONAL_EMPLOYEE"
        values = load_case(args.application_id, args.employee_id, product_code=product_code) if args.application_id else {}
        count = None
        if args.reference_pdf:
            from pypdf import PdfReader
            count = len(PdfReader(args.reference_pdf).pages)
        result = write_review(args.source_directory, args.insurance_html, args.output_directory, values,
                              product=args.product, reference_page_count=count)
    except ValueError as exc:
        parser.exit(1, f"Review stopped: {exc}\n")
    except Exception:  # noqa: BLE001 - local CLI must not leak database or customer details
        parser.exit(1, "Review stopped. Check local database, access, source files and output permissions.\n")
    print(json.dumps({"status": result["status"], "sections": result["sections"],
                      "insurance_counts": dict(Counter(r["status"] for r in result["insurance"])),
                      "main_agreement": result["main_agreement"],
                      "reference_page_count": result["reference_page_count"],
                      "missing_case_keys": result["missing_case_keys"],
                      "missing_numbered_sections": result["missing_numbered_sections"]}, indent=2))


if __name__ == "__main__":
    main()
