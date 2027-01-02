"""Case-level query states and the lock shared with workflow advancement."""
from fastapi import HTTPException
from sqlalchemy import func, select


BLOCKING_QUERY_STATES = ("OPEN", "RESPONDED", "REOPENED")


def _blocking_filters(queries, application_id):
    return (
        queries.c.application_id == application_id,
        queries.c.status.in_(BLOCKING_QUERY_STATES),
    )


def count_blocking_queries(connection, queries, application_id):
    return connection.scalar(select(func.count()).select_from(queries).where(
        *_blocking_filters(queries, application_id),
    )) or 0


def lock_query_case(connection, summary, application_id):
    case = connection.execute(select(summary.c.status, summary.c.stage,
        summary.c.sub_stage, summary.c.stage_entered_at, summary.c.assignee_user_id).where(
        summary.c.application_id == application_id).with_for_update()).mappings().one_or_none()
    if not case:
        raise HTTPException(404, "Application workflow not found")
    if case["status"] in {"Completed", "Rejected", "Cancelled", "Declined", "Disbursed"}:
        raise HTTPException(423, "This case is closed and read-only")
    return case


def require_no_blocking_queries(connection, queries, application_id):
    from app.modules.los.services.stage_move import require_no_open_move
    require_no_open_move(connection, application_id)
    # Call with the parent case locked. A MySQL locking read sees current rows
    # even after a consistent read in this REPEATABLE READ transaction.
    query = select(queries.c.id).where(
        *_blocking_filters(queries, application_id),
    ).limit(1).with_for_update()
    if connection.scalar(query) is not None:
        raise HTTPException(409, "Clear all outstanding case queries in the Query tab before continuing.")


# Older generic CREDIT queries are routed to the Credit operations team.
# Explicit role targets remain exact, so analyst-only queries cannot be answered by a manager.
CREDIT_QUERY_ROLES = {"CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER"}


def query_target_roles(assigned_role):
    return CREDIT_QUERY_ROLES if assigned_role == "CREDIT" else {assigned_role}


DOWNSTREAM_QUERY_STAGES = {"Credit", "Pre-Sanction", "Sanction", "Post-Ops", "QC", "Disbursal"}


def query_permissions(query, user_id, roles, stage, case_status):
    """Use branch-scoped roles; retain the old Sales/Pre-Ops path for early cases."""
    status = query["status"]
    if case_status in {"Completed", "Rejected", "Cancelled", "Declined", "Disbursed"}:
        return dict(respond=False, clear=False, reopen=False)
    admin = bool({"ADMIN", "SUPER_ADMIN"} & roles)
    may_respond = bool(query_target_roles(query.get("assigned_role")) & set(roles)) or "SUPER_ADMIN" in roles
    owns_query = query.get("raised_by") == user_id
    if stage not in DOWNSTREAM_QUERY_STAGES:
        may_respond = may_respond or bool({"SM", "BM"} & roles)
        may_review = admin or "PREOPS" in roles
    else:
        may_review = admin or owns_query
    return dict(
        respond=may_respond and status in {"OPEN", "REOPENED"},
        clear=may_review and status == "RESPONDED",
        reopen=may_review and status in {"RESPONDED", "CLEARED"},
    )


def query_tat_rows(connection, queries, application_ids):
    if not application_ids or "tat_paused_at" not in queries.c:
        return {}
    required = [queries.c.application_id, queries.c.status, queries.c.tat_paused_at]
    columns = required + ([queries.c.tat_pause_windows] if "tat_pause_windows" in queries.c else [])
    results = {}
    for row in connection.execute(select(*columns).where(
        queries.c.application_id.in_(application_ids)
    )).mappings():
        results.setdefault(row["application_id"], []).append(row)
    return results


def _window_timestamp(value):
    from datetime import datetime, timezone

    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp.astimezone(timezone.utc).replace(tzinfo=None) if stamp.tzinfo else stamp


def query_adjusted_tat(base_due, entered_at, now, query_rows, working_between, add_working):
    """Project the step deadline without accumulating overlapping query windows."""
    windows = []
    for row in query_rows:
        for bounds in row.get("tat_pause_windows") or []:
            if not isinstance(bounds, list) or len(bounds) != 2:
                continue
            start, end = map(_window_timestamp, bounds)
            if start and end and entered_at and end > entered_at and end > start and start <= now:
                windows.append((max(start, entered_at), min(now, end), False))
        active = row.get("tat_paused_at")
        if active and entered_at and active <= now and row["status"] in BLOCKING_QUERY_STATES:
            windows.append((max(active, entered_at), now, True))
    merged = []
    for start, end, active in sorted(windows):
        if merged and start <= merged[-1][1]:
            prior_start, prior_end, prior_active = merged[-1]
            merged[-1] = (prior_start, max(prior_end, end), active or prior_active)
        else:
            merged.append((start, end, active))
    due = base_due
    for start, end, active in merged:
        if due is not None and due <= start:
            break  # A query never undoes an existing TAT breach.
        if active:
            return {"tat_due_at": None, "tat_paused_by_query": True, "tat_breached": False}
        if due is not None:
            remaining = working_between(start, due)
            due = add_working(end, remaining)
    return {"tat_due_at": due, "tat_paused_by_query": False, "tat_breached": bool(due and now > due)}
