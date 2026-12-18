"""Stable integration adapter interface for bureau and bank analysis.

The development/UAT implementation is deterministic MOCK mode. Provider calls
can replace these functions without LOS importing integration internals.
"""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from functools import wraps
from hashlib import sha256
import json
import os
import time
import re
from threading import Lock
from .services.signdesk import signdesk_configuration, signdesk_uat_inputs, stamp_payload, sign_payload, mapped_sign_payload, signdesk_stamp, signdesk_sign


_payout_lock = Lock()
_payout_results = {}
_mock_outcomes = {}
_memory_call_log = []
_call_log_lock = Lock()
_circuit_lock = Lock()
_circuit_state = {}


def set_mock_outcome(provider, outcome):
    """Set a selectable provider outcome for local MOCK/UAT simulations."""
    _mock_outcomes[str(provider).lower()] = str(outcome).lower()
    return get_mock_outcomes()


def get_mock_outcomes():
    return dict(_mock_outcomes)


def reset_circuit_breakers():
    with _circuit_lock:
        _circuit_state.clear()


def selected_mock_outcome(provider, default):
    key = str(provider).lower()
    if key in _mock_outcomes:
        return _mock_outcomes[key]
    if os.getenv("INTEGRATION_ADAPTER_DATABASE_URL"):
        from sqlalchemy import select
        from app.shared.db import database, table
        controls = table("integration_adapter", "mock_controls")
        with database("integration_adapter").connect() as connection:
            value = connection.execute(select(controls.c.outcome).where(controls.c.provider == key)).scalar_one_or_none()
        if value:
            return value
    return default


def provider_configuration(provider):
    """Return safe connection settings; credential values are never returned."""
    key = str(provider).upper().replace("-", "_")
    return {"provider": provider, "mode": os.getenv(f"INTEGRATION_{key}_MODE", "MOCK").upper(),
            "base_url": os.getenv(f"INTEGRATION_{key}_BASE_URL", ""),
            "credentials_configured": bool(os.getenv(f"INTEGRATION_{key}_API_KEY")),
            "timeout_seconds": max(1, int(os.getenv(f"INTEGRATION_{key}_TIMEOUT_SECONDS", "10"))),
            "max_retries": max(0, min(5, int(os.getenv(f"INTEGRATION_{key}_MAX_RETRIES", "2")))),
            "idempotency_required": True}


def _mask(value, key=""):
    key_text = str(key).lower().replace("-", "_")
    if isinstance(value, dict):
        return {name: _mask(item, name) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mask(item, key) for item in value]
    if value is None:
        return None
    if isinstance(value, bytes):
        return "[binary omitted]"
    text = str(value)
    if "aadhaar" in key_text or "aadhar" in key_text:
        return "XXXX-XXXX-" + text[-4:] if len(text) >= 4 else "[masked]"
    if "pan" in key_text:
        return text[:1] + "XXXXXX" + text[-3:] if len(text) >= 4 else "[masked]"
    if any(token in key_text for token in ("dob", "date_of_birth", "birth_date")):
        return "[DOB-MASKED]"
    if any(token in key_text for token in ("mobile", "phone", "account", "email")):
        return "***" + text[-4:] if len(text) >= 4 else "[masked]"
    if any(token in key_text for token in ("name", "address", "narration")):
        return text[:1] + "***" if text else text
    return value


def _record_call(provider, operation, mode, request_payload, response_payload, error, elapsed_ms):
    row = {"provider": provider, "operation": operation, "mode": mode,
           "request_masked": json.loads(json.dumps(_mask(request_payload), default=str)),
           "response_masked": json.loads(json.dumps(_mask(response_payload), default=str)),
           "error": (re.sub(r"\b\d{12}\b", "[AADHAAR-MASKED]", re.sub(r"\b[A-Z]{5}\d{4}[A-Z]\b", "[PAN-MASKED]", str(error)))[:500] if error else None), "elapsed_ms": int(elapsed_ms),
           "occurred_at": datetime.now(timezone.utc).replace(tzinfo=None)}
    with _call_log_lock:
        _memory_call_log.append(row)
        if len(_memory_call_log) > 1000:
            del _memory_call_log[:-1000]
    # Persist when the adapter database is configured. Unit-only installations
    # retain a masked in-memory log; configured application deployments persist
    # every call in the adapter-owned database.
    if os.getenv("INTEGRATION_ADAPTER_DATABASE_URL"):
        try:
            from app.shared.db import database, table
            calls = table("integration_adapter", "api_call_log")
            with database("integration_adapter").begin() as connection:
                connection.execute(calls.insert().values(**row))
        except Exception as exc:
            raise RuntimeError("Integration adapter database call log could not be persisted") from exc


