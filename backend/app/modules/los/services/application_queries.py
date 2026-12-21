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
    if case["status"] in {"Completed", "Rejected", "Cancelled", "Declined"}:
        raise HTTPException(423, "This case is closed and read-only")
    return case


def require_no_blocking_queries(connection, queries, application_id):
    # Call with the parent case locked. A MySQL locking read sees current rows
    # even after a consistent read in this REPEATABLE READ transaction.
    query = select(queries.c.id).where(
        *_blocking_filters(queries, application_id),
    ).limit(1).with_for_update()
    if connection.scalar(query) is not None:
        raise HTTPException(409, "Clear all outstanding case queries in the Query tab before continuing.")
