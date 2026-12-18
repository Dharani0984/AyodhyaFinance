"""Environment-isolated SignDesk configuration. No provider calls without a verified contract."""
import os


def signdesk_configuration():
    raw = os.getenv("ENVIRONMENT", os.getenv("Environment", "production")).strip().lower()
    environment = {
        "local": "LOCAL", "development": "LOCAL", "dev": "LOCAL", "test": "LOCAL",
        "testing": "LOCAL", "uat": "UAT", "staging": "UAT", "production": "PRODUCTION",
        "prod": "PRODUCTION",
    }.get(raw)
    if not environment:
        return {"environment": "UNKNOWN", "mode": "DISABLED", "ready": False,
                "message": "Unknown ENVIRONMENT; configure local, uat or production."}
    prefix = f"SIGNDESK_{environment}_"
    mode = os.getenv(prefix + "MODE", "DISABLED").strip().upper()
    credentials = all(os.getenv(prefix + key, "").strip() for key in ("APPLICATION_ID", "REST_API_KEY"))
    endpoints = all(os.getenv(prefix + key, "").strip() for key in (
        "ESTAMP_CREATE_URL", "ESTAMP_STATUS_URL", "ESTAMP_DOWNLOAD_URL",
        "ESIGN_CREATE_URL", "ESIGN_STATUS_URL", "ESIGN_DOWNLOAD_URL"))
    ready = mode == "MOCK" and environment != "PRODUCTION"
    if ready:
        message = "Test simulation only. No customer request or legally valid stamp/signature is created."
    elif mode == "SIGNDESK":
        message = "SignDesk live transport is disabled until the vendor create/status/download contracts are verified."
    elif mode == "MOCK":
        message = "Mock signing is prohibited in production."
    else:
        message = f"Configure SIGNDESK_{environment}_MODE in backend .env; use MOCK only for non-production testing."
    return {"environment": environment, "mode": mode if mode in {"MOCK", "SIGNDESK"} else "DISABLED",
            "ready": ready, "credentials_configured": credentials, "endpoints_configured": endpoints,
            "message": message}