def _logged(provider, operation):
    def decorate(function):
        @wraps(function)
        def wrapped(payload=None, *args, **kwargs):
            started = datetime.now(timezone.utc)
            mode = provider_configuration(provider)["mode"]
            error = None
            response = None
            try:
                if mode != "MOCK":
                    raise RuntimeError(f"{provider} {mode} provider transport is not enabled; configure MOCK until provider documentation is approved")
                with _circuit_lock:
                    circuit = _circuit_state.get(provider, {"failures": 0, "open_until": 0.0})
                    if circuit["open_until"] > time.monotonic():
                        raise RuntimeError(f"{provider} provider circuit is open")
                response = function(payload, *args, **kwargs)
                status = str((response or {}).get("status", "")).upper()
                with _circuit_lock:
                    circuit = _circuit_state.setdefault(provider, {"failures": 0, "open_until": 0.0})
                    if status in {"FAILED", "FAIL", "TIMEOUT", "ERROR"}:
                        circuit["failures"] += 1
                        threshold = max(1, int(os.getenv(f"INTEGRATION_{provider.upper()}_CIRCUIT_THRESHOLD", "5")))
                        if circuit["failures"] >= threshold:
                            cooldown = max(1, int(os.getenv(f"INTEGRATION_{provider.upper()}_CIRCUIT_COOLDOWN_SECONDS", "30")))
                            circuit["open_until"] = time.monotonic() + cooldown
                    elif status not in {"RETRY"}:
                        circuit.update(failures=0, open_until=0.0)
                return response
            except Exception as exc:
                error = exc
                raise
            finally:
                elapsed = (datetime.now(timezone.utc) - started).total_seconds() * 1000
                _record_call(provider, operation, mode, payload, response, error, elapsed)
        return wrapped
    return decorate


def analyze_bank_statement(statement, mode="MOCK"):
    if mode != "MOCK":
        raise ValueError("Only MOCK bank-statement analysis is configured")
    transactions = (statement or {}).get("transactions") or []
    monthly = defaultdict(lambda: {"credits": Decimal("0"), "debits": Decimal("0"),
                                   "salary_credits": Decimal("0"), "bounces": 0,
                                   "emi_ecs_debits": Decimal("0")})
    flags = []
    for row in transactions:
        try:
            amount = Decimal(str(row.get("amount", 0)))
        except Exception as exc:
            raise ValueError("Transaction amount must be numeric") from exc
        month = str(row.get("date", ""))[:7]
        if len(month) != 7:
            raise ValueError("Every transaction needs an ISO date")
        bucket = monthly[month]
        kind = str(row.get("type", "")).upper()
        narration = str(row.get("narration", "")).upper()
        if kind == "CREDIT":
            bucket["credits"] += amount
            if row.get("salary") or "SALARY" in narration:
                bucket["salary_credits"] += amount
        elif kind == "DEBIT":
            bucket["debits"] += amount
            if row.get("bounce"):
                bucket["bounces"] += 1
                flags.append({"code": "BOUNCE", "date": row.get("date"), "narration": row.get("narration")})
            if row.get("emi_ecs") or any(term in narration for term in ("EMI", "ECS", "NACH")):
                bucket["emi_ecs_debits"] += amount
    months = []
    for month, values in sorted(monthly.items()):
        months.append({key: (str(value) if isinstance(value, Decimal) else value)
                       for key, value in {"month": month, **values}.items()})
    balances = [Decimal(str(item.get("closing_balance", 0))) for item in (statement or {}).get("monthly_balances", [])]
    average_balance = sum(balances) / len(balances) if balances else None
    return {"mode": "MOCK", "monthly": months,
            "average_balance": str(average_balance) if average_balance is not None else None,
            "salary_credit_months": sum(1 for item in months if Decimal(item["salary_credits"]) > 0),
            "bounce_count": sum(item["bounces"] for item in months),
            "emi_ecs_total": str(sum((Decimal(item["emi_ecs_debits"]) for item in months), Decimal("0"))),
            "red_flags": flags, "manual_upload_required": not bool(transactions)}


