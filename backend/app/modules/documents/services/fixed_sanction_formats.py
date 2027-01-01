"""Load reviewed, release-owned legal formats without a product mapping or template editor.

The release must contain actual company-approved, blank reusable content. No
customer sample, draft, or placeholder legal wording is shipped as a fallback.
"""
import base64
import json
from hashlib import sha256
from pathlib import Path

from app.modules.documents.services.consolidated_sanction import (
    AGREEMENT_CODES,
    GUARANTEE_CODE,
    INSURANCE_CODE,
    PRODUCT,
)

FORMAT_ROOT = Path(__file__).resolve().parent.parent / "fixed_formats"
CODES = {*AGREEMENT_CODES, GUARANTEE_CODE, INSURANCE_CODE}


def load_release_formats(language, root=None):
    """Return approved release rows, or None only when no release has been installed.

    Never fall back to DB rows for a partial, malformed or altered release.
    The deployment/review process controls the release directory, not LOS users.
    """
    if language not in {"EN", "TE"}:
        raise ValueError("Choose English or Telugu.")
    root = Path(root) if root is not None else FORMAT_ROOT
    manifest_path = root / language / "manifest.json"
    if not root.exists():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        version = manifest["version"]
        approval = manifest["approval_reference"]
        entries = manifest["sections"]
        if not isinstance(version, int) or version < 1 or not isinstance(approval, str) or not approval.strip():
            raise ValueError()
        if not isinstance(entries, list):
            raise TypeError()
        rows, seen = [], set()
        for entry in entries:
            code, filename, digest = entry["code"], entry["file"], entry["sha256"]
            if code not in CODES or code in seen or Path(filename).name != filename:
                raise ValueError()
            seen.add(code)
            path = manifest_path.parent / filename
            if path.resolve().parent != manifest_path.parent.resolve():
                raise ValueError()
            content = path.read_bytes()
            if not content or len(content) > 3 * 1024 * 1024 or sha256(content).hexdigest() != digest:
                raise ValueError()
            fields = entry["required_fields"]
            title = entry["title"]
            if not isinstance(fields, list) or any(not isinstance(f, str) or not f.strip() for f in fields) or not isinstance(title, str) or not title.strip():
                raise ValueError()
            config = {}
            html = ""
            if filename.endswith(".html"):
                html = content.decode("utf-8")
                if code == INSURANCE_CODE:
                    config["insurer_replica_approved"] = entry.get("insurer_replica_approved") is True
            elif code == INSURANCE_CODE and filename.endswith(".pdf"):
                config = {"template_format": "PDF_FORM", "pdf_base64": base64.b64encode(content).decode("ascii"),
                          "pdf_field_map": entry["pdf_field_map"]}
            else:
                raise ValueError()
            # Bind both source bytes and mapping/metadata to the issued section ID.
            identity = sha256(json.dumps({"entry": entry, "version": version, "approval": approval},
                                         sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
            rows.append({"id": "fixed:" + identity, "version": version, "doc_code": code, "title": title,
                         "product_code": PRODUCT, "language": language, "stage": "PRE_DISBURSAL",
                         "approval_status": "APPROVED", "customer_facing": True, "include_in_pack": True,
                         "html_body": html, "condition_json": config, "required_fields": fields})
        if not set(AGREEMENT_CODES).issubset(seen):
            raise ValueError()
        return rows
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("The company-approved loan format release is missing or invalid for this language. Ask the release administrator to install the reviewed formats; do not configure product documents.") from None
