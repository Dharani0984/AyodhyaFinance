"""Global allocation queues and audited assignment actions."""
from datetime import datetime, timezone, date
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.shared.db import database, table
from app.modules.audit.public import make_event, publish_event
from app.modules.identity_org.public import role_codes, allocation_stage_team, scope_matches, stage_role_matches
from app.shared.events.bus import event_bus
from app.shared.events.contracts import NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1
from app.modules.los.services.allocation_ui_rules import (candidate_is_eligible, member_availability,
    reassignment_reason_required, choose_balanced_member, visible_team_ids)
from app.modules.los.services.allocation_service import PINNED_OWNER_STAGES, pinned_workflow_owner

logger = logging.getLogger("ayodhya.allocation.api")


class AssignmentAction(BaseModel):
    user_id: int | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, max_length=500)
    mode: str = Field(default="MANUAL", pattern="^(MANUAL|AUTO)$")


class BulkAssignment(BaseModel):
    application_ids: list[int] = Field(min_length=1, max_length=200)
    user_id: int | None = Field(default=None, gt=0)
    reason: str | None = Field(default=None, max_length=500)
    mode: str = Field(default="MANUAL", pattern="^(MANUAL|AUTO|BALANCE)$")


class LeaveChange(BaseModel):
    leave_from: date
    leave_to: date
    reason: str = Field(min_length=3, max_length=500)


