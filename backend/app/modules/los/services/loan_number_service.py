"""Immutable, event-triggered loan number allocation for LOS."""
from __future__ import annotations

import logging
import re
import time
import uuid
from contextlib import nullcontext
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.modules.audit.public import make_event, publish_event
from app.shared.db import database, table
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    LOAN_NUMBER_GENERATED,
    LOAN_NUMBER_GENERATED_VERSION,
    CreditApprovedV1,
    LoanNumberGeneratedV1,
)

logger = logging.getLogger("ayodhya.loan_numbers")
_FORMAT_TOKEN = re.compile(r"\{(YY|BRANCH|PRODUCT|SEQ(?::0[1-9][0-9]?d)?)\}")


def format_loan_number(number_format: str, sequence: int, generated_at: datetime,
                       branch_id: int, product_code: str) -> str:
    """Render only the documented safe tokens in the configured product format."""
    if not re.search(r"\{SEQ(?::0[1-9][0-9]?d)?\}", number_format):
        raise ValueError("Loan number format must contain a running sequence field")
    year = generated_at.strftime("%y")

    def replace(match):
        token = match.group(1)
        if token == "YY":
            return year
        if token == "BRANCH":
            return str(branch_id)
        if token == "PRODUCT":
            return re.sub(r"[^A-Za-z0-9]", "", product_code).upper()
        width = int(token.split(":0", 1)[1][:-1]) if ":0" in token else 1
        return str(sequence).zfill(width)

    rendered = _FORMAT_TOKEN.sub(replace, number_format)
    if "{" in rendered or "}" in rendered or len(rendered) > 32:
        raise ValueError("Loan number format contains an unsupported token or is too long")
    return rendered


def _workflow_numbering(connection, product_code: str, branch_id: int, effective_on: date):
    master = table("los", "workflow_master")
    current = connection.execute(select(master).where(master.c.id == 1)).mappings().one_or_none() or {}
    candidates = []
    if current.get("configuration"):
        candidates.append((current.get("updated_at") or datetime.min, current["configuration"]))
    versions = table("los", "workflow_master_versions")
    approved = connection.execute(select(versions.c.configuration, versions.c.approved_at).where(
        versions.c.status == "APPROVED", versions.c.approved_at.is_not(None)
    )).mappings().all()
    candidates.extend((row["approved_at"], row["configuration"]) for row in approved)
    # Choose the latest approved configuration whose effective date has started.
    # Old approved versions remain available, so a future-dated format does not
    # replace the currently active series early.
    eligible = []
    for approved_at, candidate in candidates:
        product = (candidate.get("products") or {}).get(product_code) or {}
        credit = product.get("credit_workspace") or {}
        effective = credit.get("loan_number_effective_from")
        if effective:
            effective_date = date.fromisoformat(str(effective)[:10])
        else:
            effective_date = approved_at.date() if isinstance(approved_at, datetime) else date.min
        if effective_date <= effective_on:
            eligible.append((effective_date, approved_at, candidate))
    if eligible:
        config = max(eligible, key=lambda item: (item[0], item[1]))[2]
    else:
        config = {"products": {product_code: {"credit_workspace": {
            "loan_number_format": "AF{YY}{SEQ:05d}"}}}}
    product = (config.get("products") or {}).get(product_code) or {}
    credit = product.get("credit_workspace") or {}
    branch_series = credit.get("loan_number_branch_series") or {}
    selected = branch_series.get(str(branch_id)) or {}
    if isinstance(selected, str):
        selected = {"format": selected}
    if not isinstance(selected, dict):
        raise ValueError("Branch loan number series configuration must be an object")
    return selected.get("format") or credit.get("loan_number_format") or "AF{YY}{SEQ:05d}"


def _ensure_counter(connection, counters, series_key: str, year_2: str):
    if connection.dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert as dialect_insert
        statement = dialect_insert(counters).values(
            series_key=series_key, year_2=year_2, next_sequence=1
        ).prefix_with("IGNORE")
        connection.execute(statement)
    elif connection.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
        statement = dialect_insert(counters).values(
            series_key=series_key, year_2=year_2, next_sequence=1
        ).prefix_with("OR IGNORE")
        connection.execute(statement)
    else:
        try:
            with connection.begin_nested():
                connection.execute(counters.insert().values(
                    series_key=series_key, year_2=year_2, next_sequence=1
                ))
        except IntegrityError:
            pass


