"""LMS-owned persistence; database uniqueness is the final concurrent guard."""
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.shared.db import database, table
from app.modules.lms.services.boarding import BoardingBlocked, test_data_allowed


def accounts():
    return table("lms", "lms_loan_accounts")


def issues():
    return table("lms", "lms_boarding_issues")


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def insert_snapshot(snapshot):
    """One insert or an exact replay. Never change an existing loan snapshot."""
    target = accounts()
    try:
        with database("lms").begin() as conn:
            conn.execute(target.insert().values(**snapshot, boarded_at=now()))
            conn.execute(issues().update().where(issues().c.application_id == snapshot["application_id"],
                         issues().c.resolved_at.is_(None)).values(resolved_at=now()))
        return "BOARDED"
    except IntegrityError:
        # A concurrent writer may have committed first. A new transaction sees
        # the winning row even under MySQL repeatable-read isolation.
        with database("lms").begin() as conn:
            existing = conn.execute(select(target.c.source_hash).where(
                target.c.application_id == snapshot["application_id"])).scalar_one_or_none()
            if existing == snapshot["source_hash"]:
                conn.execute(issues().update().where(issues().c.application_id == snapshot["application_id"],
                             issues().c.resolved_at.is_(None)).values(resolved_at=now()))
                return "REPLAYED"
        raise BoardingBlocked("Loan identity or payout event conflicts with an existing LMS account; original account retained.") from None


def record_issue(source, reason):
    """Retain one diagnostic row per application; do not mutate booked loans."""
    target = issues()
    stamp = now()
    values = {"reason": reason, "last_seen_at": stamp, "resolved_at": None}
    identity = {"application_id": source["application_id"], "application_number": source["application_number"],
                "branch_id": source["branch_id"], "simulated": True}
    try:
        with database("lms").begin() as conn:
            changed = conn.execute(target.update().where(target.c.application_id == identity["application_id"]).values(**values))
            if not changed.rowcount:
                conn.execute(target.insert().values(**identity, **values, first_seen_at=stamp))
    except IntegrityError:
        with database("lms").begin() as conn:
            conn.execute(target.update().where(target.c.application_id == identity["application_id"]).values(**values))


def scope(target, branches):
    conditions = [target.c.branch_id.in_(branches)]
    if not test_data_allowed():
        conditions.append(target.c.simulated.is_(False))
    return conditions


def serialize(row):
    return {key: str(value) if isinstance(value, Decimal) else value.isoformat() if isinstance(value, datetime) else value
            for key, value in row.items()}


LIST_FIELDS = ("application_id", "application_number", "loan_number", "customer_number", "branch_id",
               "borrower_name", "gross_principal", "net_disbursal", "disbursement_date",
               "product_code", "sub_product_code", "simulated", "boarded_at")


def list_accounts(branches, search="", page=1, page_size=25, mode="ALL"):
    target = accounts()
    criteria = scope(target, branches)
    if mode != "ALL":
        criteria.append(target.c.simulated.is_(mode == "TEST"))
    if search:
        criteria.append(or_(*(target.c[name].icontains(search, autoescape=True)
                              for name in ("loan_number", "application_number", "customer_number", "borrower_name"))))
    with database("lms").connect() as conn:
        total = conn.scalar(select(func.count()).select_from(target).where(*criteria))
        rows = conn.execute(select(*(target.c[name] for name in LIST_FIELDS)).where(*criteria)
                           .order_by(target.c.application_id.desc()).offset((page - 1) * page_size).limit(page_size)).mappings()
        return {"items": [serialize(row) for row in rows], "total": total, "page": page, "page_size": page_size}


def get_account(branches, application_id):
    target = accounts()
    names = LIST_FIELDS + ("annual_interest_rate", "tenure_months", "utr", "parties", "mandate",
                           "total_gst", "repayment_schedule")
    with database("lms").connect() as conn:
        row = conn.execute(select(*(target.c[name] for name in names)).where(
            *scope(target, branches), target.c.application_id == application_id)).mappings().one_or_none()
        if not row:
            return None
        result = serialize(row)
        result["mandate"] = {key: (result.get("mandate") or {}).get(key) for key in ("status", "mode", "fallback")}
        return result


def list_issues(branches, page=1, page_size=25):
    target = issues()
    criteria = scope(target, branches) + [target.c.resolved_at.is_(None)]
    with database("lms").connect() as conn:
        total = conn.scalar(select(func.count()).select_from(target).where(*criteria))
        rows = conn.execute(select(target.c.application_id, target.c.application_number, target.c.branch_id,
                                   target.c.reason, target.c.last_seen_at).where(*criteria)
                           .order_by(target.c.application_id.desc()).offset((page - 1) * page_size).limit(page_size)).mappings()
        return {"items": [serialize(row) for row in rows], "total": total, "page": page, "page_size": page_size}


def summary(branches):
    target, issue = accounts(), issues()
    with database("lms").connect() as conn:
        counts = dict(conn.execute(select(target.c.simulated, func.count()).where(
            *scope(target, branches)).group_by(target.c.simulated)).all())
        blocked = conn.scalar(select(func.count()).select_from(issue).where(
            *scope(issue, branches), issue.c.resolved_at.is_(None)))
    return {"live_accounts": counts.get(False, 0), "test_accounts": counts.get(True, 0), "boarding_issues": blocked}