def analyze_bureau(summary, mode="MOCK"):
    if mode != "MOCK":
        raise ValueError("Only MOCK bureau analysis is configured")
    value = dict(summary or {})
    return {"mode": "MOCK", "score": value.get("score"),
            "active_loans": value.get("active_loans", []), "dpd": value.get("dpd", []),
            "enquiries": value.get("enquiries", []),
            "written_off": value.get("written_off", False),
            "settled": value.get("settled", False),
            "source": "Pre-Ops bureau summary" if value else "No bureau summary available"}


def verify_pan(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK PAN verification is configured")
    result = str(outcome).lower()
    if result not in {"success", "mismatch", "failure", "timeout"}:
        raise ValueError("Unsupported PAN MOCK outcome")
    match_score = {"success": 100, "mismatch": 62, "failure": 0, "timeout": None}[result]
    return {"mode": mode, "status": {"success": "VERIFIED", "mismatch": "MISMATCH",
            "failure": "FAILED", "timeout": "TIMEOUT"}[result], "name_match_score": match_score,
            "dob_match": result == "success", "reference": "PAN-" + sha256(
                str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()}


def verify_aadhaar(payload, mode="MOCK", outcome="success", method="OTP"):
    if mode != "MOCK":
        raise ValueError("Only MOCK Aadhaar verification is configured")
    result = str(outcome).lower()
    if result not in {"success", "mismatch", "failure", "timeout"}:
        raise ValueError("Unsupported Aadhaar MOCK outcome")
    last_four = str(payload.get("aadhaar_last_four", ""))
    if len(last_four) != 4 or not last_four.isdigit():
        raise ValueError("Only Aadhaar last four digits may be submitted")
    return {"mode": mode, "status": {"success": "VERIFIED", "mismatch": "MISMATCH",
            "failure": "FAILED", "timeout": "TIMEOUT"}[result], "method": method,
            "aadhaar_last_four": last_four, "reference": "AAD-" + sha256(
                str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()}


def pull_credit_bureau(payload, mode="MOCK", outcome="pass"):
    if mode != "MOCK":
        raise ValueError("Only MOCK credit-bureau pull is configured")
    result = str(outcome).lower()
    if result not in {"pass", "refer", "fail", "mismatch", "failure", "timeout", "retry"}:
        raise ValueError("Unsupported bureau MOCK outcome")
    score = {"pass": 742, "refer": 668, "fail": 542, "mismatch": 600,
             "failure": None, "timeout": None, "retry": None}[result]
    return {"mode": mode, "status": {"pass": "PASS", "refer": "REFER", "fail": "FAIL",
            "mismatch": "MISMATCH", "failure": "FAILED", "timeout": "TIMEOUT", "retry": "RETRY"}[result],
            "score": score, "active_loans": [{"emi": 4200, "dpd": 0}] if score else [],
            "dpd": [0], "enquiries": [{"months": 3, "count": 2}], "written_off": False,
            "settled": False, "raw_response": {"mock_outcome": result, "score": score},
            "reference": "CB-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()}


def check_cersai(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK CERSAI is configured")
    result = str(outcome).lower()
    if result not in {"success", "match", "failure", "timeout", "disabled"}:
        raise ValueError("Unsupported CERSAI MOCK outcome")
    return {"mode": mode, "status": {"success": "CLEAR", "match": "MATCH_FOUND",
            "failure": "FAILED", "timeout": "TIMEOUT", "disabled": "DISABLED"}[result],
            "reference": "CERSAI-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()}


def check_negative_list(payload, mode="MOCK"):
    """Lookup hashed PAN/mobile entries; plaintext values are never stored."""
    if mode != "MOCK":
        raise ValueError("Only MOCK negative-list lookup is configured")
    matches = []
    if os.getenv("INTEGRATION_ADAPTER_DATABASE_URL"):
        try:
            from app.shared.db import database, table
            entries = table("integration_adapter", "negative_list")
            with database("integration_adapter").connect() as connection:
                for match_type, raw in (("PAN", payload.get("pan")), ("MOBILE", payload.get("mobile"))):
                    if raw:
                        digest = sha256(str(raw).strip().upper().encode()).hexdigest()
                        rows = connection.execute(entries.select().where(
                            entries.c.match_type == match_type, entries.c.value_hash == digest,
                            entries.c.status == "ACTIVE")).mappings().all()
                        matches.extend({"id": row["id"], "match_type": match_type,
                                        "value_masked": row["value_masked"], "reason": row["reason"]} for row in rows)
        except Exception:
            raise RuntimeError("Integration adapter negative-list database is unavailable")
    return {"mode": mode, "matched": bool(matches), "matches": matches}


def create_esign_request(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK eSign is configured")
    result = str(outcome).lower()
    if result not in {"success", "declined", "expired", "retry"}:
        raise ValueError("Unsupported eSign MOCK outcome")
    reference = "ESIGN-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()
    return {"mode": mode, "status": result.upper(), "reference": reference,
            "signed_document": (b"MOCK-SIGNED:" + str(payload.get("document_sha256", "")).encode()) if result == "success" else None}


def request_estamp(payload, mode="MOCK", outcome="success"):
    """Provider-agnostic e-stamp operation; external gateways are intentionally disabled."""
    if mode != "MOCK":
        raise ValueError("Only MOCK e-stamp is configured")
    result = str(outcome).lower()
    if result not in {"success", "deficient", "failure", "retry"}:
        raise ValueError("Unsupported e-stamp MOCK outcome")
    reference = "STAMP-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()
    certificate = None
    if result == "success":
        certificate = {"certificate_number": "MOCK-" + reference, "amount": str(payload.get("amount", "")),
            "issued_at": payload.get("issued_at"), "purchaser": payload.get("purchaser"),
            "state_code": payload.get("state_code"), "document_type": payload.get("document_type")}
    status = {"success": "SUCCESS", "deficient": "DEFICIENT", "failure": "FAILED", "retry": "RETRY"}[result]
    return {"mode": mode, "status": status, "reference": reference, "certificate": certificate}


def create_pack_signing_session(payload, mode="MOCK", outcome="pending"):
    """Create a sequential, provider-agnostic pack session in MOCK mode."""
    if mode != "MOCK":
        raise ValueError("Only MOCK eSign is configured")
    result = str(outcome).lower()
    if result not in {"pending", "success", "declined", "expired", "retry"}:
        raise ValueError("Unsupported eSign MOCK outcome")
    reference = "PACK-ESIGN-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()
    status = {"pending": "SENT", "success": "SUCCESS", "declined": "DECLINED", "expired": "EXPIRED", "retry": "RETRY"}[result]
    return {"mode": mode, "status": status, "reference": reference,
        "signers": [{"provider_signer_id": f"{reference}-{index+1}",
            "status": ("Sent" if index == 0 else "Locked") if result in {"pending", "retry"}
            else ("Signed" if result == "success" else status.title())}
                    for index, _ in enumerate(payload.get("signers", []))],
        "document_sha256": payload.get("document_sha256"), "expires_at": payload.get("expires_at"),
        "signed_document": (b"MOCK-PACK-SIGNED:" + str(payload.get("document_sha256", "")).encode()) if result == "success" else None,
        "audit_certificate": {"provider_reference": reference, "mock": True, "outcome": result} if result == "success" else None}


def send_sign_link(payload, mode="MOCK"):
    if mode != "MOCK":
        raise ValueError("Only MOCK sign-link delivery is configured")
    channel = str(payload.get("channel", "")).upper()
    if channel not in {"SMS", "WHATSAPP", "EMAIL"}:
        raise ValueError("Unsupported sign-link delivery channel")
    delivery_id = "MOCK-DELIVERY-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:12].upper()
    return {"mode": mode, "status": "QUEUED", "channel": channel, "delivery_id": delivery_id}


def submit_credit_life(payload, mode="MOCK", outcome="submitted"):
    if mode != "MOCK":
        raise ValueError("Only MOCK insurer submission is configured")
    result = str(outcome).lower()
    if result not in {"submitted", "accepted", "rejected", "certificate_issued", "retry"}:
        raise ValueError("Unsupported insurer submission MOCK outcome")
    reference = "INS-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()
    certificate = {"certificate_number": "MOCK-CERT-" + reference, "issued_at": payload.get("issued_at")} if result == "certificate_issued" else None
    return {"mode": mode, "status": result.upper(), "reference": reference, "certificate": certificate,
        "remittance": payload.get("premium_total") if result in {"accepted", "certificate_issued"} else None}


def register_enach_mandate(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK eNACH is configured")
    result = str(outcome).lower()
    if result not in {"success", "failed", "pending"}:
        raise ValueError("Unsupported eNACH MOCK outcome")
    reference = "NACH-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()
    return {"mode": mode, "status": result.upper(), "mandate_reference": reference}


def verify_bank_account(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK penny-drop is configured")
    result = str(outcome).lower()
    if result not in {"success", "mismatch", "failure", "timeout"}:
        raise ValueError("Unsupported penny-drop MOCK outcome")
    expected = str(payload.get("beneficiary_name", "")).strip().lower()
    returned = str(payload.get("mock_account_name") or payload.get("beneficiary_name", "")).strip()
    score = Decimal("100.00") if result == "success" and expected == returned.lower() else Decimal("70.00") if result in {"success", "mismatch"} else Decimal("0.00")
    return {"mode": mode, "status": "SUCCESS" if result == "success" else result.upper(),
            "account_name": returned, "name_match_score": str(score),
            "reference": "PD-" + sha256(str(payload.get("account_reference", "")).encode()).hexdigest()[:16].upper()}


def submit_payout(payload, idempotency_key, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK payout is configured")
    if not idempotency_key:
        raise ValueError("Payout idempotency key is required")
    with _payout_lock:
        if idempotency_key in _payout_results:
            return dict(_payout_results[idempotency_key], replayed=True)
        result = str(outcome).lower()
        if result not in {"success", "failure", "pending", "timeout"}:
            raise ValueError("Unsupported payout MOCK outcome")
        digest = sha256(idempotency_key.encode()).hexdigest()[:20].upper()
        response = {"mode": mode, "status": result.upper(),
            "utr": "MOCK" + digest if result == "success" else None,
            "idempotency_key": idempotency_key, "replayed": False}
        _payout_results[idempotency_key] = response
        return dict(response)


__all__ = ["analyze_bank_statement", "analyze_bureau", "check_cersai", "create_esign_request",
           "create_pack_signing_session", "register_enach_mandate", "request_estamp", "send_sign_link",
           "submit_credit_life", "submit_payout", "verify_aadhaar", "verify_bank_account", "verify_pan",
           "pull_credit_bureau", "check_negative_list", "set_mock_outcome", "get_mock_outcomes",
           "selected_mock_outcome", "provider_configuration", "reset_circuit_breakers", "signdesk_configuration", "signdesk_uat_inputs", "stamp_payload", "sign_payload", "mapped_sign_payload", "signdesk_stamp", "signdesk_sign"]


# Decorate the public provider boundary so all integrations—old and new—emit a
# masked api_call_log entry without LOS callers importing adapter internals.
for _provider, _operations in {
    "bank_statement": {"analyze_bank_statement": "analyze"},
    "credit_bureau": {"analyze_bureau": "analyze", "pull_credit_bureau": "pull"},
    "pan": {"verify_pan": "verify"}, "aadhaar": {"verify_aadhaar": "verify"},
    "bank_account": {"verify_bank_account": "verify"}, "cersai": {"check_cersai": "search"},
    "negative_list": {"check_negative_list": "check"},
    "esign": {"create_esign_request": "create", "create_pack_signing_session": "create",
              "send_sign_link": "send"},
    "estamp": {"request_estamp": "request"}, "insurer": {"submit_credit_life": "submit"},
    "enach": {"register_enach_mandate": "register"}, "payout": {"submit_payout": "submit"},
}.items():
    for _function_name, _operation in _operations.items():
        globals()[_function_name] = _logged(_provider, _operation)(globals()[_function_name])
