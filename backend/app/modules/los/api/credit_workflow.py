"""Credit and Pre-Sanction workspace endpoints for configured LOS products."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import hashlib
import textwrap
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select

from app.modules.audit.public import make_event, publish_event
from app.modules.identity_org.public import (
    branch_access, branch_employees_by_roles, credit_allocation_candidates, has_role, role_codes,
)
from app.modules.integration_adapter.public import analyze_bank_statement, analyze_bureau
from app.modules.masters.public import (
    add_working_hours, get_reason_code, list_reason_codes, list_workflow_templates,
)
from app.modules.product_policy.public import (
    calculate_fee_breakup, calculate_schedule, check_eligibility, get_application_product,
)
from app.shared.db import database, table
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    LOAN_NUMBER_GENERATED, LOAN_NUMBER_GENERATED_VERSION, LoanNumberGeneratedV1,
    NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1,
)
from app.modules.los.services.credit_rules import (
    authority_for_amount, calculate_foir, can_access_credit_queue, choose_analyst,
    credit_case_deviation_data, credit_queue_state_query,
    credit_analyst_role_codes,
    deviation_authority, elapsed_tat_hours,
    maximum_eligible_amount, resolve_pricing_band, workflow_credit_settings,
    evaluate_cam_readiness, validate_cam_tab,
)


def create_credit_workflow_router(actor_dependency):
    router = APIRouter(prefix="/api/los/credit", tags=["Credit and Pre-Sanction"])
    applications = table("los", "application_details")
    requirements = table("los", "loan_requirement")
    summary = table("los", "los_summary")
    products = table("los", "product_versions")
    sections = table("los", "application_sections")
    assignments = table("los", "credit_assignments")
    state = table("los", "credit_workflow_state")
    appraisals = table("los", "credit_appraisals")
    deviations = table("los", "credit_deviations")
    conditions = table("los", "credit_conditions")
    decisions = table("los", "credit_decisions")
    loan_numbers = table("los", "loan_numbers")
    loan_number_counters = table("los", "loan_number_counters")
    appraisal_drafts = table("l