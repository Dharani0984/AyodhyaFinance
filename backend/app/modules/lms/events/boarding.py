"""Consume the existing durable LOS payout intent and reconcile missed deliveries."""
import logging
from threading import Lock

from app.modules.los.public import boarding_candidates
from app.modules.lms.repositories.boarding import insert_snapshot, record_issue
from app.modules.lms.services.boarding import BoardingBlocked, test_data_allowed, verified_snapshot
from app.shared.events.bus import event_bus
from app.shared.events.contracts import LOAN_READY_FOR_BOARDING, LOAN_READY_FOR_BOARDING_VERSION

logger = logging.getLogger(__name__)
_cursor = 0
_reconcile_lock = Lock()


def process_candidate(source, expected_ready=None):
    payout = source.get("payout") or {}
    if not test_data_allowed() or payout.get("status") != "SUCCESS":
        return "SKIPPED"
    try:
        snapshot = verified_snapshot(source, expected_ready)
        return insert_snapshot(snapshot)
    except BoardingBlocked as exc:
        record_issue(source, str(exc))
        return "BLOCKED"
    except (TypeError, KeyError, AttributeError, ValueError, OverflowError):
        record_issue(source, "Stored payout evidence is incomplete or invalid; review the LOS payout.")
        return "BLOCKED"


def handle_ready(event):
    # A bus payload is not sufficient evidence: read only committed LOS state.
    rows = boarding_candidates(application_id=event.application_id, limit=1)
    if not rows:
        raise BoardingBlocked("Committed completed payout was not found.")
    return process_candidate(rows[0], event)


def subscribe_boarding_consumer():
    event_bus.subscribe(LOAN_READY_FOR_BOARDING, LOAN_READY_FOR_BOARDING_VERSION, handle_ready)


def reconcile_boarding_batch(batch_size=100):
    """A bounded keyset sweep covers pre-subscription and lost deliveries.

    Runs locally/UAT only; does not alter LOS or repeat a payment. Multi-worker
    inserts remain serialized by the LMS database unique constraints.
    """
    global _cursor
    if not test_data_allowed():
        return {}
    if not _reconcile_lock.acquire(blocking=False):
        return {}
    try:
        rows = boarding_candidates(after_id=_cursor, limit=batch_size)
        totals = {}
        for row in rows:
            try:
                status = process_candidate(row)
            except Exception as exc:
                # Do not log SQL parameters or raw customer/payout payloads.
                logger.warning("LMS boarding retry failed: application_id=%s error_type=%s",
                               row["application_id"], type(exc).__name__)
                status = "RETRY"
            totals[status] = totals.get(status, 0) + 1
        _cursor = rows[-1]["application_id"] if len(rows) == batch_size else 0
        return totals
    finally:
        _reconcile_lock.release()