class ReturnStepInput(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    target_stage: str | None = Field(default=None, min_length=1, max_length=80)
    target_sub_stage: str | None = Field(default=None, min_length=1, max_length=120)


def resolve_return_target(ordered_steps, current_stage, current_substage, requested_stage=None,
                          requested_substage=None, previous_target=None):
    """Validate an explicitly selected earlier workflow step, with legacy fallback."""
    current = (current_stage, current_substage or "")
    try:
        current_index = ordered_steps.index(current)
    except ValueError as exc:
        raise ValueError("The case's current step is not present in its configured workflow") from exc
    if requested_stage is None and requested_substage is None:
        target = previous_target
        if target is None:
            raise ValueError("This case has no earlier workflow step to return to")
    elif not requested_stage or requested_substage is None:
        raise ValueError("Choose both a return stage and a return step")
    else:
        target = (requested_stage, requested_substage)
    try:
        target_index = ordered_steps.index(target)
    except ValueError as exc:
        raise ValueError("Choose a valid step from this case's configured workflow") from exc
    if target_index >= current_index:
        raise ValueError("A case can only be returned to an earlier workflow step")
    return target


def return_case_query(summary, cases, application_id):
    """Lock the workflow row and include branch ownership for post-return events."""
    return select(summary, cases.c.branch_id.label("branch_id")).select_from(
        summary.join(cases, cases.c.id == summary.c.application_id)
    ).where(summary.c.application_id == application_id).with_for_update()


def reject_different_workflow_owner(pinned_owner, candidate):
    if pinned_owner is not None and int(pinned_owner) != int(candidate):
        raise HTTPException(409, "This case belongs to its recorded workflow owner. Restore that employee's approved stage access before assigning.")

def create_allocation_router(actor_dependency):
    router = APIRouter(prefix="/api/los/allocation", tags=["Allocation"])

    def scope(user_id):
        roles = role_codes(user_id)
        if "SUPER_ADMIN" in roles:
            return visible_team_ids(roles,None,None)
        teams, members = table("identity", "allocation_teams"), table("identity", "team_members")
        today = date.today()
        with database("identity").connect() as connection:
            ids = set(connection.execute(select(teams.c.id).where(
                teams.c.status == "ACTIVE", teams.c.manager_user_id == user_id,
                teams.c.effective_from <= today,
                or_(teams.c.effective_to.is_(None), teams.c.effective_to >= today))).scalars().all())
            manager_membership = connection.execute(select(members.c.team_id).where(
                members.c.user_id == user_id, members.c.status == "ACTIVE",
                members.c.level.in_(("TEAM_MANAGER", "MANAGER")), members.c.effective_from <= today,
                or_(members.c.effective_to.is_(None), members.c.effective_to >= today))).scalars().all()
        ids=visible_team_ids(roles,ids,manager_membership)
        if not ids:
            raise HTTPException(403, "Allocation is available to Super Admins and team managers")
        return ids

    def emit_action(user_id, row, action, reason, old_user, new_user):
        now = datetime.now(timezone.utc).isoformat()
        roles = sorted(role_codes(user_id))
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user_id,
            actor_name=f"Employee {user_id}", actor_role=",".join(roles), branch_id=row["branch_id"],
            occurred_at=now, module="los", entity="allocation", entity_id=str(row["application_id"]),
            action=action, old_value={"assigned_user_id": old_user},
            new_value={"assigned_user_id": new_user, "team_id": row["team_id"], "stage": row["stage"]},
            reason=reason))
        if new_user:
            event_bus.publish(NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION,
                NotificationRequestedV1(event_id=str(uuid.uuid4()), event_name="ALLOCATION_ASSIGNED",
                    channel="IN_APP", language="English", recipient=str(new_user),
                    variables={"application_id": str(row["application_id"]), "stage": row["stage"]}))

    def queue_data(user_id, *, team_id=None, stage=None, branch_id=None, user_filter=None,
                   tat_status=None, search=None):
        allowed_teams = scope(user_id)
        assignments, summary, cases = (table("los", name) for name in
            ("allocation_assignments", "los_summary", "application_details"))
        requirements, products = table("los", "loan_requirement"), table("los", "product_versions")
        teams, members, users = (table("identity", name) for name in
            ("allocation_teams", "team_members", "users"))
        # LOS and Identity are separate databases. Only LOS-owned tables may
        # appear in this query; enrich the rows from Identity after reading LOS.
        previous = assignments.alias("latest_stage_assignment")
        latest = select(previous.c.id).where(previous.c.application_id == cases.c.id,
            previous.c.stage_code == summary.c.stage,
            previous.c.status.in_(("OPEN", "UNASSIGNED"))).correlate(cases, summary).order_by(previous.c.id.desc()).limit(1).scalar_subquery()
        query = select(cases.c.id.label("application_id"), cases.c.application_number,cases.c.sourced_by_user_id,cases.c.customer_id,
            summary.c.stage, summary.c.status.label("case_status"), cases.c.branch_id,
            summary.c.stage_entered_at, requirements.c.requested_amount, products.c.product_code,
            products.c.sub_product_code, assignments.c.id.label("assignment_id"), assignments.c.team_id,
            assignments.c.assigned_user_id, assignments.c.assigned_at,
            assignments.c.status.label("assignment_status")).select_from(
                cases.join(summary, summary.c.application_id == cases.c.id)
                .join(requirements, requirements.c.application_id == cases.c.id)
                .join(products, products.c.id == requirements.c.product_version_id)
                .outerjoin(assignments, (assignments.c.application_id == cases.c.id)
                    & (assignments.c.stage_code == summary.c.stage) & (assignments.c.id == latest)))
        query=query.where(summary.c.status.notin_(("Completed","Rejected","Cancelled","Declined","Disbursed")))
        stage_mappings = {}
        if team_id and allowed_teams is not None and team_id not in allowed_teams:
            raise HTTPException(403, "That team is outside your allocation scope")
        # Resolve unmapped/unassigned rows with the branch-aware stage map below.
        if allowed_teams is not None:
            query = query.where(or_(assignments.c.team_id.in_(allowed_teams),
                assignments.c.team_id.is_(None), assignments.c.assigned_user_id.is_(None)))
        if stage: query = query.where(summary.c.stage == stage)
        if branch_id: query = query.where(cases.c.branch_id == branch_id)
        if user_filter: query = query.where(or_(assignments.c.assigned_user_id == user_filter,
            (summary.c.stage == "Application") & assignments.c.assigned_user_id.is_(None) & (cases.c.sourced_by_user_id == user_filter)))
        if search: query = query.where(cases.c.application_number.ilike(f"%{search.strip()}%"))
        with database("los").connect() as connection:
            rows = connection.execute(query.order_by(summary.c.stage, cases.c.application_number)).mappings().all()
            pinned_ids = {row["application_id"] for row in rows if row["stage"] in PINNED_OWNER_STAGES}
            pinned = {}
            if pinned_ids:
                workflow_state = table("los", "post_sanction_workflow_state")
                pinned = {app_id: (snapshot or {}).get("workflow_owner_id") for app_id, snapshot in
                          connection.execute(select(workflow_state.c.application_id, workflow_state.c.sanction)
                          .where(workflow_state.c.application_id.in_(pinned_ids)))}
            load_rows = connection.execute(select(assignments.c.assigned_user_id, func.count(assignments.c.id))
                .where(assignments.c.status == "OPEN", assignments.c.assigned_user_id.is_not(None))
                .group_by(assignments.c.assigned_user_id)).all()
            sales_assigned=select(assignments.c.id).where(assignments.c.application_id==cases.c.id,
                assignments.c.stage_code=="Application",assignments.c.status=="OPEN").exists()
            sales_load_rows=connection.execute(select(cases.c.sourced_by_user_id,func.count(cases.c.id))
                .select_from(cases.join(summary,summary.c.application_id==cases.c.id))
                .where(summary.c.stage=="Application",~sales_assigned).group_by(cases.c.sourced_by_user_id)).all()
            alerts_table = table("los", "allocation_alerts")
            alert_query=select(alerts_table, cases.c.application_number, cases.c.branch_id).select_from(
                alerts_table.join(cases, cases.c.id == alerts_table.c.application_id)).where(alerts_table.c.resolved_at.is_(None))
            if branch_id: alert_query=alert_query.where(cases.c.branch_id == branch_id)
            if team_id: alert_query=alert_query.where(alerts_table.c.team_id == team_id)
            if stage: alert_query=alert_query.where(alerts_table.c.stage_code == stage)
            if allowed_teams is not None: alert_query=alert_query.where(alerts_table.c.team_id.in_(allowed_teams))
            alert_rows = connection.execute(alert_query.order_by(alerts_table.c.created_at.desc())).mappings().all()
        if allowed_teams is None:
            team_query = select(teams.c.id, teams.c.team_code, teams.c.name, teams.c.manager_user_id, teams.c.scope_type, teams.c.scope_id).where(teams.c.status=="ACTIVE")
        else:
            team_query = select(teams.c.id, teams.c.team_code, teams.c.name, teams.c.manager_user_id, teams.c.scope_type, teams.c.scope_id).where(teams.c.id.in_(allowed_teams),teams.c.status=="ACTIVE")
        with database("identity").connect() as connection:
            today=date.today()
            team_rows = connection.execute(team_query.where(teams.c.effective_from<=today,
                or_(teams.c.effective_to.is_(None),teams.c.effective_to>=today))).mappings().all()
            member_query = select(members.c.id, members.c.team_id, members.c.user_id, members.c.level, members.c.capacity_cap,
                members.c.scope_type, members.c.scope_id, users.c.exit_date,
                members.c.availability, members.c.leave_from, members.c.leave_to, members.c.last_assignment_at, users.c.employee_code,
                users.c.full_name).select_from(members.join(users, users.c.id == members.c.user_id)
                    .join(teams, teams.c.id==members.c.team_id)).where(
                    members.c.status == "ACTIVE", users.c.status == "active", or_(users.c.exit_date.is_(None),users.c.exit_date>=today))
            member_query=member_query.where(members.c.effective_from<=today,
                or_(members.c.effective_to.is_(None),members.c.effective_to>=today),teams.c.status=="ACTIVE",
                teams.c.effective_from<=today,or_(teams.c.effective_to.is_(None),teams.c.effective_to>=today))
            if allowed_teams is not None: member_query = member_query.where(members.c.team_id.in_(allowed_teams))
            member_rows = connection.execute(member_query).mappings().all()
            branches = table("identity", "branches")
            branch_rows = connection.execute(select(branches.c.id, branches.c.region, branches.c.name, branches.c.branch_code, branches.c.status, branches.c.deleted_at, branches.c.effective_from, branches.c.effective_to)).mappings().all()
            branch_index = {int(row["id"]): dict(row) for row in branch_rows}
            branch_region = {key: row["region"] for key, row in branch_index.items()}
            access, roles = table("identity","user_branch_roles"), table("identity","roles")
            active_branch_ids = {b["id"] for b in branch_rows if b["status"]=="active" and not b["deleted_at"] and (not b["effective_from"] or b["effective_from"]<=today) and (not b["effective_to"] or b["effective_to"]>=today)}
            staff_access = {}
            for employee_id, assigned_branch, role in connection.execute(select(access.c.user_id, access.c.branch_id, roles.c.code)
                .select_from(access.join(roles, roles.c.id==access.c.role_id))
                .where(roles.c.status=="active", access.c.branch_id.in_(active_branch_ids))):
                staff_access.setdefault((employee_id, assigned_branch), set()).add(role)

        customer_ids = {row["customer_id"] for row in rows if row["customer_id"] is not None}
        customer_names = {}
        if customer_ids:
            customers = table("customer", "customers")
            with database("customer").connect() as connection:
                customer_names = dict(connection.execute(select(customers.c.id, customers.c.full_name)
                    .where(customers.c.id.in_(customer_ids))).all())
        from app.modules.identity_org.public import accessible_branches
        branch_options = accessible_branches(user_id)
        option_ids = {item["id"] for item in branch_options}
        branch_options += [{name: branch_index[key][name] for name in ("id","name","branch_code")} for key in sorted({int(row["branch_id"]) for row in rows} - option_ids)
                           if key in active_branch_ids and (allowed_teams is None or any(row["team_id"] in allowed_teams and row["branch_id"]==key for row in rows))]
        team_index = {int(row["id"]): dict(row) for row in team_rows}
        members_by_team = {}
        for row in member_rows: members_by_team.setdefault(int(row["team_id"]), []).append(dict(row))
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        workload = {int(k): int(v) for k, v in load_rows}
        for owner_id,count in sales_load_rows:
            if owner_id is not None: workload[int(owner_id)]=workload.get(int(owner_id),0)+int(count)
        assigned_cases = []
        for raw in rows:
            row = dict(raw)
            row["branch_name"] = branch_index.get(int(row["branch_id"]), {}).get("name")
            row["customer_name"] = customer_names.get(row.pop("customer_id"))
            key = (row["stage"], row["branch_id"])
            if key not in stage_mappings:
                stage_mappings[key] = allocation_stage_team(row["stage"], branch_id=row["branch_id"])
            mapping = stage_mappings[key]
            if row.get("team_id") is None or row.get("assignment_status") == "UNASSIGNED":
                row["team_id"] = mapping["team_id"] if mapping else None
            if allowed_teams is not None and row["team_id"] not in allowed_teams:
                continue
            if team_id and row["team_id"] != team_id:
                continue
            team = team_index.get(int(row["team_id"] or 0), {})
            if allowed_teams is not None and (not team or not scope_matches(team["scope_type"], team["scope_id"], row["branch_id"], branch_region.get(row["branch_id"]))):
                continue
            row["team_name"] = team.get("name")
            row["manager_user_id"] = team.get("manager_user_id")
            row["tat_hours"] = mapping.get("tat_hours") if mapping else None
            if row.get("assigned_user_id") is None and row["stage"] == "Application" and row.get("sourced_by_user_id"):
                row["assigned_user_id"] = row["sourced_by_user_id"]
                row["assignment_status"] = "OPEN"
            owner = next((item for item in member_rows if item["user_id"] == row["assigned_user_id"]), None)
            started = row["assigned_at"] or row["stage_entered_at"]
            age_hours = max(0.0, (now - started).total_seconds() / 3600) if started else 0.0
            tat_left = float(row["tat_hours"] or 24) - age_hours
            row.update({"team_code": team_index.get(int(row["team_id"] or 0), {}).get("team_code"),
                "assigned_user": owner["full_name"] if owner else None,
                "employee_code": owner["employee_code"] if owner else None,
                "age_hours": round(age_hours, 1), "tat_left_hours": round(tat_left, 1),
                "tat_status": "BREACHED" if tat_left < 0 else "ON_TRACK",
                "assignment_status": row["assignment_status"] or "UNASSIGNED",
                "product": " / ".join(x for x in (row.pop("product_code", None), row.pop("sub_product_code", None)) if x)})
            region = branch_region.get(int(row["branch_id"]))
            row["workflow_owner_id"] = pinned.get(row["application_id"])
            row["candidates"], row["excluded_candidates"] = eligible_candidates(row, user_id, members_by_team, workload,
                region, staff_access, team, mapping)
            assigned_cases.append(row)
        if tat_status: assigned_cases = [row for row in assigned_cases if row["tat_status"] == tat_status.upper()]
        breach_counts = {}
        for item in assigned_cases:
            if item["tat_status"] == "BREACHED" and item["assigned_user_id"]:
                owner = int(item["assigned_user_id"]); breach_counts[owner] = breach_counts.get(owner, 0) + 1
        scoped_teams = [t for t in team_index.values() if not branch_id or
            scope_matches(t["scope_type"], t["scope_id"], branch_id, branch_region.get(branch_id))]
        scoped_ids = {t["id"] for t in scoped_teams}
        workload_members = [row for row in member_rows if row["team_id"] in scoped_ids and
            (not team_id or row["team_id"] == team_id) and
            (not branch_id or (scope_matches(row["scope_type"], row["scope_id"], branch_id, branch_region.get(branch_id))
                and (row["user_id"], branch_id) in staff_access))]
        # Multiple memberships must not multiply the displayed workload/capacity.
        unique_members = {}
        for row in workload_members:
            unique_members.setdefault((row["team_id"], row["user_id"]), row)
        workload_out = [{"member_id": row["id"], "user_id": row["user_id"], "name": row["full_name"], "employee_code": row["employee_code"],
            "team_id": row["team_id"], "team": team_index.get(int(row["team_id"]), {}).get("name"),
            "open_cases": workload.get(int(row["user_id"]), 0), "tat_breaches": breach_counts.get(int(row["user_id"]), 0),
            "capacity": row["capacity_cap"], "availability": availability_label(row)} for row in unique_members.values()]
        return {"cases": assigned_cases, "workload": workload_out, "teams": scoped_teams,
            "alerts": [{**dict(row), "branch_name": branch_index.get(int(row["branch_id"]), {}).get("name")} for row in alert_rows],
            "branches": sorted(branch_options, key=lambda item: item["name"]), "can_manage": True,
            "is_super_admin": "SUPER_ADMIN" in role_codes(user_id)}

    def eligible_candidates(row, user_id, members_by_team, workload, branch_region, staff_access, team, mapping):
        team_id = row.get("team_id")
        if team_id is None or not team or not scope_matches(team["scope_type"], team["scope_id"], row["branch_id"], branch_region):
            return [], []
        levels = set((mapping.get("conflict_rules") or {}).get("eligible_levels") or []) if mapping and mapping["team_id"] == team_id else set()
        from app.modules.los.services.allocation_service import _conflicts
        excluded = _conflicts(row["application_id"], row["stage"])
        eligible, conflicts = [], []
        try:
            seen = set()
            for member in members_by_team.get(int(team_id), []):
                if row.get("workflow_owner_id") is not None and int(member["user_id"]) != int(row["workflow_owner_id"]):
                    continue
                if not scope_matches(member["scope_type"], member["scope_id"], row["branch_id"], branch_region):
                    continue
                if not stage_role_matches(row["stage"], staff_access.get((member["user_id"], row["branch_id"]), set())):
                    conflicts.append({"user_id": member["user_id"], "name": member["full_name"], "reason": "Missing approved branch role for this stage."})
                    continue
                if levels and member["level"] not in levels:
                    conflicts.append({"user_id": member["user_id"], "name": member["full_name"], "reason": "Team level is not eligible under the stage map."})
                    continue
                if member["user_id"] in seen:
                    continue
                open_count = workload.get(int(member["user_id"]), 0)
                allowed, why = candidate_is_eligible(member,team_id,row["branch_id"],branch_region,excluded,workload)
                if int(member["user_id"]) in excluded:
                    conflicts.append({"user_id": member["user_id"], "name": member["full_name"], "reason": conflict_reason(row["stage"])})
                elif allowed:
                    seen.add(member["user_id"])
                    eligible.append({"user_id": member["user_id"], "name": member["full_name"],
                        "employee_code": member["employee_code"], "open_cases": open_count,
                        "availability": member_availability(member), "last_assignment_at": member.get("last_assignment_at")})
                else:
                    conflicts.append({"user_id": member["user_id"], "name": member["full_name"], "reason": why})
        except Exception:
            logger.exception("Could not build allocation candidates application_id=%s actor_id=%s", row.get("application_id"), user_id)
            raise
        return eligible, conflicts

    availability_label = member_availability

    def conflict_reason(stage):
        if stage == "Post-Ops": return "The QC checker must differ from the Post-Ops maker."
        if stage in {"Credit", "Sanction", "Post-Ops", "Disbursal", "QC"}:
            return "This person prepared or recommended this case."
        return "This person has a conflict on this case."

    @router.get("/overview")
    @router.get("/queue")
    def overview(team_id: int | None = None, stage: str | None = None, branch_id: int | None = None,
                 user_id: int | None = None, tat_status: str | None = None, search: str | None = None,
                 user: int = Depends(actor_dependency)):
        try:
            data = queue_data(user, team_id=team_id, stage=stage, branch_id=branch_id,
                user_filter=user_id, tat_status=tat_status, search=search)
            return data
        except HTTPException: raise
        except Exception:
            logger.exception("Could not load allocation queue actor_id=%s", user)
            raise HTTPException(503, "Allocation queue could not be loaded. Retry in a moment.")

    @router.post("/assign/{application_id}")
    def assign(application_id: int, data: AssignmentAction, user: int = Depends(actor_dependency)):
        try:
            current = next((row for row in queue_data(user)["cases"] if row["application_id"] == application_id), None)
            if not current: raise HTTPException(404, "Case is not in a team you can manage")
            old_owner = current.get("assigned_user_id")
            if data.mode == "AUTO":
                if current["stage"] == "Application":
                    raise HTTPException(422,"Sales assignment is selected at lead creation or manually; Auto-assign is disabled")
                if old_owner is not None and not (data.reason or "").strip():
                    raise HTTPException(422,"A reason is required before re-running allocation for an assigned case")
                effective = allocation_stage_team(current["stage"], branch_id=current["branch_id"])
                if not effective or effective["team_id"] != current["team_id"]:
                    raise HTTPException(409, "The configured stage team has changed. Ask an administrator to review the existing assignment.")
                from app.modules.los.services.allocation_service import allocate_stage_entry
                result = allocate_stage_entry(application_id, current["stage"], current["stage"], current["branch_id"], event_key_override=f"{application_id}:{current['stage']}:manual:{uuid.uuid4().hex}", prefer_previous_owner=False)
                chosen = result.get("assigned_user_id")
            else:
                if data.user_id is None: raise HTTPException(422, "Choose a team member")
                reject_different_workflow_owner(current.get("workflow_owner_id"), data.user_id)
                if reassignment_reason_required(old_owner,data.user_id,data.reason):
                    raise HTTPException(422, "A reason is required to reassign a case")
                option = next((item for item in current["candidates"] if item["user_id"] == data.user_id), None)
                if not option: raise HTTPException(422, "Choose an available, conflict-free member of this stage team")
                chosen = data.user_id
                assignment = table("los", "allocation_assignments"); summary = table("los", "los_summary")
                cases = table("los", "application_details")
                now = datetime.now(timezone.utc).replace(tzinfo=None)
                with database("los").begin() as connection:
                    locked_case=connection.execute(select(summary.c.stage,cases.c.branch_id).select_from(
                        summary.join(cases,cases.c.id==summary.c.application_id)).where(
                        summary.c.application_id==application_id).with_for_update()).mappings().one_or_none()
                    if not locked_case or locked_case["stage"]!=current["stage"]:
                        raise HTTPException(409,"The case moved to another stage. Refresh the allocation queue.")
                    reject_different_workflow_owner(
                        pinned_workflow_owner(connection, application_id, locked_case["stage"]), chosen)
                    old_owner=connection.scalar(select(assignment.c.assigned_user_id).where(
                        assignment.c.application_id==application_id,assignment.c.stage_code==current["stage"],
                        assignment.c.status.in_(("OPEN","UNASSIGNED"))).order_by(assignment.c.id.desc()).limit(1))
                    if old_owner is None and current["stage"]=="Application":
                        old_owner=connection.scalar(select(table("los","application_details").c.sourced_by_user_id).where(
                            table("los","application_details").c.id==application_id))
                    if reassignment_reason_required(old_owner,chosen,data.reason):
                        raise HTTPException(422,"A reason is required to reassign a case")
                    connection.execute(assignment.update().where(assignment.c.application_id == application_id,
                        assignment.c.stage_code == current["stage"], assignment.c.status.in_(("OPEN", "UNASSIGNED")))
                        .values(status="CLOSED", released_at=now, remarks=(data.reason or "Manual assignment")))
                    connection.execute(assignment.insert().values(application_id=application_id, stage_code=current["stage"],
                        team_id=current["team_id"], assigned_user_id=chosen, assigned_at=now, status="OPEN",
                        assignment_kind="MANUAL", previous_owner_id=old_owner, remarks=(data.reason or "Manual assignment")))
                    connection.execute(summary.update().where(summary.c.application_id == application_id).values(assignee_user_id=chosen))
                    if current["stage"]=="Application":
                        app_table=table("los","application_details")
                        connection.execute(app_table.update().where(app_table.c.id==application_id).values(sourced_by_user_id=chosen))
                    if current["stage"] == "Credit":
                        from app.modules.los.services.allocation_service import sync_credit_owner
                        sync_credit_owner(connection, application_id, chosen, now, actor_id=user,
                            allocation_type="MANUAL", reason=data.reason or "Manual assignment",
                            branch_id=current["branch_id"], tat_hours=current.get("tat_hours"))
                emit_action(user,current,"CASE_REASSIGNED" if old_owner else "CASE_ASSIGNED",data.reason,old_owner,chosen)
            if data.mode == "AUTO": emit_action(user,current,"CASE_AUTO_ASSIGNED","Auto assignment requested",old_owner,chosen)
            return {"status":"ASSIGNED" if chosen else "UNASSIGNED","assigned_user_id":chosen}
        except HTTPException: raise
        except Exception:
            logger.exception("Could not assign application_id=%s actor_id=%s", application_id, user)
            raise HTTPException(503,"Assignment could not be saved. Retry in a moment.")

    @router.post("/bulk-assign")
    def bulk_assign(data: BulkAssignment, user: int = Depends(actor_dependency)):
        try:
            rows = queue_data(user)["cases"]
            wanted = [row for row in rows if row["application_id"] in set(data.application_ids)]
            if len(wanted) != len(set(data.application_ids)): raise HTTPException(403,"One or more selected cases are outside your team scope")
            if data.mode in {"MANUAL", "BALANCE", "AUTO"} and not (data.reason or "").strip() and any(row["assigned_user_id"] for row in wanted):
                raise HTTPException(422,"A reason is required when reassigning selected cases")
            result=[]
            for app_id in data.application_ids:
                fresh_rows = queue_data(user)["cases"]
                row = next((item for item in fresh_rows if item["application_id"] == app_id), None)
                if row is None: raise HTTPException(403,"A selected case is outside your team scope")
                selected = data
                if data.mode == "BALANCE":
                    if not row["candidates"]: raise HTTPException(409,f"No eligible member for {row['application_number']}")
                    person=choose_balanced_member(row["candidates"])
                    selected = AssignmentAction(user_id=person["user_id"],reason=data.reason,mode="MANUAL")
                else:
                    selected = AssignmentAction(user_id=data.user_id,reason=data.reason,mode="AUTO" if data.mode=="AUTO" else "MANUAL")
                if data.mode=="AUTO": selected=AssignmentAction(reason=data.reason,mode="AUTO")
                result.append({"application_id":row["application_id"],**assign(row["application_id"],selected,user)})
            return {"items":result}
        except HTTPException: raise
        except Exception:
            logger.exception("Could not bulk-assign actor_id=%s",user)
            raise HTTPException(503,"Bulk assignment could not be completed. Retry in a moment.")

    @router.post("/team-members/{member_id}/leave")
    def set_leave(member_id: int, data: LeaveChange, user: int = Depends(actor_dependency)):
        try:
            allowed=scope(user); members=table("identity","team_members"); teams=table("identity","allocation_teams")
            if data.leave_to < data.leave_from: raise HTTPException(422,"Leave end date must be on or after the start date")
            stmt=select(members.c.id,members.c.team_id,members.c.user_id).select_from(members.join(teams,teams.c.id==members.c.team_id)).where(members.c.id==member_id)
            if allowed is not None: stmt=stmt.where(members.c.team_id.in_(allowed))
            with database("identity").begin() as connection:
                row=connection.execute(stmt).first()
                if not row: raise HTTPException(404,"Team member not found in your team")
                connection.execute(members.update().where(members.c.team_id==row.team_id,members.c.user_id==row.user_id,members.c.status=="ACTIVE").values(availability="LEAVE",leave_from=data.leave_from,leave_to=data.leave_to,updated_by=user,updated_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            publish_event(make_event(event_id=str(uuid.uuid4()),actor_id=user,actor_name=f"Employee {user}",actor_role=",".join(sorted(role_codes(user))),occurred_at=datetime.now(timezone.utc).isoformat(),module="identity_org",entity="team_member",entity_id=str(member_id),action="TEAM_MEMBER_LEAVE_RECORDED",new_value={"leave_from":data.leave_from.isoformat(),"leave_to":data.leave_to.isoformat()},reason=data.reason))
            from app.modules.los.services.allocation_service import reconcile_unavailable_assignments
            reconcile_unavailable_assignments()
            return {"status":"LEAVE_RECORDED","reallocated":True}
        except HTTPException: raise
        except Exception:
            logger.exception("Could not update team member availability member_id=%s actor_id=%s",member_id,user)
            raise HTTPException(503,"Availability could not be updated. Retry in a moment.")

    @router.post("/return-to-previous/{application_id}")
    def return_to_previous(application_id: int, data: ReturnStepInput, user: int = Depends(actor_dependency)):
        try:
            actor_roles = role_codes(user)
            is_super_admin = "SUPER_ADMIN" in actor_roles
            summary=table("los","los_summary"); history=table("los","stage_history"); assignments=table("los","allocation_assignments")
            now=datetime.now(timezone.utc).replace(tzinfo=None)
            workflow=table("los","workflow_master")
            cases=table("los","application_details")
            requirements=table("los","loan_requirement")
            products=table("los","product_versions")
            with database("los").connect() as connection:
                workflow_config=connection.execute(select(workflow.c.configuration).where(workflow.c.id==1)).scalar_one_or_none() or {}
                product_code=connection.execute(select(products.c.product_code).select_from(
                    requirements.join(products, requirements.c.product_version_id==products.c.id)
                ).where(requirements.c.application_id==application_id)).scalar_one_or_none()
            product_flow=(workflow_config.get("products") or {}).get(product_code or "",{})
            configured_stages=product_flow.get("stages",workflow_config.get("stages",[]))
            ordered_steps=[(stage.get("label"),step.get("label")) for stage in configured_stages
                for step in stage.get("steps",[]) if stage.get("label") and step.get("label")]
            with database("los").begin() as connection:
                current=connection.execute(return_case_query(summary,cases,application_id)).mappings().one_or_none()
                if not current: raise HTTPException(404,"Application not found")
                from app.modules.los.services import case_data_rework as rework, stage_move
                if stage_move.installed(connection):
                    raise HTTPException(409, "Use Stage Move instead of Return to Earlier Step.")
                if current["status"] in rework.CLOSED:
                    raise HTTPException(409, "This case is closed and cannot be returned.")
                if not is_super_admin:
                    allowed_teams=scope(user)
                    current_assignment=connection.execute(select(assignments.c.team_id).where(
                        assignments.c.application_id==application_id,assignments.c.stage_code==current["stage"],
                        assignments.c.status=="OPEN").order_by(assignments.c.id.desc()).limit(1)).scalar_one_or_none()
                    if current_assignment is None or int(current_assignment) not in allowed_teams:
                        raise HTTPException(403,"Only Super Admin or the manager of the case's current team may return this case")
                previous=connection.execute(select(history).where(history.c.application_id==application_id,
                    ~history.c.remarks.like("[RETURN_TO_STEP] %")).order_by(history.c.id.desc()).limit(1)).mappings().one_or_none()
                old_stage,old_substage,old_status=current["stage"],current["sub_stage"],current["status"]
                previous_target=((previous["from_stage"], previous.get("from_sub_stage") or "")
                    if previous else None)
                try:
                    target_stage,target_substage=resolve_return_target(ordered_steps,old_stage,old_substage,
                        data.target_stage,data.target_sub_stage,previous_target)
                except ValueError as exc:
                    raise HTTPException(422,str(exc)) from exc
                if rework.credit_terms_locked(connection, application_id) and target_stage in {"Application", "Pre-Ops", "Credit", "Pre-Sanction", "Sanction"}:
                    raise HTTPException(409, "Use Request change on the relevant application data tab so existing approvals and signatures are safely retired.")
                values={"stage":target_stage,"sub_stage":target_substage,"status":"In Progress","stage_entered_at":now,"assignee_user_id":current["assignee_user_id"] if target_stage==old_stage else None}
                connection.execute(summary.update().where(summary.c.application_id==application_id).values(**values))
                connection.execute(history.insert().values(application_id=application_id,actor_id=user,
                    from_stage=old_stage,to_stage=values["stage"],from_sub_stage=old_substage,to_sub_stage=values["sub_stage"],
                    from_status=old_status,to_status=values["status"],remarks="[RETURN_TO_STEP] "+data.reason.strip(),elapsed_seconds=max(0,int((now-current["stage_entered_at"]).total_seconds())),created_at=now))
                if target_stage!=old_stage:
                    connection.execute(assignments.update().where(assignments.c.application_id==application_id,
                        assignments.c.stage_code==old_stage,assignments.c.status.in_(("OPEN","UNASSIGNED"))).values(
                        status="CLOSED",released_at=now,remarks=data.reason))
                if (target_stage,target_substage) in ordered_steps:
                    redo_pairs=ordered_steps[ordered_steps.index((target_stage,target_substage))+1:]
                    redo_labels={label for _,label in redo_pairs}
                    for table_name in ("preops_case_state","credit_workflow_state","post_sanction_workflow_state"):
                        state_table=table("los",table_name)
                        state_row=connection.execute(select(state_table).where(
                            state_table.c.application_id==application_id).with_for_update()).mappings().one_or_none()
                        if not state_row:
                            continue
                        steps=dict(state_row.get("step_state") or {})
                        for label in redo_labels:
                            if label in steps and steps[label] not in {"Pending","In Progress"}:
                                steps[label]="Needs Redo"
                        if target_substage in steps:
                            steps[target_substage]="In Progress"
                        if table_name=="preops_case_state":
                            completed = [label for label in (state_row.get("completed_steps") or [])
                                if label != target_substage]
                            connection.execute(state_table.update().where(state_table.c.application_id==application_id).values(
                                step_state=steps,completed_steps=completed,updated_by=user,updated_at=now))
                        else:
                            connection.execute(state_table.update().where(state_table.c.application_id==application_id).values(
                                step_state=steps,updated_at=now))
            publish_event(make_event(event_id=str(uuid.uuid4()),actor_id=user,actor_name=f"Employee {user}",
                actor_role=",".join(sorted(actor_roles)) or "UNKNOWN",branch_id=current["branch_id"],occurred_at=now.isoformat(),module="los",
                entity="application",entity_id=str(application_id),action="CASE_RETURNED_TO_STEP",
                old_value={"stage":old_stage,"step":old_substage},new_value={"stage":values["stage"],"step":values["sub_stage"]},reason=data.reason.strip()))
            assigned_user=None
            if values["stage"] in {"Pre-Ops","Credit","Pre-Sanction","Sanction","Post-Ops","Disbursal","QC"}:
                from app.modules.los.services.allocation_service import allocate_stage_entry
                assigned=allocate_stage_entry(application_id,values["stage"],old_stage,current["branch_id"],entered_at=now,
                    event_key_override=f"return:{application_id}:{now.isoformat()}",prefer_previous_owner=False)
                assigned_user=assigned.get("assigned_user_id")
            recipients={assigned_user} if assigned_user else set()
            if not recipients:
                team_map=allocation_stage_team(values["stage"], branch_id=current["branch_id"])
                if team_map and team_map.get("manager_user_id"):
                    recipients.add(int(team_map["manager_user_id"]))
            for recipient in recipients:
                event_bus.publish(NOTIFICATION_REQUESTED,NOTIFICATION_REQUESTED_VERSION,
                    NotificationRequestedV1(event_id=str(uuid.uuid4()),event_name="CASE_RETURNED_TO_STEP",
                        channel="IN_APP",language="English",recipient=str(recipient),
                        variables={"application_id":str(application_id),"stage":values["stage"],
                            "step":values["sub_stage"],"reason":data.reason.strip()}))
            return {"status":"RETURNED","stage":values["stage"],"step":values["sub_stage"]}
        except HTTPException: raise
        except Exception:
            logger.exception("Could not return application_id=%s to a prior step actor_id=%s",application_id,user)
            raise HTTPException(503,"The case could not be returned. Retry in a moment.")

    return router
