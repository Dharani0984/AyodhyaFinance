"""Convert supplied blank PL Word sections into local, NON-ISSUABLE review HTML.

No database connection, approval, vendor transport, or case data. Field suggestions
are deliberately not executable bindings; the source owner must confirm each
occurrence and the legal wording before preparing an approved template.
"""
from __future__ import annotations

import argparse
import json
import re
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MARKER = "data-source-review-only"
# Do not interpret anonymous bullets, alternatives or signature lines as case data.
CANDIDATES = {
    "[Borrower Name]": "borrower.full_name",
    "[Co-Borrower Name]": "co_borrower.full_name",
    "[Guarantor Name]": "guarantor.full_name",
}
# These labels were inspected in the supplied English PL source. The suggestions
# are only attached to the first anonymous amount/rate marker in a matching cell,
# never to amount-in-words, policy options, dates or unrelated repeated bullets.
ROW_CANDIDATES = {
    "LD-01": {
        "Facility / sanctioned amount": "approved_credit.amount",
        "Annualised interest": "approved_credit.annual_interest_rate",
        "Annual Percentage Rate": "schedule.apr_pct",
        "EMI / number / due date": "approved_credit.emi",
        "Total repayment": "schedule.total_repayment",
        "Sanction validity": "credit.sanction_validity_days",
    },
    "LD-02": {
        "Sanctioned Loan amount (in Rupees)": "approved_credit.amount",
        "Loan term (year / months / days)": "approved_credit.tenure_months",
        "Interest rate (%) and type (fixed or floating or hybrid)": "approved_credit.annual_interest_rate",
        "Annual Percentage Rate (APR) (%)": "schedule.apr_pct",
        "Sanctioned Loan amount (in Rupees) (Sl. No. 2 of the KFS template – Part 1)": "approved_credit.amount",
        "Loan Term (in years / months / days) (Sl. No. 4 of the KFS template – Part 1)": "approved_credit.tenure_months",
        "Rate of Interest (Sl. No. 6 of the KFS template – Part 1)": "approved_credit.annual_interest_rate",
        "Fee / Charges payable (in Rupees)": "fee_breakup.total_fees",
        "Net disbursed amount (1 – 6) (in Rupees)": "fee_breakup.net_disbursal",
        "Total amount to be paid by the borrower (sum of 1 and 5) (in Rupees)": "schedule.total_repayment",
        "Annual Percentage Rate – Effective annualized interest rate (in percentage) (Sl. No. 9 of the KFS template – Part 1)": "schedule.apr_pct",
    },
    "LD-03": {"Sanctioned amount / purpose": "approved_credit.amount",
               "EMI / number / due date": "approved_credit.emi",
               "Total repayable": "schedule.total_repayment"},
    "LD-06": {"Sanctioned amount": "approved_credit.amount",
               "Interest rate; APR": "approved_credit.annual_interest_rate",
               "Tenor; EMI; number of EMIs": "approved_credit.tenure_months"},
}
TOKEN = re.compile(r"\[[^\[\]\r\n]+\]|●|_{3,}|[.…]{4,}")
CSS = """
@page { size: A4; margin: 18mm 14mm;
  @top-center { content: "REVIEW ONLY - NOT FOR SIGNING"; color: #a32; font: 8pt Arial; }
}
body { font: 10pt Arial, sans-serif; color: #111; }
p { margin: 4pt 0; white-space: pre-wrap; overflow-wrap: anywhere; }
h1, h2, h3 { break-after: avoid; margin: 8pt 0 4pt; }
table { width: 100%; border-collapse: collapse; margin: 5pt 0; table-layout: fixed; }
td { border: 0.5pt solid #999; padding: 3pt; vertical-align: top; overflow-wrap: anywhere; }
td p { margin: 2pt 0; }
.review { border: 1pt solid #a32; color: #a32; padding: 5pt; font-weight: bold; }
.review-ref { font-size: 7pt; color: #a32; }
mark { background: #fff3ce; }
.page-break { break-before: page; }
"""


def node(element, name):
    return element.find(W + name) if element is not None else None


def val(element, name, default=None):
    return element.get(W + name, default) if element is not None else default


def read_xml(archive, name):
    info = archive.getinfo(name)
    if info.file_size > 8_000_000:
        raise ValueError("Word XML exceeds the review size limit.")
    data = archive.read(info)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Word XML declarations with entities are not supported.")
    return ET.fromstring(data)


