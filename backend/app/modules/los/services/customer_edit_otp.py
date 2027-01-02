"""Explicitly opted-in synthetic OTP gate for local correction testing.

This is not a customer authentication provider. The configured test code is
never returned in API responses, stored in case data, or accepted in production.
"""
import hmac
import os
import re

from fastapi import HTTPException

from app.modules.los.services.case_data_rework import DATA_SECTIONS, changed_fields

EDIT_STAGES = {"Application", "Pre-Ops", "Post-Ops"}
TEST_ENVIRONMENTS = {"local", "dev", "development", "test", "testing"}


def mode():
    code = os.getenv("CUSTOMER_EDIT_TEST_OTP", "")
    if not code:
        return "OFF"
    environment = os.getenv("ENVIRONMENT", "production").strip().lower()
    if environment not in TEST_ENVIRONMENTS or not re.fullmatch(r"[0-9]{6}", code):
        return "UNAVAILABLE"
    return "TEST"


def require_correction_otp(stage, section_code, previous, payload, otp, *, required=False):
    """Must run after the existing role/assignment check, before mutation."""
    if required:
        if section_code not in DATA_SECTIONS and section_code != "customer_documents":
            return
    elif stage not in EDIT_STAGES or section_code not in DATA_SECTIONS or not previous:
        return
    if not changed_fields(previous, payload) and not (set(previous) - set(payload)):
        return
    current_mode = mode()
    if required and current_mode != "TEST":
        raise HTTPException(503, "Customer OTP verification is not configured. Correction cannot be saved.")
    if current_mode == "OFF":
        if otp is not None:
            raise HTTPException(422, "Customer edit test OTP is disabled.")
        return
    if current_mode != "TEST":
        raise HTTPException(503, "Customer OTP verification is not configured for this environment.")
    if not isinstance(otp, str) or not re.fullmatch(r"[0-9]{6}", otp) or not hmac.compare_digest(otp, os.environ["CUSTOMER_EDIT_TEST_OTP"]):
        raise HTTPException(422, "Enter the valid customer edit test OTP to save the correction.")
