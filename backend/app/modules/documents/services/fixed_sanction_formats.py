"""Load reviewed, release-owned legal formats without a product mapping or template editor.

The release must contain actual company-approved, blank reusable content. No
customer sample, draft, or placeholder legal wording is shipped as a fallback.
"""
import base64
import json
import os
import re
from hashlib import sha256
from html import unescape
from pathlib import Path

from app.modules.documents.services.consolidated_sanction import (
    AGREEMENT_CODES,
    GUARANTEE_CODE,
    INSURANCE_CODE,
    PRODUCT,
)
from app.modules.documents.services.document_service import is_source_review
from app.modules.documents.services.pdf_form import is_pdf_form, read_form

FORMAT_ROOT = Path(__file__).resolve().parent.parent / "fixed_formats"
CODES = {*AGREEMENT_CODES, GUARANTEE_CODE, INSURANCE_CODE}
RELEASE_MESSAGE = "The company-approved loan format release is missing or invalid for this language."


def _section_row(entry, language, version, approval, directory):
    code = entry["code"]
    filename, digest = entry["file"], entry["sha256"]
    if (not isinstance(filename, str) or not filename or "/" in filename or "\\" in filename
            or Path(filename).name != filename or filename in (".", "..")):
        raise ValueError("Use a legal source file in the language release folder.")
    path = directory / filename
    if path.resolve().parent != directory.resolve():
        raise ValueError("Use a legal source file in the language release folder.")
    try:
        content = path.read_bytes()
    except OSError:
        raise ValueError("The listed source file is missing or unreadable.") from None
    if not content or len(content) > 3 * 1024 * 1024:
        raise ValueError("The source must be nonempty and no larger than 3 MB.")
    if sha256(content).hexdigest() != digest:
        raise ValueError("The source file differs from its approved hash; restore or re-review it.")
    fields, title = entry["required_fields"], entry["title"]
    if (not isinstance(fields, list) or any(not isinstance(f, str) or not f.strip() for f in fields)
            or not isinstance(title, str) or not title.strip()):
        raise ValueError("Supply a title and a list of required data keys.")
    config, html = {}, ""
    if filename.endswith(".html"):
        try:
            html = content.decode("utf-8")
        except UnicodeError:
            raise ValueError("Save the approved HTML source in UTF-8.") from None
        if code == INSURANCE_CODE:
            config["insurer_replica_approved"] = entry.get("insurer_replica_approved") is True
            if not config["insurer_replica_approved"]:
                raise ValueError("Obtain insurer approval of the HTML replica or use the approved blank PDF form.")
    elif code == INSURANCE_CODE and filename.endswith(".pdf"):
        config = {"template_format": "PDF_FORM", "pdf_base64": base64.b64encode(content).decode("ascii"),
                  "pdf_field_map": entry["pdf_field_map"]}
    else:
        raise ValueError("Use reviewed HTML for Agreement sections or an applicable insurer PDF form.")
    identity = sha256(json.dumps({"entry": entry, "version": version, "approval": approval},
                               sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    row = {"id": "fixed:" + identity, "version": version, "doc_code": code, "title": title,
           "product_code": PRODUCT, "language": language, "stage": "PRE_DISBURSAL",
           "approval_status": "APPROVED", "customer_facing": True, "include_in_pack": True,
           "html_body": html, "condition_json": config, "required_fields": fields}
    if is_source_review(row):
        raise ValueError("This is a review-only source; the final approved legal format is required.")
    if re.search(r"\[\s*[●•]\s*\]", unescape(html)):
        raise ValueError("Unmapped Word placeholders remain. Replace each with its reviewed case data key before release.")
    if is_pdf_form(row):
        read_form(row)
    return row


def release_format_root():
    """Allow a release administrator to keep approved legal assets outside Git.

    No fallback to bundled content on a configured but missing private path.
    """
    configured = os.getenv("SANCTION_FORMATS_ROOT", "").strip()
    if not configured:
        return FORMAT_ROOT
    root = Path(configured).expanduser()
    if not root.is_absolute():
        raise ValueError("Set SANCTION_FORMATS_ROOT to an absolute private release directory.")
    return root


def load_release_formats(language, root=None):
    """Report every invalid section but never return a partial release."""
    if language not in {"EN", "TE"}:
        raise ValueError("Choose English or Telugu.")
    root = Path(root) if root is not None else release_format_root()
    directory = root / language
    manifest_path = directory / "manifest.json"
    if not root.exists():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        version, approval, entries = manifest["version"], manifest["approval_reference"], manifest["sections"]
        if type(version) is not int or version < 1 or not isinstance(approval, str) or not approval.strip():
            raise ValueError()
        if not isinstance(entries, list):
            raise TypeError()
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        raise ValueError(f"{RELEASE_MESSAGE} Install a valid manifest.json with a company approval reference, version and section list.") from None
    rows, seen, issues = [], set(), []
    for entry in entries:
        code = entry.get("code") if isinstance(entry, dict) else None
        if not isinstance(code, str) or code not in CODES:
            issues.append("The manifest contains an unknown or missing section code.")
            continue
        if code in seen:
            issues.append(f"{code}: Duplicate section.")
            continue
        seen.add(code)
        try:
            rows.append(_section_row(entry, language, version, approval, directory))
        except ValueError as exc:
            issues.append(f"{code}: {exc}")
        except (OSError, KeyError, TypeError, AttributeError):
            issues.append(f"{code}: Complete the required source and mapping metadata.")
    for code in AGREEMENT_CODES:
        if code not in seen:
            issues.append(f"{code}: Approved section missing.")
    if issues:
        raise ValueError(f"{RELEASE_MESSAGE} " + " ".join(dict.fromkeys(issues)) +
                         " Ask the release administrator to install the reviewed formats; do not configure product documents.")
    return rows