def run_text(run):
    parts = []
    for child in run:
        if child.tag == W + "t":
            parts.append(child.text or "")
        elif child.tag == W + "tab":
            parts.append("\t")
        elif child.tag in (W + "br", W + "cr"):
            parts.append("\n")
    return "".join(parts)


def run_style(run):
    props = node(run, "rPr")
    style = []
    for name, css in (("b", "font-weight:bold"), ("i", "font-style:italic"),
                      ("u", "text-decoration:underline")):
        prop = node(props, name)
        if prop is not None and val(prop, "val") not in ("0", "false", "none", "off"):
            style.append(css)
    size = val(node(props, "sz"), "val", "")
    if size.isdigit() and 12 <= int(size) <= 72:
        style.append(f"font-size:{int(size) / 2:g}pt")
    return ";".join(style)


class Review:
    def __init__(self, code, bindings=None, row_candidates=None):
        self.code = code
        self.row_candidates = ROW_CANDIDATES if row_candidates is None else row_candidates
        self.bindings = bindings or {}
        self.used_bindings = set()
        self.fields = []
        self.warnings = set()
        self.paragraphs = 0
        self.tables = 0

    def paragraph(self, element, location, candidate=None):
        self.paragraphs += 1
        props = node(element, "pPr")
        runs = list(element.iter(W + "r"))
        segments = [(run_text(run), run_style(run)) for run in runs]
        text = "".join(part for part, _ in segments)
        # Record occurrences, not global string replacements. Every anonymous bullet
        # or optional bracketed legal clause is assigned a separate review reference.
        anonymous_index = 0
        replacements = []
        for occurrence, match in enumerate(TOKEN.finditer(text), 1):
            token = match.group()
            suggestion = CANDIDATES.get(token)
            anonymous = candidate
            if isinstance(candidate, dict):
                suggestion = candidate.get(token, suggestion)
                anonymous = candidate.get("[●]")
            if token == "[●]":
                if isinstance(anonymous, tuple):
                    suggestion = anonymous[anonymous_index] if anonymous_index < len(anonymous) else None
                elif anonymous_index == 0:
                    suggestion = anonymous
                anonymous_index += 1
            ref = f"{self.code}-p{self.paragraphs:04d}-{occurrence:02d}"
            decision = self.bindings.get(ref)
            if decision:
                if decision.get("source_text") != token:
                    raise ValueError(f"Source field {ref} changed. Generate a new inventory.")
                key = decision.get("data_key")
                if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{1,100}", key):
                    raise ValueError(f"Choose a valid data key for {ref}.")
                if token.startswith(("_", "…", "....")):
                    raise ValueError(f"Do not bind signature lines or dotted blanks automatically: {ref}.")
                replacements.append((match.start(), match.end(), "{{" + key + "}}"))
                self.used_bindings.add(ref)
            self.fields.append({
                "ref": ref,
                "location": location,
                "paragraph": self.paragraphs,
                "offset": match.start(),
                "source_text": token,
                "context": text,
                "candidate_data_key": suggestion,
                "status": "MAPPED_FOR_REVIEW" if decision else "REVIEW_REQUIRED",
                "reviewed_data_key": decision.get("data_key") if decision else None,
            })
        if node(props, "numPr") is not None:
            self.warnings.add("Automatic Word list numbering needs visual review.")
        if any(child.tag in {W + "drawing", W + "pict", W + "fldChar", W + "instrText",
                             W + "ins", W + "del"} for child in element.iter()):
            self.warnings.add("Images, Word fields or tracked revisions require original-source comparison.")
        align = val(node(props, "jc"), "val", "")
        attrs = f' style="text-align:{align}"' if align in ("left", "center", "right", "justify") else ""
        style = val(node(props, "pStyle"), "val", "")
        tag = {"Title": "h1", "Heading1": "h1", "Heading2": "h2", "Heading3": "h3"}.get(style, "p")
        page_break = node(props, "pageBreakBefore") is not None or any(
            val(br, "type") == "page" for br in element.iter(W + "br"))
        if page_break:
            self.warnings.add("Source page breaks are not preserved; compare with the original layout.")
        # Keep text order and common inline emphasis. Field inventory retains the
        # original text even when a Word placeholder spans multiple styled runs.
        def render_span(part, css):
            return f'<span style="{css}">{escape(part)}</span>' if css else escape(part)

        # Preserve run formatting outside replacements, even when the token spans
        # runs. A resolved token is emitted once, using the starting run style.
        body_parts = []
        cursor = 0
        for part, css in segments:
            end = cursor + len(part)
            pos = cursor
            for start, stop, replacement in replacements:
                if stop <= cursor or start >= end:
                    continue
                if start >= cursor:
                    body_parts.append(render_span(part[pos-cursor:start-cursor], css))
                    body_parts.append(render_span(replacement, css))
                pos = max(pos, min(stop, end))
            body_parts.append(render_span(part[pos-cursor:], css))
            cursor = end
        body = "".join(body_parts)
        return f"<{tag}{attrs}>{body or '&nbsp;'}</{tag}>"

    def table(self, element, location):
        self.tables += 1
        rows = []
        active = {}
        for row_number, row in enumerate(element.findall(W + "tr"), 1):
            cells = []
            next_active = {}
            col = int(val(node(node(row, "trPr"), "gridBefore"), "val", "0"))
            if col:
                self.warnings.add("Word table grid offsets require layout review.")
                cells.append({"span": col, "rows": 1, "body": ""})
            previous = ""
            for cell_number, cell in enumerate(row.findall(W + "tc"), 1):
                props = node(cell, "tcPr")
                span = int(val(node(props, "gridSpan"), "val", "1"))
                if not 1 <= span <= 100:
                    raise ValueError("Unsupported Word table column span.")
                merge = node(props, "vMerge")
                key = (col, span)
                candidate = self.row_candidates.get(self.code, {}).get(previous)
                body = self.blocks(cell, f"{location}/row{row_number}/cell{cell_number}", candidate)
                previous = " ".join("".join(t.text or "" for t in p.iter(W + "t")).strip()
                                    for p in cell.findall(W + "p")).strip()
                if merge is not None and val(merge, "val", "continue") == "continue":
                    if key not in active:
                        raise ValueError("Inconsistent Word vertical table merge.")
                    # Nonempty continuation content must not be silently discarded.
                    if any((t.text or "").strip() for t in cell.iter(W + "t")):
                        raise ValueError("Nonempty Word vertical merge continuation needs review.")
                    entry = active[key]
                    entry["rows"] += 1
                    next_active[key] = entry
                else:
                    entry = {"span": span, "rows": 1, "body": body}
                    cells.append(entry)
                    if merge is not None:
                        next_active[key] = entry
                col += span
            rows.append(cells)
            active = next_active
        grid = node(element, "tblGrid")
        widths = [int(val(item, "w", "0")) for item in grid] if grid is not None else []
        total = sum(widths)
        colgroup = ("<colgroup>" + "".join(f'<col style="width:{width / total * 100:.4f}%">'
                    for width in widths) + "</colgroup>") if total > 0 else ""
        return "<table>" + colgroup + "".join("<tr>" + "".join(
            f'<td colspan="{cell["span"]}" rowspan="{cell["rows"]}">{cell["body"]}</td>'
            for cell in row) + "</tr>" for row in rows) + "</table>"

    def blocks(self, element, location, candidate=None):
        result = []
        for index, child in enumerate(element, 1):
            here = f"{location}/{index}"
            if child.tag == W + "p":
                text = "".join(t.text or "" for t in child.iter(W + "t"))
                result.append(self.paragraph(child, here, candidate))
                if "[●]" in text:
                    candidate = None
            elif child.tag == W + "tbl":
                result.append(self.table(child, here))
            elif child.tag not in (W + "sectPr", W + "tcPr"):
                self.warnings.add("Unsupported Word block requires original-source comparison.")
        return "".join(result)


