"""SignDesk v2 create APIs; safe environment selection and explicit pending states."""
import base64
import json
import math
import os
import re
from decimal import Decimal, ROUND_CEILING
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlsplit

from io import BytesIO
from pypdf import PdfReader

ENVIRONMENTS = {"local": "LOCAL", "development": "LOCAL", "dev": "LOCAL",
                "test": "LOCAL", "testing": "LOCAL", "uat": "UAT", "staging": "UAT",
                "production": "PRODUCTION", "prod": "PRODUCTION"}
STAMP_STATES = frozenset("AN AP AR AS BR CG CH DL GA GJ HP HR JH JK KA KL MH ML MN MP MZ OD PB PY RJ SK TG TN TR TS UK UP WB CT OR".split())
UAT_URLS = {
    "ESIGN": "https://in-sign.staging-signdesk.com/api/signRequest",
    "ESTAMP": "https://in-stamp.staging-signdesk.com/api/v2/estamp/requestStampPaper",
}


def _environment():
    return ENVIRONMENTS.get(os.getenv("ENVIRONMENT", os.getenv("Environment", "production")).strip().lower())


def _provider_environment():
    app = _environment()
    target = os.getenv("SIGNDESK_ENVIRONMENT", app or "").strip().upper()
    if target not in {"LOCAL", "UAT", "PRODUCTION"} or not app:
        return None
    if app == "PRODUCTION" and target != "PRODUCTION" or app != "PRODUCTION" and target == "PRODUCTION":
        return None
    return target


def _credentials(target, service):
    prefix = f"SIGNDESK_{target}_{service}_"
    return (os.getenv(prefix + "APPLICATION_ID", "").strip(),
            os.getenv(prefix + "REST_API_KEY", "").strip(),
            os.getenv(prefix + "REQUEST_URL", "").strip())


UAT_JSON_FIELDS = {
    "COMPANY_JSON": "Approved legal name and first-party address (street_address, city, two-letter state code).",
    "KFS_CATEGORIES_JSON": "Approved state/product mapping to positive integer vendor article codes.",
    "SIGNATURE_POSITIONS_JSON": "Document code to signer-role rectangles (x1, y1, x2, y2); legacy SANCTION_ORDER/KFS single borrower rectangles accepted.",
}


