"""Stage-entry allocation coordinator. Identity access stays behind identity_org.public."""
from datetime import datetime, timezone
import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.shared.db import database, table
from app.modules.identity_org.public import (
    allocation_stage_team, allocation_stage_weights, allocation_member_available, reserve_allocation_member,
)

logger = logging.getLogger("ayodhya.allocation")

AUTO_STAGES = {"Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "Disbursal", "QC"}
PINNED_OWNER_STAGES = {"Sanction", "Post-Ops", "Disbursal"}


def pinned_workflow_owner(connection, application_id, stage_code):
    """QC has its own owner; governed execution stages keep the recorded operator."""
    if stage_code not in PINNED_OWNER_STAGES:
        return None
    state = table("los", "post_sanction_workflow_state")
    sanction = connection.scalar(select(state.c.sanction).where(state.c.application_id == application_id)) or {}
    return sanction.get("workflow_owner_id")



def _conflicts(application_id: int, stage_code: str) -> set[int]:
    excluded: set[int] = set()
    with database("los").connect() as connection:
        if stage_code in {"Credit", "Sanction", "Post-Ops", "Disbursal", "QC"}:
            appraisals, decisions = table("los", "credit_appraisals"), table("los", "credit_decisions")
            excluded.update(connection.execute(select(appraisals.c.created_by).where(
                appraisals.c.application_id == application_id, appraisals.c.created_by.is_not(None)
            )).scalars().all())
            excluded.update(connection.execute(select(decisions.c.maker_id).where(
                decisions.c.application_id == application_id,
                decisions.c.decision_type == "RECOMMENDATION", decisions.c.maker_id.is_not(None)
            )).scalars().all())
        if stage_code in {"Sanction", "Post-Ops", "Disbursal", "QC"}:
            chain = table("los", "credit_approval_chain")
            excluded.update(connection.execute(select(chain.c.decided_by).where(
                chain.c.application_id == application_id, chain.c.status == "APPROVED",
                chain.c.decided_by.is_not(None)
            )).scalars().all())
        pinned = {}
        if stage_code in {"Post-Ops", "Disbursal", "QC"}:
            sanction = table("los", "post_sanction_workflow_state")
            pinned = connection.scalar(select(sanction.c.sanction).where(sanction.c.application_id == application_id)) or {}
        if stage_code == "QC" or (stage_code in {"Post-Ops", "Disbursal"} and not pinned.get("workflow_owner_id")):
            assignments = table("los", "allocation_assignments")
            postops_owner = connection.scalar(select(assignments.c.assigned_user_id).where(
                assignments.c.application_id == application_id,
                assignments.c.stage_code == "Post-Ops", assignments.c.status == "OPEN",
                assignments.c.assigned_user_id.is_not(None)
            ).order_by(assignments.c.id.desc()).limit(1))
            if postops_owner:
                excluded.add(int(postops_owner))
            if stage_code == "QC" and pinned.get("workflow_owner_id"):
                excluded.add(int(pinned["workflow_owner_id"]))
        if stage_code == "Post-Ops":
            qc_owner = connection.scalar(select(table("los", "allocation_assignments").c.assigned_user_id).where(
                table("los", "allocation_assignments").c.application_id == application_id,
                table("los", "allocation_assignments").c.stage_code == "QC",
                table("los", "allocation_assignments").c.status == "OPEN",
                table("los", "allocation_assignments").c.assigned_user_id.is_not(None)
            ).order_by(table("los", "allocation_assignments").c.id.desc()).limit(1))
            if qc_owner:
                excluded.add(int(qc_owner))
    return excluded


def sync_credit_owner(connection, application_id, owner_id, now, *, actor_id=None,
                      allocation_type="AUTO", reason="Global stage-entry allocation", workload=None,
                      branch_id=None, tat_hours=None):
    """Persist the Credit workspace owner and append assignment history in one transaction.

    The global allocation transaction holds the summary row lock before calling this.
    A first Credit assignment must create the workspace state, not silently skip it.
    """
    state, assignments = (table("los", name) for name in ("credit_workflow_state", "credit_assignments"))
    current = connection.execute(select(state).where(
        state.c.application_id == application_id).with_for_update()).mappings().one_or_none()
    tat_values = {}
    if owner_id is not None and branch_id is not None and tat_hours is not None and not (current and current.get("tat_due_at")):
        from app.modules.masters.public import add_working_hours
        try:
            started = (current or {}).get("tat_started_at") or now
            tat_values = {"tat_started_at": started, "tat_due_at": add_working_hours(started, float(tat_hours), branch_id)}
        except (RuntimeError, ValueError, TypeError):
            logger.warning("Credit TAT cannot start: configure working hours and stage TAT for branch=%s", branch_id)
    if current is None:
        connection.execute(state.insert().values(application_id=application_id,
            assigned_analyst_id=owner_id, priority="NORMAL", step_state={}, updated_at=now, **tat_values))
    elif current["assigned_analyst_id"] != owner_id or tat_values:
        connection.execute(state.update().where(state.c.application_id == application_id).values(
            assigned_analyst_id=owner_id, updated_at=now, **tat_values))
    active = connection.execute(select(assignments).where(
        assignments.c.application_id == application_id, assignments.c.released_at.is_(None)
    ).order_by(assignments.c.id.desc())).mappings().all()
    # Reconciliation is idempotent; do not replace history or duplicate an active assignment.
    if owner_id is not None and len(active) == 1 and active[0]["analyst_id"] == owner_id:
        return
    if active:
        connection.execute(assignments.update().where(assignments.c.application_id == application_id,
            assignments.c.released_at.is_(None)).values(released_at=now))
    if owner_id is not None:
        connection.execute(assignments.insert().values(application_id=application_id, analyst_id=owner_id,
            assigned_by=actor_id, allocation_type=allocation_type, reason=reason,
            workload_snapshot=workload or {}, assigned_at=now))


def repair_missing_credit_owner(application_id, expected_owner, team_id):
    """Repair legacy cases only when current global allocation and summary agree.

    Never infer an analyst from the requesting employee or override a different
    existing Credit assignment. Conflicting assignments require manager review.
    """
    summary, allocation, state = (table("los", name) for name in
        ("los_summary", "allocation_assignments", "credit_workflow_state"))
    with database("los").begin() as connection:
        row = connection.execute(select(summary).where(summary.c.application_id == application_id
            ).with_for_update()).mappings().one_or_none()
        if not row or row["stage"] != "Credit" or row["assignee_user_id"] != expected_owner:
            return False
        current = connection.execute(select(allocation).where(
            allocation.c.application_id == application_id, allocation.c.stage_code == "Credit",
            allocation.c.status.in_(("OPEN", "UNASSIGNED"))
        ).order_by(allocation.c.id.desc()).limit(1)).mappings().one_or_none()
        if not current or current["status"] != "OPEN" or current["team_id"] != team_id or current["assigned_user_id"] != expected_owner:
            return False
        existing = connection.scalar(select(state.c.assigned_analyst_id).where(state.c.application_id == application_id))
        if existing is not None:
            return False
        sync_credit_owner(connection, application_id, expected_owner,
            datetime.now(timezone.utc).replace(tzinfo=None), reason="Repair missing Credit workspace owner")
        return True


def reconcile_missing_credit_owners():
    """Restore missing workspace rows for current, valid, already assigned cases."""
    summary, allocation, cases, state = (table("los", name) for name in
        ("los_summary", "allocation_assignments", "application_details", "credit_workflow_state"))
    with database("los").connect() as connection:
        rows = connection.execute(select(summary.c.application_id, summary.c.assignee_user_id,
            cases.c.branch_id, allocation.c.team_id).select_from(
            summary.join(cases, cases.c.id == summary.c.application_id)
            .join(allocation, allocation.c.application_id == summary.c.application_id)
            .outerjoin(state, state.c.application_id == summary.c.application_id)).where(
            summary.c.stage == "Credit", allocation.c.stage_code == "Credit", allocation.c.status == "OPEN",
            allocation.c.assigned_user_id == summary.c.assignee_user_id,
            state.c.assigned_analyst_id.is_(None))).mappings().all()
    from app.modules.identity_org.public import role_codes
    repaired = 0
    for row in rows:
        mapping = allocation_stage_team("Credit", branch_id=row["branch_id"])
        if not mapping or mapping["team_id"] != row["team_id"]:
            continue
        if not role_codes(row["assignee_user_id"], row["branch_id"]).intersection({"CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER"}):
            continue
        if allocation_member_available(row["team_id"], row["assignee_user_id"], branch_id=row["branch_id"]):
            repaired += repair_missing_credit_owner(row["application_id"], row["assignee_user_id"], row["team_id"])
    return repaired


def allocate_stage_entry(application_id: int, stage_code: str, source_stage: str | None,
                         branch_id: int, entered_at: datetime | None = None, event_key_override: str | None = None,
                         prefer_previous_owner: bool = True):
    """Idempotently assign a newly entered case; source Application is intentionally manual."""
    if stage_code not in AUTO_STAGES:
        return {"status": "NOT_APPLICABLE"}
    team_map = allocation_stage_team(stage_code, branch_id=branch_id)
    if not team_map or not team_map.get("auto_assign"):
        logger.error("No active allocation team map stage=%s application_id=%s", stage_code, application_id)
        return {"status": "UNCONFIGURED"}
    los_summary = table("los", "los_summary")
    with database("los").connect() as connection:
        entered = entered_at or connection.scalar(select(los_summary.c.stage_entered_at).where(
            los_summary.c.application_id == application_id))
        previous_owner = connection.scalar(select(table("los", "allocation_assignments").c.assigned_user_id).where(
            table("los", "allocation_assignments").c.application_id == application_id,
            table("los", "allocation_assignments").c.stage_code == stage_code,
            table("los", "allocation_assignments").c.assigned_user_id.is_not(None)
        ).order_by(table("los", "allocation_assignments").c.id.desc()).limit(1))
    if entered is None:
        entered = datetime.now(timezone.utc).replace(tzinfo=None)
    event_key = event_key_override or f"{application_id}:{stage_code}:{entered.isoformat()}"
    events = table("los", "allocation_stage_events")
    try:
        with database("los").begin() as connection:
            connection.execute(events.insert().values(event_key=event_key, application_id=application_id,
                stage_code=stage_code, source_stage=source_stage, created_at=datetime.now(timezone.utc).replace(tzinfo=None),
                result="PENDING", details={}))
    except IntegrityError:
        with database("los").connect() as connection:
            prior = connection.execute(select(events).where(events.c.event_key == event_key)).mappings().one_or_none()
        if not prior or prior["result"] != "PENDING":
            return dict(prior) if prior else {"status": "PENDING"}
        # A transition outbox record is created in the same transaction as the
        # stage change. Process it after commit when the API middleware drains it.

    assignment = table("los", "allocation_assignments")
    weights = allocation_stage_weights()
    conflicts = _conflicts(application_id, stage_code)
    with database("los").connect() as connection:
        pinned_owner = pinned_workflow_owner(connection, application_id, stage_code)

    def workload_loader(user_ids):
        if not user_ids:
            return {}
        with database("los").connect() as connection:
            rows = connection.execute(select(assignment.c.assigned_user_id, assignment.c.stage_code,
                func.count(assignment.c.id).label("case_count")).where(
                assignment.c.assigned_user_id.in_(user_ids), assignment.c.status == "OPEN"
            ).group_by(assignment.c.assigned_user_id, assignment.c.stage_code)).all()
        loads = {user_id: 0.0 for user_id in user_ids}
        for owner_id, owned_stage, case_count in rows:
            loads[int(owner_id)] = loads.get(int(owner_id), 0.0) + int(case_count) * float(weights.get(owned_stage, 1.0))
        return loads

    def write_reservation(person):
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            if source_stage and source_stage != stage_code:
                connection.execute(assignment.update().where(assignment.c.application_id == application_id,
                    assignment.c.stage_code == source_stage, assignment.c.status == "OPEN").values(
                    status="CLOSED", released_at=now))
            connection.execute(assignment.update().where(assignment.c.application_id == application_id,
                assignment.c.stage_code == stage_code, assignment.c.status.in_(("OPEN", "UNASSIGNED"))).values(
                status="CLOSED", released_at=now))
            connection.execute(assignment.insert().values(application_id=application_id, stage_code=stage_code,
                team_id=team_map["team_id"], assigned_user_id=person["user_id"], assigned_at=now,
                status="OPEN", assignment_kind="AUTO", previous_owner_id=previous_owner,
                source_event_id=None, remarks="Automatic stage-entry allocation"))
            connection.execute(los_summary.update().where(los_summary.c.application_id == application_id).values(
                assignee_user_id=person["user_id"]))
            if stage_code == "Credit":
                sync_credit_owner(connection, application_id, person["user_id"], now,
                    workload={"weighted_open_cases": person.get("weighted_open_cases", 0), "branch_id": branch_id},
                    branch_id=branch_id, tat_hours=team_map.get("tat_hours"))

    selection = reserve_allocation_member(team_map, branch_id, conflicts, workload_loader,
        reservation_writer=write_reservation, preferred_user_id=pinned_owner or (previous_owner if prefer_previous_owner else None),
        required_user_id=pinned_owner)
    chosen = selection["selected"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not chosen:
        recipients = {int(team_map["manager_user_id"])} if team_map.get("manager_user_id") else set()
        id_users, roles, role_links = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        with database("identity").connect() as identity_conn:
            recipients.update(identity_conn.execute(select(id_users.c.id).select_from(
                role_links.join(roles, roles.c.id == role_links.c.role_id).join(id_users, id_users.c.id == role_links.c.user_id)
            ).where(roles.c.code == "SUPER_ADMIN", id_users.c.status == "active")).scalars().all())
        with database("los").begin() as connection:
            if source_stage and source_stage != stage_code:
                connection.execute(assignment.update().where(assignment.c.application_id == application_id,
                    assignment.c.stage_code == source_stage, assignment.c.status == "OPEN").values(
                    status="CLOSED", released_at=now))
            connection.execute(assignment.update().where(assignment.c.application_id == application_id,
                assignment.c.stage_code == stage_code, assignment.c.status.in_(("OPEN", "UNASSIGNED"))).values(
                status="CLOSED", released_at=now))
            connection.execute(assignment.insert().values(application_id=application_id, stage_code=stage_code,
                team_id=team_map["team_id"], assigned_user_id=None, assigned_at=now,
                status="UNASSIGNED", assignment_kind="QUEUE", previous_owner_id=previous_owner,
                remarks="No active team member is eligible or below capacity"))
            connection.execute(los_summary.update().where(los_summary.c.application_id == application_id).values(assignee_user_id=None))
            if stage_code == "Credit":
                sync_credit_owner(connection, application_id, None, now)
            alerts = table("los", "allocation_alerts")
            for recipient in sorted(recipients):
                connection.execute(alerts.insert().values(application_id=application_id, stage_code=stage_code,
                    team_id=team_map["team_id"], recipient_user_id=recipient, alert_type="UNASSIGNED",
                    message=("Pinned workflow owner is unavailable or lacks this stage's approved team access. Manager review required."
                             if pinned_owner else "Case is waiting because no available team member is below capacity."), created_at=now))
    result = "ASSIGNED" if chosen else "UNASSIGNED"
    with database("los").begin() as connection:
        connection.execute(events.update().where(events.c.event_key == event_key).values(
            processed_at=now, result=result, details={"team_id": team_map["team_id"],
                "assigned_user_id": chosen["user_id"] if chosen else None,
                "excluded_user_ids": sorted(conflicts),
                "candidate_count": len(selection["candidates"])}))
    return {"status": result, "assigned_user_id": chosen["user_id"] if chosen else None,
            "team_id": team_map["team_id"], "event_key": event_key}


def process_pending_stage_events():
    events, summary, cases = (table("los", name) for name in
        ("allocation_stage_events", "los_summary", "application_details"))
    with database("los").connect() as connection:
        rows = connection.execute(select(events.c.event_key, events.c.application_id, events.c.stage_code,
            events.c.source_stage, cases.c.branch_id, summary.c.stage_entered_at
        ).select_from(events.join(summary, summary.c.application_id == events.c.application_id).join(
            cases, cases.c.id == events.c.application_id)).where(
            events.c.result == "PENDING", events.c.stage_code == summary.c.stage
        ).order_by(events.c.created_at).limit(50)).mappings().all()
    results = []
    for row in rows:
        results.append(allocate_stage_entry(row["application_id"], row["stage_code"], row["source_stage"],
            row["branch_id"], entered_at=row["stage_entered_at"], event_key_override=row["event_key"]))
    return results


def reconcile_unavailable_assignments():
    """Move open cases off users who are inactive, exited or on leave today."""
    assignments, summary, cases = (table("los", name) for name in
        ("allocation_assignments", "los_summary", "application_details"))
    with database("los").connect() as connection:
        current_cases = connection.execute(select(summary.c.application_id, summary.c.stage,
            summary.c.assignee_user_id, cases.c.branch_id, summary.c.stage_entered_at).select_from(
                summary.join(cases, cases.c.id == summary.c.application_id)).where(
                summary.c.stage.in_(AUTO_STAGES))).mappings().all()
    for case in current_cases:
        if not allocation_stage_team(case["stage"], branch_id=case["branch_id"]):
            continue
        with database("los").connect() as connection:
            exists = connection.scalar(select(assignments.c.id).where(
                assignments.c.application_id == case["application_id"],
                assignments.c.stage_code == case["stage"],
                assignments.c.status.in_(("OPEN", "UNASSIGNED"))).limit(1))
        if exists:
            continue
        team_map = allocation_stage_team(case["stage"], branch_id=case["branch_id"])
        if case["assignee_user_id"] is not None:
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            with database("los").begin() as connection:
                connection.execute(assignments.insert().values(application_id=case["application_id"],
                    stage_code=case["stage"], team_id=team_map["team_id"],
                    assigned_user_id=case["assignee_user_id"], assigned_at=case["stage_entered_at"] or now,
                    status="OPEN", assignment_kind="MIGRATION", remarks="Existing case owner retained during allocation migration"))
        else:
            allocate_stage_entry(case["application_id"], case["stage"], None,
                case["branch_id"], entered_at=case["stage_entered_at"])
    with database("los").connect() as connection:
        rows = connection.execute(select(assignments.c.application_id, assignments.c.stage_code,
            assignments.c.team_id, assignments.c.assigned_user_id, assignments.c.assigned_at,
            cases.c.branch_id, summary.c.stage_entered_at).select_from(assignments.join(summary,
            summary.c.application_id == assignments.c.application_id).join(
            cases, cases.c.id == assignments.c.application_id)).where(
                assignments.c.status == "OPEN", assignments.c.assigned_user_id.is_not(None),
                assignments.c.stage_code == summary.c.stage
            )).mappings().all()
    moved = 0
    for row in rows:
        mapping = allocation_stage_team(row["stage_code"], branch_id=row["branch_id"])
        due = None
        if row["stage_code"] == "Credit":
            credit_state = table("los", "credit_workflow_state")
            with database("los").connect() as connection:
                due = connection.scalar(select(credit_state.c.tat_due_at).where(
                    credit_state.c.application_id == row["application_id"]))
        if due is None and mapping:
            from datetime import timedelta
            due = row["assigned_at"] + timedelta(hours=float(mapping.get("tat_hours") or 24))
        if due and datetime.now(timezone.utc).replace(tzinfo=None) > due and mapping and mapping.get("manager_user_id"):
            alerts = table("los", "allocation_alerts")
            with database("los").begin() as connection:
                exists = connection.scalar(select(alerts.c.id).where(alerts.c.application_id == row["application_id"],
                    alerts.c.stage_code == row["stage_code"], alerts.c.alert_type == "TAT_BREACH",
                    alerts.c.resolved_at.is_(None), alerts.c.recipient_user_id == mapping["manager_user_id"]))
                if not exists:
                    connection.execute(alerts.insert().values(application_id=row["application_id"],
                        stage_code=row["stage_code"], team_id=row["team_id"],
                        recipient_user_id=mapping["manager_user_id"], alert_type="TAT_BREACH",
                        message="Case is past the stage time limit. Manager review is required.",
                        created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        if not mapping:
            continue
        if allocation_member_available(row["team_id"], row["assigned_user_id"], branch_id=row["branch_id"]):
            if row["stage_code"] == "Credit" and mapping["team_id"] == row["team_id"]:
                from app.modules.identity_org.public import role_codes
                if role_codes(row["assigned_user_id"], row["branch_id"]).intersection({"CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER"}):
                    repair_missing_credit_owner(row["application_id"], row["assigned_user_id"], row["team_id"])
            continue
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            connection.execute(assignments.update().where(assignments.c.application_id == row["application_id"],
                assignments.c.stage_code == row["stage_code"], assignments.c.status == "OPEN").values(
                status="CLOSED", released_at=now, remarks="Released because assigned employee is unavailable"))
            connection.execute(summary.update().where(summary.c.application_id == row["application_id"]).values(
                assignee_user_id=None))
            if row["stage_code"] == "Credit":
                sync_credit_owner(connection, row["application_id"], None, now)
        try:
            result = allocate_stage_entry(row["application_id"], row["stage_code"], row["stage_code"],
                row["branch_id"], entered_at=now)
            if result.get("status") in {"ASSIGNED", "UNASSIGNED"}:
                moved += 1
        except Exception:
            logger.exception("Could not reallocate unavailable owner application_id=%s stage=%s",
                row["application_id"], row["stage_code"])
    return moved
