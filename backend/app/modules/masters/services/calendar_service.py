"""Working-day and working-hour helpers exposed by the masters public API."""
from datetime import date, datetime, time, timedelta

from sqlalchemy import or_, select

from app.shared.db import database, table


def _branch_state_ids(connection, branch_id):
    mapping = table("masters", "branch_serviceability")
    pincodes = table("masters", "pincodes")
    cities = table("masters", "cities")
    query = select(cities.c.state_id).select_from(
        mapping.join(pincodes, mapping.c.pincode_id == pincodes.c.id).join(cities, pincodes.c.city_id == cities.c.id)
    ).where(mapping.c.branch_id == branch_id, mapping.c.deleted_at.is_(None), mapping.c.status == "ACTIVE",
            pincodes.c.deleted_at.is_(None), cities.c.deleted_at.is_(None))
    return set(connection.execute(query).scalars().all())


def _matches_scope(row, branch_id, state_ids):
    if row["scope"] == "NATIONAL":
        return True
    if row["scope"] == "BRANCH":
        return row["branch_id"] == branch_id
    return row["scope"] == "STATE" and row["state_id"] in state_ids


def _calendar_rows(connection, table_name, day, branch_id):
    target = table("masters", table_name)
    state_ids = _branch_state_ids(connection, branch_id)
    query = select(target).where(target.c.deleted_at.is_(None), target.c.status == "ACTIVE")
    if "needs_review" in target.c:
        query = query.where(target.c.needs_review.is_(False))
    if "effective_from" in target.c:
        query = query.where(or_(target.c.effective_from.is_(None), target.c.effective_from <= day))
        query = query.where(or_(target.c.effective_to.is_(None), target.c.effective_to >= day))
    return [row for row in connection.execute(query).mappings().all() if _matches_scope(row, branch_id, state_ids)]


def is_working_day(day: date, branch_id: int) -> bool:
    if isinstance(day, datetime):
        day = day.date()
    with database("masters").connect() as connection:
        holidays = _calendar_rows(connection, "holidays", day, branch_id)
        if any(row["holiday_date"] == day for row in holidays):
            return False
        weekly_offs = _calendar_rows(connection, "weekly_offs", day, branch_id)
        week_of_month = (day.day - 1) // 7 + 1
        return not any(row["weekday"] == day.weekday() and
                       (row["week_of_month"] is None or row["week_of_month"] == week_of_month)
                       for row in weekly_offs)


def _working_window(connection, day, branch_id):
    rows = _calendar_rows(connection, "working_hours", day, branch_id)
    if not rows:
        raise RuntimeError("Working hours are not configured for this branch/date")
    priority = {"NATIONAL": 0, "STATE": 1, "BRANCH": 2}
    row = max(rows, key=lambda item: priority[item["scope"]])
    return row["opens_at"], row["closes_at"]


def add_working_hours(start: datetime, hours: float, branch_id: int) -> datetime:
    if hours < 0:
        raise ValueError("hours must be non-negative")
    current = start
    remaining = float(hours)
    while remaining > 0:
        day = current.date()
        if not is_working_day(day, branch_id):
            current = datetime.combine(day + timedelta(days=1), time.min, tzinfo=current.tzinfo)
            continue
        with database("masters").connect() as connection:
            opens_at, closes_at = _working_window(connection, day, branch_id)
        opens = datetime.combine(day, opens_at, tzinfo=current.tzinfo)
        closes = datetime.combine(day, closes_at, tzinfo=current.tzinfo)
        cursor = max(current, opens)
        if cursor >= closes:
            current = datetime.combine(day + timedelta(days=1), time.min, tzinfo=current.tzinfo)
            continue
        available = (closes - cursor).total_seconds() / 3600
        if remaining <= available:
            return cursor + timedelta(hours=remaining)
        remaining -= available
        current = datetime.combine(day + timedelta(days=1), time.min, tzinfo=current.tzinfo)
    return current


def working_hours_between(start, end, branch_id):
    """Intersect the interval with each open branch day using the same calendar as due dates."""
    hours = 0.0
    day = start.date()
    with database("masters").connect() as connection:
        while day <= end.date():
            if is_working_day(day, branch_id):
                opening, closing = _working_window(connection, day, branch_id)
                left = max(start, datetime.combine(day, opening, tzinfo=start.tzinfo))
                right = min(end, datetime.combine(day, closing, tzinfo=end.tzinfo))
                hours += max(0, (right - left).total_seconds()) / 3600
            day += timedelta(days=1)
    return hours
