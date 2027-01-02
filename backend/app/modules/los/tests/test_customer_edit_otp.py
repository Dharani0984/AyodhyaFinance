import pytest
from fastapi import HTTPException

from app.modules.los.services.customer_edit_otp import mode, require_correction_otp


@pytest.mark.parametrize("stage", ["Application", "Pre-Ops", "Post-Ops"])
def test_mock_correction_requires_server_code(monkeypatch, stage):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("CUSTOMER_EDIT_TEST_OTP", "123456")
    assert mode() == "TEST"
    for bad in (None, "", "000000", 123456):
        with pytest.raises(HTTPException, match="422"):
            require_correction_otp(stage, "borrower", {"mobile": "old"}, {"mobile": "new"}, bad)
    require_correction_otp(stage, "borrower", {"mobile": "old"}, {"mobile": "new"}, "123456")
    with pytest.raises(HTTPException):
        require_correction_otp(stage, "borrower", {"mobile": "old"}, {}, None)
    require_correction_otp(stage, "borrower", {}, {"mobile": "new"}, None)
    require_correction_otp(stage, "borrower", {"mobile": "old"}, {"mobile": "old"}, None)


@pytest.mark.parametrize("environment", ["production", "uat", "", "unknown"])
def test_configured_test_code_fails_closed_outside_test(monkeypatch, environment):
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.setenv("CUSTOMER_EDIT_TEST_OTP", "123456")
    assert mode() == "UNAVAILABLE"
    with pytest.raises(HTTPException) as failure:
        require_correction_otp("Post-Ops", "borrower", {"name": "old"}, {"name": "new"}, "123456")
    assert failure.value.status_code == 503


def test_unconfigured_mode_preserves_existing_api(monkeypatch):
    monkeypatch.delenv("CUSTOMER_EDIT_TEST_OTP", raising=False)
    assert mode() == "OFF"
    require_correction_otp("Pre-Ops", "borrower", {"name": "old"}, {"name": "new"}, None)
    with pytest.raises(HTTPException):
        require_correction_otp("Pre-Ops", "borrower", {"name": "old"}, {"name": "new"}, "123456")


@pytest.mark.parametrize("stage", ["Pre-Ops", "Credit", "Post-Ops"])
@pytest.mark.parametrize("section", ["employment_income", "customer_documents", "psr_residence"])
def test_requested_correction_requires_otp_even_when_section_was_empty(monkeypatch, stage, section):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("CUSTOMER_EDIT_TEST_OTP", "123456")
    with pytest.raises(HTTPException, match="422"):
        require_correction_otp(stage, section, {}, {"new": "data"}, None, required=True)
    require_correction_otp(stage, section, {}, {"new": "data"}, "123456", required=True)
    monkeypatch.delenv("CUSTOMER_EDIT_TEST_OTP")
    with pytest.raises(HTTPException, match="503"):
        require_correction_otp(stage, section, {}, {"new": "data"}, None, required=True)
    require_correction_otp(stage, section, {"existing": "data"}, {"existing": "data"}, None, required=True)