def _nonempty_string(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_company(value):
    if not isinstance(value, dict) or set(value) != {"name", "address"}:
        return False
    name, address = value["name"], value["address"]
    if not _nonempty_string(name) or not re.fullmatch(r"[A-Za-z0-9\s]+", name):
        return False
    if not isinstance(address, dict) or not {"street_address", "city", "state"} <= address.keys():
        return False
    if not address.keys() <= {"street_address", "city", "state", "locality", "pincode", "country"}:
        return False
    if not all(_nonempty_string(v) for v in address.values()):
        return False
    return (3 <= len(address["street_address"]) <= 200
            and bool(re.fullmatch(r"[A-Za-z0-9,.:/\s-]+", address["street_address"]))
            and len(address["city"]) <= 30
            and bool(re.fullmatch(r"[A-Za-z0-9]+[A-Za-z0-9 ]*", address["city"]))
            and address["state"] in STAMP_STATES
            and ("locality" not in address or bool(re.fullmatch(r"[A-Za-z0-9,.:/\s-]+", address["locality"])))
            and ("pincode" not in address or bool(re.fullmatch(r"[0-9]{6}", address["pincode"])))
            and ("country" not in address or address["country"] in {"India", "india"}))


def _valid_categories(value):
    return (isinstance(value, dict) and bool(value)
            and all(state in STAMP_STATES and isinstance(products, dict) and bool(products)
                    and all(_nonempty_string(product) and product == product.strip().upper()
                            and type(category) is int and category > 0
                            for product, category in products.items())
                    for state, products in value.items()))


def _valid_rectangle(coords):
    return (isinstance(coords, dict) and set(coords) == {"x1", "y1", "x2", "y2"}
            and all(type(v) is int or (type(v) is float and math.isfinite(v)) for v in coords.values())
            and 0 <= coords["x1"] < coords["x2"] and 0 <= coords["y1"] < coords["y2"])


def _valid_positions(value):
    return (isinstance(value, dict) and bool(value) and all(
        isinstance(key, str) and bool(key) and (_valid_rectangle(coords) or (
            isinstance(coords, dict) and bool(coords) and set(coords) <= {"borrower", "co_borrower", "guarantor", "company"}
            and all(_valid_rectangle(rect) for rect in coords.values())))
        for key, coords in value.items()))


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _uat_json_configuration(require_stamp=True):
    """Return validated private values plus public, value-free diagnostics."""
    validators = {"COMPANY_JSON": _valid_company, "KFS_CATEGORIES_JSON": _valid_categories,
                  "SIGNATURE_POSITIONS_JSON": _valid_positions}
    if not require_stamp:
        validators = {"SIGNATURE_POSITIONS_JSON": _valid_positions}
    values, checks = {}, []
    for field, validator in validators.items():
        name = "SIGNDESK_UAT_" + field
        raw = os.getenv(name, "").strip()
        status = "MISSING"
        if raw:
            try:
                value = json.loads(raw, object_pairs_hook=_unique_json_object)
                if not validator(value):
                    raise ValueError("Invalid schema")
            except (ValueError, TypeError, RecursionError):
                status = "INVALID"
            else:
                status = "CONFIGURED"
                values[field] = value
        checks.append({"name": name, "status": status, "detail": UAT_JSON_FIELDS[field]})
    return values, checks


def signdesk_uat_inputs(product_code, state_code, require_stamp=True):
    """Private validated request inputs; never return these in case diagnostics."""
    values, checks = _uat_json_configuration(require_stamp)
    if any(check["status"] != "CONFIGURED" for check in checks):
        raise ValueError("SignDesk UAT JSON configuration is incomplete")
    if not require_stamp:
        return None, None, values["SIGNATURE_POSITIONS_JSON"]
    category = values["KFS_CATEGORIES_JSON"].get(state_code, {}).get(product_code)
    if category is None:
        raise ValueError("No approved KFS vendor category configured for this state and product")
    return values["COMPANY_JSON"], category, values["SIGNATURE_POSITIONS_JSON"]


def signdesk_configuration(product_code=None, require_stamp=True):
    target = _provider_environment()
    if not target:
        return {"environment": "UNKNOWN", "app_environment": _environment() or "UNKNOWN",
                "mode": "DISABLED", "ready": False, "start_ready": False,
                "credentials_configured": False, "endpoints_configured": False,
                "configuration_checks": [{"name": "ENVIRONMENT / SIGNDESK_ENVIRONMENT",
                  "status": "INVALID", "detail": "Select LOCAL or UAT app environment for UAT provider; production isolation is mandatory."}],
                "message": "Invalid SignDesk environment selection."}
    prefix = f"SIGNDESK_{target}_"
    mode = os.getenv(prefix + "MODE", "DISABLED").strip().upper()
    services = UAT_URLS if require_stamp else {"ESIGN": UAT_URLS["ESIGN"]}
    credentials = all(all(_credentials(target, service)[:2]) for service in services)
    endpoints = target == "UAT" and all(_credentials(target, service)[2] == url for service, url in services.items())
    ready = mode == "MOCK" and target != "PRODUCTION"
    checks, states = [], []
    start_ready = False
    if target == "UAT" and mode == "SIGNDESK":
        for service, expected_url in services.items():
            app_id, api_key, url = _credentials(target, service)
            for field, value in (("APPLICATION_ID", app_id), ("REST_API_KEY", api_key)):
                checks.append({"name": f"{prefix}{service}_{field}",
                               "status": "CONFIGURED" if value else "MISSING",
                               "detail": "Service-specific UAT credential; presence only, not authentication."})
            checks.append({"name": f"{prefix}{service}_REQUEST_URL",
                           "status": "CONFIGURED" if url == expected_url else "INVALID" if url else "MISSING",
                           "detail": f"Expected documented UAT endpoint: {expected_url}"})
        values, json_checks = _uat_json_configuration(require_stamp)
        checks.extend(json_checks)
        states = sorted(state for state, products in values.get("KFS_CATEGORIES_JSON", {}).items()
                        if product_code is None or product_code in products)
        if require_stamp and product_code is not None and not states and "KFS_CATEGORIES_JSON" in values:
            checks.append({"name": "KFS category for current product", "status": "MISSING",
                           "detail": "Configure a vendor-approved state/category mapping for this case product."})
        start_ready = (not require_stamp or bool(states)) and all(check["status"] == "CONFIGURED" for check in checks)
    if ready:
        message = "Test simulation only. No customer request or legally valid stamp/signature is created."
    elif start_ready:
        message = ("UAT configuration validated locally. Select an approved state; signed PDF retrieval is not enabled." if require_stamp else "UAT signing configuration validated locally. No KFS stamp requested for this manifest; signed PDF retrieval is not enabled.")
    elif target == "UAT" and mode == "SIGNDESK":
        message = "SignDesk UAT configuration incomplete. Resolve the missing or invalid requirements below before starting."
    elif target == "PRODUCTION":
        message = "Production transport is disabled."
    elif mode == "SIGNDESK":
        message = "SignDesk creation is supported only in UAT."
    else:
        message = f"Configure {prefix}MODE in backend .env."
    return {"environment": target, "app_environment": _environment(),
            "mode": mode if mode in {"MOCK", "SIGNDESK"} else "DISABLED",
            "ready": ready, "start_ready": start_ready, "credentials_configured": credentials,
            "endpoints_configured": endpoints, "configuration_checks": checks,
            "configured_execution_states": states, "requires_stamp": require_stamp, "message": message}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post(service, payload):
    if not signdesk_configuration(require_stamp=service != "ESIGN")["start_ready"]:
        raise ValueError("SignDesk UAT create APIs are not configured")
    app_id, api_key, url = _credentials("UAT", service)
    request = Request(url, data=json.dumps(payload).encode(), method="POST",
                      headers={"Content-Type": "application/json", "x-parse-application-id": app_id,
                               "x-parse-rest-api-key": api_key})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=30) as response:
            body = response.read(40 * 1024 * 1024 + 1)
        if len(body) > 40 * 1024 * 1024:
            raise ValueError("Oversize provider response")
        result = json.loads(body)
        if not isinstance(result, dict):
            raise ValueError("Invalid provider response")
        return result
    except HTTPError as exc:
        raise RuntimeError(f"SignDesk {service} HTTP {exc.code}; reconcile before retry") from None
    except Exception:
        raise RuntimeError(f"SignDesk {service} response unavailable; reconcile before retry") from None


