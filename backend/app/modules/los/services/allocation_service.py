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
        if stage_code in {"Post-Ops", "Disbursal", "QC"}:
            assignments = table("los", "allocation_assignments")
            postops_owner = connection.scalar(select(assignments.c.assigned_user_id).where(
                assignments.c.application_id == application_id,
                assignments.c.stage_code == "Post-Ops", assignments.c.status == "OPEN",
                assignments.c.assigned_user_id.is_not(None)
            ).order_by(assignments.c.id.desc()).limit(1))
            if postops_owner:
                excluded.add(int(postops_owner))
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
    credit_state = table("los", "credit_workflow_state")
    credit_assignments = table("los", "credit_assignments")
    weights = allocation_stage_weights()
    conflicts = _conflicts(application_id, stage_code)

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
                assignment.c.stage_code == stage_code, assignment.c.status == "OPEN").values(
                status="CLOSED", released_at=now))
            connection.execute(assignment.insert().values(application_id=application_id, stage_code=stage_code,
                team_id=team_map["team_id"], assigned_user_id=person["user_id"], assigned_at=now,
                status="OPEN", assignment_kind="AUTO", previous_owner_id=previous_owner,
                source_event_id=None, remarks="Automatic stage-entry allocation"))
            connection.execute(los_summary.update().where(los_summary.c.application_id == application_id).values(
                assignee_user_id=person["user_id"]))
            if stage_code == "Credit":
                state_row = connection.execute(select(credit_state.c.application_id).where(
                    credit_state.c.application_id == application_id)).first()
                if state_row:
                    connection.execute(credit_state.update().where(credit_state.c.application_id == application_id).values(
                        assigned_analyst_id=person["user_id"], updated_at=now))
                # Preserve the earlier allocation history contract for existing Credit APIs.
                prior_credit = connection.execute(select(credit_assignments.c.id).where(
                    credit_assignments.c.application_id == application_id
                ).order_by(credit_assignments.c.id.desc()).limit(1)).scalar_one_or_none()
                if prior_credit:
                    connection.execute(credit_assignments.update().where(credit_assignments.c.id == prior_credit).values(
                        analyst_id=person["user_id"], allocation_type="AUTO", reason="Global stage-entry allocation",
                        assigned_by=None, assigned_at=now))
                else:
                    connection.execute(credit_assignments.insert().values(application_id=application_id,
                        analyst_id=person["user_id"], assigned_by=None, allocation_type="AUTO",
                        reason="Global stage-entry allocation", workload_snapshot={
                            "weighted_open_cases": person.get("weighted_open_cases", 0), "branch_id": branch_id},
                        assigned_at=now))

    selection = reserve_allocation_member(team_map, branch_id, conflicts, workload_loader,
        reservation_writer=write_reservation, preferred_user_id=previous_owner if prefer_previous_owner else None)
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
                assignment.c.stage_code == stage_code, assignment.c.status == "OPEN").values(
                status="CLOSED", released_at=now))
            connection.execute(assignment.insert().values(application_id=application_id, stage_code=stage_code,
                team_id=team_map["team_id"], assigned_user_id=None, assigned_at=now,
                status="UNASSIGNED", assignment_kind="QUEUE", previous_owner_id=previous_owner,
                remarks="No active team member is eligible or below capacity"))
            connection.execute(los_summary.update().where(los_summary.c.application_id == application_id).values(assignee_user_id=None))
            alerts = table("los", "allocation_alerts")
            for recipient in sorted(recipients):
                connection.execute(alerts.insert().values(application_id=application_id, stage_code=stage_code,
                    team_id=team_map["team_id"], recipient_user_id=recipient, alert_type="UNASSIGNED",
                    message="Case is waiting because no available team member is below capacity.", created_at=now))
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
        if not mapping or allocation_member_available(row["team_id"], row["assigned_user_id"], branch_id=row["branch_id"]):
            continue
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            connection.execute(assignments.update().where(assignments.c.application_id == row["application_id"],
                assignments.c.stage_code == row["stage_code"], assignments.c.status == "OPEN").values(
                status="CLOSED", released_at=now, remarks="Released because assigned employee is unavailable"))
            connection.execute(summary.update().where(summary.c.application_id == row["application_id"]).values(
                assignee_user_id=None))
        try:
            result = allocate_stage_entry(row["application_id"], row["stage_code"], row["stage_code"],
                row["branch_id"], entered_at=now)
            if result.get("status") in {"ASSIGNED", "UNASSIGNED"}:
                moved += 1
        except Exception:
            logger.exception("Could not reallocate unavailable owner application_id=%s stage=%s",
                row["application_id"], row["stage_code"])
    return moved