def review_source(path, code, mapping=None, *, product="PL", row_candidates=None):
    """Return safe HTML and a source-bound occurrence inventory, never an issue template."""
    if product not in {"PL", "LAP"}:
        raise ValueError("Choose PL or LAP source product.")
    payload = path.read_bytes()
    if len(payload) > 15_000_000:
        raise ValueError("Word source exceeds the review size limit.")
    digest = sha256(payload).hexdigest()
    if mapping is not None and (mapping.get("source_sha256") != digest
                                or mapping.get("doc_code") != f"ABFPL/{product}/{code}"):
        raise ValueError("Field mapping belongs to a different Word source. Regenerate the inventory.")
    decisions = (mapping or {}).get("bindings", {})
    if not isinstance(decisions, dict) or any(not isinstance(value, dict) for value in decisions.values()):
        raise ValueError("Review bindings must be an object keyed by field reference.")
    review = Review(code, decisions, row_candidates)
    with ZipFile(BytesIO(payload)) as archive:
        root = read_xml(archive, "word/document.xml")
        body = node(root, "body")
        if body is None:
            raise ValueError("Word source has no document body.")
        html = review.blocks(body, "body")
        # Record header/footer separately: actual shared company letterhead/footer
        # is provided by the pack renderer; don't repeat static Word page fields.
        for name in sorted(archive.namelist()):
            if re.fullmatch(r"word/(header|footer)\d+\.xml", name):
                review.warnings.add("Original header/footer text is included for review, not repeated on pages.")
                html += f"<h3>{escape(name)}</h3>" + review.blocks(read_xml(archive, name), name)
    if set(decisions) != review.used_bindings:
        raise ValueError("Unknown or empty field binding. Regenerate and check the source inventory.")
    review.warnings.add("Review conversion is not a pixel-identical Word/PDF replica.")
    review.warnings.add("Confirm all clauses, optional choices, signature space and dynamic schedule rows.")
    manifest = {"source": path.name, "source_sha256": digest,
                "doc_code": f"ABFPL/{product}/{code}", "language": "EN",
                "status": "REVIEW_ONLY", "paragraphs": review.paragraphs, "tables": review.tables,
                "fields": review.fields, "warnings": sorted(review.warnings)}
    fragment = (f'<section {MARKER}="true"><div class="review">REVIEW ONLY - NOT FOR SIGNING '
                f'OR ISSUE ({escape(code)})</div>{html}</section>')
    return fragment, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_directory", type=Path)
    parser.add_argument("output_directory", type=Path)
    parser.add_argument("--mapping-directory", type=Path, help="Optional per-section reviewed bindings JSON.")
    args = parser.parse_args()
    if args.output_directory.exists():
        parser.error("Choose a new output directory. Existing review files are never overwritten.")
    paths = {}
    for path in sorted(args.source_directory.glob("*.docx")):
        match = re.match(r"(0[1-9]|1[0-4])_", path.name)
        if match:
            code = f"LD-{match.group(1)}"
            if code in paths:
                parser.error(f"Multiple source files for {code}; select only the approved edition.")
            paths[code] = path
    if not paths:
        parser.error("No numbered PL Word sources found.")
    mappings = {}
    if args.mapping_directory:
        if not args.mapping_directory.is_dir():
            parser.error("Choose an existing mapping directory.")
        for file in args.mapping_directory.glob("LD-*.bindings.json"):
            code = file.name.removesuffix(".bindings.json")
            if code not in paths:
                parser.error(f"Mapping {code} has no matching Word source.")
            mappings[code] = json.loads(file.read_text(encoding="utf-8"))
    reviewed = [(code, *review_source(path, code, mappings.get(code))) for code, path in paths.items()]
    args.output_directory.mkdir(parents=True)
    summary = []
    for code, fragment, manifest in reviewed:
        (args.output_directory / f"{code}.review.html").write_text(
            f'<!doctype html><html lang="en"><head><meta charset="utf-8"><style>{CSS}</style></head>'
            f"<body>{fragment}</body></html>", encoding="utf-8")
        (args.output_directory / f"{code}.fields.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        summary.append({"code": code, "source_sha256": manifest["source_sha256"],
                        "fields": len(manifest["fields"]), "tables": manifest["tables"]})
    required = ["LD-01", "LD-02", "LD-03", "LD-04", "LD-05", "LD-14"]
    result = {"status": "REVIEW_ONLY", "sections": summary,
              "missing_agreement_sections": [code for code in required if code not in paths],
              "unclassified_files": [p.name for p in args.source_directory.glob("*.docx") if p not in paths.values()]}
    (args.output_directory / "review-summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, ET.ParseError, BadZipFile, OSError) as exc:
        # No stack trace or raw document content in CLI errors.
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            raise SystemExit(f"Review could not be prepared: {exc}") from None
        raise SystemExit("Review could not be prepared. Check the Word source, binding JSON and output folder.") from None
