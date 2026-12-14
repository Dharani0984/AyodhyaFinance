"""Read-only Super Admin allocation overview."""
import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from app.shared.db import database, table
from app.modules.identity_org.public import role_codes

logger = logging.getLogger("ayodhya.allocation.api")


def create_allocation_router(actor_dependency):
    router = APIRouter(prefix="/api/los/allocation", tags=["Allocation"])

    @router.get("/overview")
    def overview(user: int = Depends(actor_dependency)):
        if "SUPER_ADMIN" not in role_codes(user):
            raise HTTPException(403, "Allocation overview is available to Super Admin only")
        assignments, teams = table("los", "allocation_assignments"), table("identity", "allocation_teams")
        users, summary, cases, alerts = (table("identity", "users"), table("los", "los_summary"),
            table("los", "application_details"), table("los", "allocation_alerts"))
        try:
            from app.modules.los.services.allocation_service import reconcile_unavailable_assignments
            reconcile_unavailable_assignments()
            with database("los").connect() as los_conn, database("identity").connect() as identity_conn:
                case_rows = los_conn.execute(select(cases.c.application_number, summary.c.stage,
                    summary.c.status, summary.c.application_id, assignments.c.assigned_user_id,
                    assignments.c.team_id, assignments.c.status.label("assignment_status"),
                    assignments.c.assigned_at).select_from(cases.join(summary,
                    summary.c.application_id == cases.c.id).outerjoin(assignments,
                    assignments.c.id == select(assignments.c.id).where(
                        assignments.c.application_id == cases.c.id,
                        assignments.c.stage_code == summary.c.stage,
                        assignments.c.status.in_(("OPEN", "UNASSIGNED"))
                    ).order_by(assignments.c.id.desc()).limit(1).scalar_subquery())).order_by(
                        summary.c.stage, cases.c.application_number)).mappings().all()
                team_rows = identity_conn.execute(select(teams.c.id, teams.c.team_code, teams.c.name)).all()
                team_by_id = {int(row.id): {"team_code": row.team_code, "team_name": row.name} for row in team_rows}
                user_rows = identity_conn.execute(select(users.c.id, users.c.employee_code, users.c.full_name)
                    .where(users.c.status == "active")).all()
                user_by_id = {int(row.id): {"employee_code": row.employee_code, "user_name": row.full_name} for row in user_rows}
                workload_rows = los_conn.execute(select(assignments.c.assigned_user_id,
                    assignments.c.stage_code, func.count(assignments.c.id).label("count")).where(
                    assignments.c.status == "OPEN", assignments.c.assigned_user_id.is_not(None)
                ).group_by(assignments.c.assigned_user_id, assignments.c.stage_code)).all()
                open_alerts = los_conn.execute(select(alerts.c.id, alerts.c.application_id,
                    alerts.c.stage_code, alerts.c.alert_type, alerts.c.message, alerts.c.created_at,
                    alerts.c.team_id).where(alerts.c.resolved_at.is_(None)).order_by(alerts.c.created_at.desc())).mappings().all()
            from app.modules.identity_org.public import allocation_stage_weights
            weights = allocation_stage_weights()
            workload = {}
            for row in workload_rows:
                user_id = int(row.assigned_user_id)
                workload[user_id] = workload.get(user_id, 0) + int(row.count) * float(weights.get(row.stage_code, 1))
            cases_out = []
            for row in case_rows:
                team = team_by_id.get(int(row["team_id"]), {}) if row["team_id"] is not None else {}
                assigned = user_by_id.get(int(row["assigned_user_id"]), {}) if row["assigned_user_id"] is not None else {}
                cases_out.append({"application_number": row["application_number"], "application_id": row["application_id"],
                    "stage": row["stage"], "case_status": row["status"], "team_code": team.get("team_code"),
                    "team_name": team.get("team_name"), "assigned_user_id": row["assigned_user_id"],
                    "assigned_user": assigned.get("user_name"), "employee_code": assigned.get("employee_code"),
                    "assignment_status": row["assignment_status"] or "UNASSIGNED", "assigned_at": row["assigned_at"]})
            return {"cases": cases_out,
                "workload": [{"user_id": item["id"], "employee_code": item["employee_code"],
                    "name": item["full_name"], "weighted_open_cases": workload.get(int(item["id"]), 0)}
                    for item in user_rows],
                "alerts": [{**dict(row), "team": team_by_id.get(int(row["team_id"]), {}).get("team_name")}
                    for row in open_alerts]}
        except HTTPException:
            raise
        except Exception:
            logger.exception("Could not load allocation overview for actor_id=%s", user)
            raise HTTPException(503, "Allocation overview could not be loaded. Try again.")

    return router