def _credit_approved(event: CreditApprovedV1) -> dict:
    """Allocate at most one number for a committed final Credit approval event."""
    for attempt in range(8):
        try:
            return _allocate_credit_approved(event)
        except IntegrityError:
            numbers = table("los", "loan_numbers")
            with database("los").connect() as connection:
                existing = connection.execute(select(numbers).where(
                    numbers.c.application_id == event.application_id)).mappings().one_or_none()
            if existing:
                return dict(existing)
            raise
        except OperationalError as exc:
            # SQLite is used by isolated tests and serializes writers at database
            # level; retry its transient lock just as MySQL serializes the counter
            # row with SELECT ... FOR UPDATE.
            if "locked" not in str(exc).lower() or attempt == 7:
                raise
            time.sleep(0.01 * (attempt + 1))


def _allocate_credit_approved(event: CreditApprovedV1) -> dict:
    with database("los").begin() as connection:
        saved, created = allocate_for_final_approval(connection, event)
    if created:
        publish_generated_number(event, saved)
    return saved


def allocate_for_final_approval(connection, event: CreditApprovedV1):
    """Issue within the same transaction as the final approval and stage history."""
    generated_at = datetime.fromisoformat(event.approved_at.replace("Z", "+00:00"))
    if generated_at.tzinfo is not None:
        generated_at = generated_at.astimezone(UTC).replace(tzinfo=None)
    year_2 = generated_at.strftime("%y")
    numbers = table("los", "loan_numbers")
    counters = table("los", "loan_number_counters")
    existing = connection.execute(select(numbers).where(
        numbers.c.application_id == event.application_id
    )).mappings().one_or_none()
    applications = table("los", "application_details")
    decisions = table("los", "credit_decisions")
    states = table("los", "credit_workflow_state")
    summaries = table("los", "los_summary")
    app = connection.execute(select(applications).where(
        applications.c.id == event.application_id).with_for_update()).mappings().one_or_none()
    approved = connection.execute(select(decisions).where(
        decisions.c.application_id == event.application_id,
        decisions.c.decision_type == "FINAL_CREDIT_APPROVAL",
        decisions.c.decision == "APPROVE", decisions.c.status == "APPROVED",
        decisions.c.checker_id == event.approved_by)).first()
    locked = connection.scalar(select(states.c.decision_locked_at).where(
        states.c.application_id == event.application_id))
    current = connection.execute(select(summaries).where(
        summaries.c.application_id == event.application_id).with_for_update()).mappings().one_or_none()
    if existing and (not current or current["stage"] != "Pre-Sanction" or current["status"] != "Credit approved"):
        return dict(existing), False
    if (not app or not app["customer_id"] or app["application_number"] != event.application_number
            or not approved or not locked or not current or current["stage"] != "Pre-Sanction"
            or current["status"] != "Credit approved"):
        raise ValueError("Loan number requires a locked final Credit approval on an active case.")
    if existing:
        if existing["status"] != "ACTIVE":
            raise ValueError("A void loan number cannot be reused.")
        _write_number_history(connection, event, existing, generated_at)
        return dict(existing), False
    number_format = _workflow_numbering(connection, event.product_code, event.branch_id, generated_at.date())
    # A year-wide counter guarantees uniqueness even when administrators
    # configure identical formats for two branches or products.
    series_key = f"GLOBAL:year:{year_2}"
    _ensure_counter(connection, counters, series_key, year_2)
    counter = connection.execute(select(counters).where(
        counters.c.series_key == series_key
    ).with_for_update()).mappings().one()
    existing = connection.execute(select(numbers).where(
        numbers.c.application_id == event.application_id).with_for_update()).mappings().one_or_none()
    if existing:
        return dict(existing), False
    sequence = int(counter["next_sequence"])
    while True:
        if number_format == "AF{YY}{SEQ:05d}" and sequence > 99999:
            raise ValueError("The annual loan number series is full. Ask the administrator to configure a new format.")
        loan_number = format_loan_number(number_format, sequence, generated_at,
            event.branch_id, event.product_code)
        if not connection.execute(select(numbers.c.id).where(
                numbers.c.loan_number == loan_number).with_for_update()).first():
            break
        sequence += 1
    connection.execute(counters.update().where(counters.c.series_key == series_key).values(
        next_sequence=sequence + 1
    ))
    event_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
        f"ayodhya:loan-number-generated:{event.application_id}:{loan_number}"))
    result = connection.execute(numbers.insert().values(
        loan_number=loan_number,
        application_id=event.application_id,
        customer_id=app["customer_id"],
        branch_id=event.branch_id,
        product_code=event.product_code,
        year_2=year_2,
        sequence_no=sequence,
        status="ACTIVE",
        generated_at=generated_at,
        approved_by=event.approved_by,
        generated_event_id=event_id,
    ))
    row_id = result.inserted_primary_key[0]
    row = connection.execute(select(numbers).where(numbers.c.id == row_id)).mappings().one()
    _write_number_history(connection, event, row, generated_at)
    return dict(row), True



