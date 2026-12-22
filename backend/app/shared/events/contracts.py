"""Versioned event contracts exchanged across modules."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LmsBoardingRequestedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: int
    application_number: str
    branch_id: int
    product_code: str
    sub_product_code: str
    disbursed_amount: str
    utr: str
    occurred_at: str


class BranchChangedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: int
    branch_code: str
    name: str
    status: str


class MasterAuditRecordedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    entity: str
    entity_id: int | None = None
    action: str
    actor_id: int
    occurred_at: str | None = None
    actor_name: str | None = None
    actor_role: str = "UNKNOWN"
    branch_id: int | None = None
    old_value: dict[str, Any] | None = None
    new_value: dict[str, Any] | None = None
    ip_address: str | None = None
    request_id: str | None = None
    reason: str | None = None


class NotificationRequestedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    event_name: str
    channel: str
    language: str
    recipient: str
    variables: dict[str, str]


class AuditEventV1(BaseModel):
    """Append-only business audit event; sensitive values must be redacted by producers."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    actor_id: int | None = None
    actor_name: str = "system"
    actor_role: str = "UNKNOWN"
    branch_id: int | None = None
    occurred_at: str
    module: str
    entity: str
    entity_id: str | None = None
    action: str
    old_value: dict[str, Any] | None = None
    new_value: dict[str, Any] | None = None
    ip_address: str | None = None
    request_id: str | None = None
    reason: str | None = None


class PolicyDecisionRecordedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_id: str
    application_id: int
    decision_type: str
    policy_version: str
    result: dict[str, Any]


class ProductPolicySnapshotUpdatedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource: str
    payload: dict[str, Any]


class LoanNumberGeneratedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: int | None = None

    event_id: str
    application_id: int
    application_number: str
    loan_number: str
    branch_id: int
    product_code: str
    generated_at: str
    approved_by: int


class CreditApprovedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    application_id: int
    application_number: str
    branch_id: int
    product_code: str
    approved_amount: str
    tenure_months: int
    annual_rate_pct: str
    cam_version: int
    approved_at: str
    approved_by: int


LMS_BOARDING_REQUESTED = "lms.boarding.requested"
LMS_BOARDING_REQUESTED_VERSION = 1
BRANCH_CHANGED = "identity.branch.changed"
BRANCH_CHANGED_VERSION = 1
MASTERS_AUDIT_RECORDED = "masters.audit.recorded"
MASTERS_AUDIT_RECORDED_VERSION = 1
NOTIFICATION_AUDIT_RECORDED = "notification.audit.recorded"
NOTIFICATION_AUDIT_RECORDED_VERSION = 1
NOTIFICATION_REQUESTED = "notification.requested"
NOTIFICATION_REQUESTED_VERSION = 1
AUDIT_EVENT_RECORDED = "audit.event.recorded"
AUDIT_EVENT_RECORDED_VERSION = 1
POLICY_DECISION_RECORDED = "product_policy.decision.recorded"
POLICY_DECISION_RECORDED_VERSION = 1
PRODUCT_POLICY_SNAPSHOT_UPDATED = "product_policy.snapshot.updated"
PRODUCT_POLICY_SNAPSHOT_UPDATED_VERSION = 1


class AccountsDisbursementPostedV1(BaseModel):
    """Gross-to-net fee details sent to Accounts after payout approval."""

    model_config = ConfigDict(extra="forbid")

    event_id: str | None = None
    simulated: bool = False
    application_id: int
    application_number: str
    branch_id: int
    gross_sanctioned_amount: str
    fee_lines: list[dict[str, Any]] = Field(default_factory=list)
    total_fees: str
    total_gst: str
    net_disbursal: str
    utr: str
    occurred_at: str


ACCOUNTS_DISBURSEMENT_POSTED = "accounts.disbursement.posted"
ACCOUNTS_DISBURSEMENT_POSTED_VERSION = 1


class DisbursementCompletedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str | None = None
    simulated: bool = False
    parties: list[dict[str, Any]] = Field(default_factory=list)
    mandate: dict[str, Any] | None = None
    application_id: int
    application_number: str
    branch_id: int
    branch_name: str | None = None
    sourcing_employee_id: int | None = None
    sourcing_employee_name: str | None = None
    sourcing_employee_role: str | None = None
    product_code: str
    sub_product_code: str
    product_name: str | None = None
    tenure_months: int
    annual_interest_rate: str
    repayment_schedule: list[dict[str, Any]] = Field(default_factory=list)
    gross_sanctioned_amount: str
    fee_lines: list[dict[str, Any]] = Field(default_factory=list)
    total_gst: str
    net_disbursal: str
    utr: str
    bank_details_reference: str
    beneficiary_name: str
    disbursement_date: str
    occurred_at: str


class LoanReadyForBoardingV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    loan_number: str | None = None
    customer_id: int | None = None
    customer_number: str | None = None

    event_id: str | None = None
    simulated: bool = False
    parties: list[dict[str, Any]] = Field(default_factory=list)
    mandate: dict[str, Any] | None = None
    application_id: int
    application_number: str
    branch_id: int
    product_code: str
    sub_product_code: str
    occurred_at: str


DISBURSEMENT_COMPLETED = "disbursement_completed"
DISBURSEMENT_COMPLETED_VERSION = 1
LOAN_READY_FOR_BOARDING = "loan_ready_for_boarding"
LOAN_READY_FOR_BOARDING_VERSION = 1
LOAN_NUMBER_GENERATED = "los.loan_number_generated"
LOAN_NUMBER_GENERATED_VERSION = 1
CREDIT_APPROVED = "los.credit_approved"
CREDIT_APPROVED_VERSION = 1