def _pdf(content):
    # The creation API rejects corrupt, encrypted and fillable PDFs.
    try:
        if not content.startswith(b"%PDF-"):
            raise ValueError("Not a PDF")
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted or not reader.pages or any(
                not (field.get("/FT") == "/Sig" and field.get("/V")) and not (int(field.get("/Ff") or 0) & 1)
                for field in (reader.get_fields() or {}).values()):
            raise ValueError("Encrypted, empty or fillable PDF")
    except Exception:
        raise ValueError("PDF must be readable, unencrypted and without form fields") from None
    return base64.b64encode(content).decode("ascii")


def stamp_payload(reference, content, customer, state_code, amount, category, sanction_amount, company):
    amount = Decimal(str(amount))
    if state_code not in STAMP_STATES or not amount.is_finite() or amount <= 0 or type(category) is not int or category <= 0:
        raise ValueError("Approved stamp state, amount and vendor document category are required")
    # Vendor validates a positive integer (max ten digits) and rounds fractions up.
    amount = int(amount.to_integral_value(rounding=ROUND_CEILING))
    if amount > 9_999_999_999:
        raise ValueError("Approved stamp state, amount and vendor document category are required")
    if not customer.get("full_name") or not _valid_company(company):
        raise ValueError("Borrower name and configured first party address are required")
    return {"reference_id": reference, "first_party_name": company["name"],
            "second_party_name": customer["full_name"], "stamp_state": state_code,
            "stamp_amount": amount, "document_category": category,
            "stamp_duty_paid_by": "First Party", "first_party_address": company["address"],
            "consideration_amount": float(sanction_amount), "content": _pdf(content)}


def sign_payload(reference, sources, customer, position):
    name, email, mobile = (str(customer.get(key) or "").strip() for key in ("full_name", "email", "mobile"))
    if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or not re.fullmatch(r"[6-9]\d{9}", mobile):
        raise ValueError("Borrower name, valid email and mobile are required")
    if len(sources) != 2 or set(sources) != {"SANCTION_ORDER", "KFS"}:
        raise ValueError("Exactly Sanction Order and KFS are required")
    documents, signers = [], []
    for key, content in sources.items():
        encoded = _pdf(content)
        page = PdfReader(BytesIO(content)).pages[-1]
        coords = position.get(key, {})
        if not _valid_rectangle(coords) or not (
            0 <= coords["x1"] < coords["x2"] <= float(page.mediabox.width)
            and 0 <= coords["y1"] < coords["y2"] <= float(page.mediabox.height)):
            raise ValueError(f"Configure valid last-page signature coordinates for {key}")
        documents.append({"reference_doc_id": key, "content_type": "pdf", "content": encoded,
                          "signature_sequence": "parallel", "document_name": key})
        signers.append({"signer_name": name, "signer_email": email, "signer_mobile": mobile,
                        "signer_ref_id": f"{key}-BORROWER", "document_to_be_signed": key,
                        "signature_type": "electronic", "page_number": "last",
                        "signer_position": {"appearance": [coords]}, "trigger_esign_request": True})
    return {"reference_id": reference, "documents": documents, "signers_info": signers,
            "callback_file_content": True}