def publish_generated_number(event, saved):
    generated_at = saved["generated_at"]
    generated_event = LoanNumberGeneratedV1(
        event_id=saved["generated_event_id"], application_id=event.application_id,
        application_number=event.application_number, loan_number=saved["loan_number"],
        branch_id=event.branch_id, product_code=event.product_code,
        generated_at=generated_at.isoformat(), approved_by=event.approved_by, customer_id=saved["customer_id"],
    )
    event_bus.publish(LOAN_NUMBER_GENERATED, LOAN_NUMBER_GENERATED_VERSION, generated_event)
    publish_event(make_event(
        event_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ayodhya:loan-number-audit:{event.application_id}")),
        actor_id=event.approved_by, actor_name=f"Employee {event.approved_by}",
        actor_role="CREDIT_APPROVER", branch_id=event.branch_id,
        occurred_at=generated_at.isoformat(), module="los", entity="loan_number",
        entity_id=str(event.application_id), action="LOAN_NUMBER_GENERATED",
        new_value={"loan_number": saved["loan_number"], "status": "ACTIVE",
            "product_code": event.product_code, "branch_id": event.branch_id},
        reason="Generated after final Credit approval",
    ))


def handle_credit_approved_v1(event: CreditApprovedV1):
    try:
        _credit_approved(event)
    except Exception:
        logger.exception("Loan number generation failed for application_id=%s event_id=%s",
            event.application_id, event.event_id)
        raise


def _write_number_history(connection, event, number_row, stamp):
    summary = table("los", "los_summary")
    history = table("los", "stage_history")
    current = connection.execute(select(summary).where(
        summary.c.application_id == event.application_id
    ).with_for_update()).mappings().one_or_none()
    if not current:
        return
    target_stage, target_step = _next_stage(connection, event.product_code)
    # Final approval temporarily writes Pre-Sanction before the configured
    # destination is resolved. Queue the actual stage entry from Credit,
    # along with the number/history, instead of retaining the former owner
    # until a best-effort post-commit allocation call.
    events = table("los", "allocation_stage_events")
    event_key = f"{event.application_id}:{target_stage}:{stamp.isoformat()}"
    if connection.scalar(select(events.c.id).where(events.c.event_key == event_key)) is not None:
        return
    current_step_state = table("los", "credit_workflow_state")
    state = connection.execute(select(current_step_state).where(
        current_step_state.c.application_id == event.application_id
    ).with_for_update()).mappings().one_or_none()
    if target_stage == "Sanction" and state:
        steps = dict(state["step_state"] or {})
        if "Conditions Review" in steps:
            steps["Conditions Review"] = "Skipped"
            connection.execute(current_step_state.update().where(
                current_step_state.c.application_id == event.application_id
            ).values(step_state=steps, updated_at=stamp))
    values = {"application_id": event.application_id, "actor_id": event.approved_by,
        "from_stage": current["stage"], "to_stage": target_stage,
        "remarks": f"Loan number {number_row['loan_number']} generated after final Credit approval",
        "elapsed_seconds": 0, "created_at": stamp}
    if "from_sub_stage" in history.c:
        values["from_sub_stage"] = current["sub_stage"]
    if "to_sub_stage" in history.c:
        values["to_sub_stage"] = target_step
    if "from_status" in history.c:
        values["from_status"] = current["status"]
    if "to_status" in history.c:
        values["to_status"] = "Credit approved"
    connection.execute(history.insert().values(**values))
    connection.execute(summary.update().where(summary.c.application_id == event.application_id).values(
        stage=target_stage, sub_stage=target_step, status="Credit approved", stage_entered_at=stamp,
        assignee_user_id=None
    ))
    connection.execute(events.insert().values(event_key=event_key,
        application_id=event.application_id, stage_code=target_stage, source_stage="Credit",
        created_at=stamp, result="PENDING", details={"branch_id": event.branch_id}))


def _next_stage(connection, product_code: str):
    master = table("los", "workflow_master")
    config = connection.scalar(select(master.c.configuration).where(master.c.id == 1)) or {}
    product = (config.get("products") or {}).get(product_code) or {}
    stages = product.get("stages") or config.get("stages") or []
    pre = next((stage for stage in stages if stage.get("code") == "Pre-Sanction"), {})
    labels = [step if isinstance(step, str) else step.get("label", "") for step in pre.get("steps", [])]
    labels += list(pre.get("sub_stages") or [])
    requires_pre = any("valuation" in label.lower() or "legal" in label.lower() for label in labels)
    if requires_pre:
        first = pre.get("entry_substage") or next((label for label in labels if label), "Conditions Review")
        return "Pre-Sanction", first
    sanction = next((stage for stage in stages if stage.get("code") == "Sanction"), {})
    first = sanction.get("entry_substage") or "Sanction Decision"
    return "Sanction", first


