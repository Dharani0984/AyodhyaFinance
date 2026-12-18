"""SignDesk v2 create APIs; safe environment selection and explicit pending states."""
import base64
import json
import os
import re
from decimal import Decimal, ROUND_CEILING
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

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


def signdesk_configuration():
    target = _provider_environment()
    if not target:
        return {"environment": "UNKNOWN", "mode": "DISABLED", "ready": False,
                "start_ready": False, "message": "Invalid SignDesk environment selection."}
    prefix = f"SIGNDESK_{target}_"
    mode = os.getenv(prefix + "MODE", "DISABLED").strip().upper()
    credentials = all(all(_credentials(target, service)[:2]) for service in UAT_URLS)
    endpoints = target == "UAT" and all(_credentials(target, service)[2] == url for service, url in UAT_URLS.items())
    ready = mode == "MOCK" and target != "PRODUCTION"
    start_ready = mode == "SIGNDESK" and target == "UAT" and credentials and endpoints
    if ready:
        message = "Test simulation only. No customer request or legally valid stamp/signature is created."
    elif start_ready:
        message = "UAT create APIs configured. Signed PDF retrieval is not enabled; acceptance remains pending."
    elif mode == "SIGNDESK":
        message = "Configure separate UAT eStamp/eSign credentials and documented request URLs. Production transport is disabled."
    elif mode == "MOCK":
        message = "Mock signing is prohibited in production."
    else:
        message = f"Configure {prefix}MODE in backend .env."
    return {"environment": target, "mode": mode if mode in {"MOCK", "SIGNDESK"} else "DISABLED",
            "ready": ready, "start_ready": start_ready, "credentials_configured": credentials,
            "endpoints_configured": endpoints, "message": message}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post(service, payload):
    if not signdesk_configuration()["start_ready"]:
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
    if not customer.get("full_name") or not company.get("name") or not all(company.get("address", {}).get(k) for k in ("street_address", "city", "state")):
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
        if set(coords) != {"x1", "y1", "x2", "y2"} or not all(type(v) in (int, float) for v in coords.values()) or not (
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
            or len({r["document_id"] for r in rows}) != len(expected)):
        raise RuntimeError("Signing identifiers missing; reconcile in vendor dashboard")
    return {"status": "SIGNING_PENDING", "reference": payload["reference_id"], "docket_id": response["docket_id"],
            "signers": [{k: r[k] for k in ("signer_ref_id", "reference_doc_id", "signer_id", "document_id")} for r in rows]}