def mapped_sign_payload(reference, sources, manifest, people, positions):
    """One vendor document per approved source; each configured signer has distinct placement."""
    documents, signers = [], []
    people_by_role = {person["role"]: person for person in people}
    for doc in manifest:
        key = f"DOC-{doc['id']}"
        content = sources[key]
        page = PdfReader(BytesIO(content)).pages[-1]
        roles = doc.get("signer_roles") or ["borrower"]
        configured = positions.get(doc["doc_code"], positions.get(doc["category"], {}))
        documents.append({"reference_doc_id": key, "content_type": "pdf", "content": _pdf(content),
                          "signature_sequence": "parallel", "document_name": key})
        prior = []
        for role in roles:
            person = people_by_role.get(role, {})
            name, email, mobile = (str(person.get(field) or "").strip() for field in ("name", "email", "mobile"))
            coords = configured if role == "borrower" and _valid_rectangle(configured) else configured.get(role, {})
            if (not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                    or not re.fullmatch(r"[6-9]\d{9}", mobile) or not _valid_rectangle(coords)
                    or coords["x2"] > float(page.mediabox.width) or coords["y2"] > float(page.mediabox.height)
                    or any(coords["x1"] < old["x2"] and coords["x2"] > old["x1"]
                           and coords["y1"] < old["y2"] and coords["y2"] > old["y1"] for old in prior)):
                raise ValueError(f"Missing signer details or valid distinct coordinates for {doc['doc_code']} / {role}")
            prior.append(coords)
            signers.append({"signer_name": name, "signer_email": email, "signer_mobile": mobile,
                            "signer_ref_id": f"{key}-{role.upper()}", "document_to_be_signed": key,
                            "signature_type": "electronic", "page_number": "last",
                            "signer_position": {"appearance": [coords]}, "trigger_esign_request": True})
    if not documents or not signers:
        raise ValueError("No approved signing documents")
    return {"reference_id": reference, "documents": documents, "signers_info": signers,
            "callback_file_content": True}


def signdesk_stamp(payload):
    response = _post("ESTAMP", payload)
    if response.get("reference_id") != payload["reference_id"]:
        raise RuntimeError("Stamp reference mismatch; reconcile in vendor dashboard")
    code = response.get("error_code")
    if response.get("status") != "success":
        raise RuntimeError("Stamp request rejected; reconcile in vendor dashboard")
    if code in {"ds-144", "ds-427"}:
        return {"status": "STAMP_PENDING", "reference": payload["reference_id"], "code": code}
    if code not in (None, "NA") or not response.get("transaction_id") or not response.get("stamp_paper_number"):
        raise RuntimeError("Stamp issuance evidence missing; reconcile in vendor dashboard")
    try:
        content = base64.b64decode(response["content"], validate=True)
        _pdf(content)
    except Exception:
        raise RuntimeError("Invalid stamped PDF; reconcile in vendor dashboard") from None
    return {"status": "STAMPED", "reference": payload["reference_id"],
            "transaction_id": response["transaction_id"], "stamp_paper_number": response["stamp_paper_number"],
            "pdf": content}


def signdesk_sign(payload):
    response = _post("ESIGN", payload)
    rows = response.get("signer_info", [])
    if (response.get("status") != "success" or response.get("reference_id") != payload["reference_id"]
            or not response.get("docket_id") or not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)):
        raise RuntimeError("Signing request not confirmed; reconcile in vendor dashboard")
    expected = {(s["signer_ref_id"], s["document_to_be_signed"]) for s in payload["signers_info"]}
    if len(rows) != len(expected) or {(r.get("signer_ref_id"), r.get("reference_doc_id")) for r in rows} != expected:
        raise RuntimeError("Signing response does not cover both documents; reconcile in vendor dashboard")
    if (not all(r.get("signer_id") and r.get("document_id") for r in rows)
            or len({r["signer_id"] for r in rows}) != len(expected)
            or len({(r["reference_doc_id"], r["document_id"]) for r in rows}) != len({r["reference_doc_id"] for r in rows})
            or len({r["document_id"] for r in rows}) != len({r["reference_doc_id"] for r in rows})):
        raise RuntimeError("Signing identifiers missing; reconcile in vendor dashboard")
    signers = []
    for row in rows:
        signer = {k: row[k] for k in ("signer_ref_id", "reference_doc_id", "signer_id", "document_id")}
        link = row.get("invitation_link")
        if isinstance(link, str) and len(link) <= 4096:
            try:
                parsed = urlsplit(link)
                if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
                    signer["invitation_link"] = link
            except ValueError:
                pass
        signers.append(signer)
    return {"status": "SIGNING_PENDING", "reference": payload["reference_id"], "docket_id": response["docket_id"],
            "signers": signers}