def get_loan_number(application_id: int):
    numbers = table("los", "loan_numbers")
    with database("los").connect() as connection:
        row = connection.execute(select(numbers.c.loan_number).where(
            numbers.c.application_id == application_id
        )).scalar_one_or_none()
    return row


def void_loan_number_for_application(application_id: int, reason: str, actor_id: int | None = None, *, transaction=None, lapse=False):
    """Void, but never delete or reuse, a number after a terminal pre-disbursal outcome."""
    reason = str(reason or "").strip()
    if len(reason) < 3:
        raise ValueError("A reason is required to void a loan number")
    numbers = table("los", "loan_numbers")
    stamp = datetime.now(UTC).replace(tzinfo=None)
    with (nullcontext(transaction) if transaction is not None else database("los").begin()) as connection:
        if lapse:
            workflow = table("los", "post_sanction_workflow_state")
            payout = connection.scalar(select(workflow.c.payout).where(
                workflow.c.application_id == application_id).with_for_update()) or {}
            if payout.get("status") in {"SUCCESS", "PENDING", "TIMEOUT"}:
                return None
        summary = table("los", "los_summary")
        status = connection.scalar(select(summary.c.status).where(summary.c.application_id == application_id).with_for_update())
        if status in {"Disbursed", "Paid", "Completed"}:
            if lapse:
                return None
            raise ValueError("A paid loan number cannot be voided.")
        row = connection.execute(select(numbers).where(
            numbers.c.application_id == application_id
        ).with_for_update()).mappings().one_or_none()
        if not row:
            return None
        if row["status"] == "VOID":
            return dict(row)
        connection.execute(numbers.update().where(numbers.c.id == row["id"]).values(
            status="VOID", voided_at=stamp, void_reason=reason
        ))
        out = dict(row) | {"status": "VOID", "voided_at": stamp, "void_reason": reason}
        if lapse:
            connection.execute(summary.update().where(summary.c.application_id == application_id).values(
                status="Lapsed", stage_entered_at=stamp))
    publish_event(make_event(
        event_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ayodhya:loan-number-voided:{application_id}")),
        actor_id=actor_id, actor_name=f"Employee {actor_id}" if actor_id else "System",
        actor_role="SYSTEM" if actor_id is None else "ADMIN", branch_id=row["branch_id"],
        occurred_at=stamp.isoformat(), module="los", entity="loan_number",
        entity_id=str(application_id), action="LOAN_NUMBER_VOIDED",
        old_value={"loan_number": row["loan_number"], "status": row["status"]},
        new_value={"loan_number": row["loan_number"], "status": "VOID", "void_reason": reason},
        reason=reason,
    ))
    return out


def void_expired_sanction_number(application_id: int, today: date | None = None):
    today = today or datetime.now(UTC).date()
    numbers = table("los", "loan_numbers")
    summary = table("los", "los_summary")
    state = table("los", "post_sanction_workflow_state")
    with database("los").connect() as connection:
        row = connection.execute(select(numbers.c.status, summary.c.stage, summary.c.status.label("case_status"),
            state.c.sanction, state.c.payout).select_from(numbers.join(summary, summary.c.application_id == numbers.c.application_id)
            .outerjoin(state, state.c.application_id == numbers.c.application_id)).where(
                numbers.c.application_id == application_id)).mappings().one_or_none()
    if not row or row["status"] != "ACTIVE" or row["case_status"] in {"Disbursed", "Paid", "Completed"} or (row.get("payout") or {}).get("status") in {"SUCCESS", "PENDING", "TIMEOUT"}:
        return None
    valid_until = (row.get("sanction") or {}).get("valid_until")
    if not valid_until or date.fromisoformat(str(valid_until)[:10]) >= today:
        return None
    return void_loan_number_for_application(application_id,
        f"Sanction validity expired on {valid_until} before disbursal", lapse=True)

def _ensure_application_counter(connection, counters, branch_id, product_code, year):
    values = {"branch_id": branch_id, "product_code": product_code, "year": year, "last_value": 0}
    if connection.dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert
        connection.execute(insert(counters).values(**values).prefix_with("IGNORE"))
    elif connection.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
        connection.execute(insert(counters).values(**values).prefix_with("OR IGNORE"))
    else:
        try:
            with connection.begin_nested():
                connection.execute(counters.insert().values(**values))
        except IntegrityError:
            pass
