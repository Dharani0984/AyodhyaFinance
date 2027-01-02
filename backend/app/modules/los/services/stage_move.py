"""Stage Move coordinator. All state/event/notification writes share the LOS transaction."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
from app.shared.security import session_secret
import json

from fastapi import HTTPException
from sqlalchemy import inspect, select, MetaData, Table

from app.modules.identity_org.public import (
    active_los_employees, can_view_los_stage, los_role_codes, role_codes, stage_roles, employee_brief,
)
from app.shared.db import database, table
from app.modules.los.services import case_data_rework as rework

TARGETS = ("Pre-Ops", "Credit", "Post-Ops")
CLOSED = rework.CLOSED | {"Paid", "Written Off"}
UNRESOLVED_PAYOUT = {"SUCCESS", "PENDING", "TIMEOUT", "PROCESSING", "UNKNOWN", "INITIATED"}
STAGE_STATUS = {"Application": "Draft", "Pre-Ops": "Submitted", "Credit": "Assigned", "Pre-Sanction": "Recommended",
                "Sanction": "Awaiting Decision", "Post-Ops": "In Progress", "QC": "In Progress", "Disbursal": "In Progress"}
NON_MATERIAL = {"remarks", "comment", "comments", "notes", "internal_remarks", "query_text", "response_text",
                "analyst_remarks", "updated_at", "updated_by", "created_at", "created_by", "reviewed_at", "reviewed_by",
                "provider_ref", "reference_id"}
CONTACT_FIELDS = {"email", "mobile", "phone", "alternate_mobile", "alternate_phone", "communication_preference",
                  "communication_language", "preferred_language", "nominee", "nominee_name", "nominee_relationship",
                  "nominee_dob", "nominee_mobile", "nominee_address"}
# Non-credit changes to contact/nominee fields may affect executed documents.
IDENTITY_FIELDS = {"full_name", "name", "date_of_birth", "dob", "pan", "aadhaar", "aadhaar_last_four", "current_address",
                   "permanent_address", "address", "gender", "customer_id", "customer_number"}
MONEY_FIELDS = rework.TERM_FIELDS | {"gross_salary", "net_salary", "monthly_salary", "gross_monthly_salary",
    "net_monthly_salary", "other_income", "monthly_obligations", "declared_obligations", "existing_emis",
    "foir", "foir_pct", "ltv", "ltv_pct", "score", "bureau_score", "valuation", "market_value"}


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def installed(connection):
    return inspect(connection).has_table("stage_moves")


def active_move(connection, app_id, *, lock=False):
    if not installed(connection):
        return None
    moves = Table("stage_moves", MetaData(), autoload_with=connection)
    q = select(moves).where(moves.c.active_application_id == app_id)
    if lock:
        q = q.with_for_update()
    row = connection.execute(q).mappings().one_or_none()
    return dict(row) if row else None


def open_move(connection, app_id):
    row = active_move(connection, app_id)
    return row if row and row["status"] == "OPEN" else None


def require_no_open_move(connection, app_id):
    if open_move(connection, app_id):
        raise HTTPException(409, "Stage Move is awaiting a reply or cancellation. Complete it before normal workflow actions.")


def case_visible(user, record, connection=None, roles=None):
    if connection is None:
        with database("los").connect() as conn:
            return case_visible(user, record, conn, roles)
    move = active_move(connection, record["id"])
    extra = (move["source_stage"], move["target_stage"]) if move else ()
    roles = los_role_codes(user, record["branch_id"]) if roles is None else roles
    return can_view_los_stage(roles, record["stage"], local_roles=roles, extra_stages=extra)


def require_case_visibility(user, record, connection=None, roles=None):
    if not case_visible(user, record, connection, roles):
        raise HTTPException(403, "This case is outside your LOS stage role.")


def _normalize(value, key=""):
    if isinstance(value, str):
        value = value.strip()
        if value.startswith(("[", "{")):
            try:
                return _normalize(json.loads(value), key)
            except (ValueError, TypeError):
                pass
    if value in (None, ""):
        return None
    if key in MONEY_FIELDS or isinstance(value, (Decimal, float, int)) and not isinstance(value, bool):
        try:
            d = Decimal(str(value))
            if d.is_finite():
                return format(d.normalize(), "f")
        except (InvalidOperation, ValueError):
            pass
    if isinstance(value, dict):
        return {k: _normalize(v, k) for k, v in sorted(value.items()) if k.lower() not in NON_MATERIAL}
    if isinstance(value, list):
        return [_normalize(v, key) for v in value]
    return value


def _hash(value, key):
    # Existing case_data_changes is the authorized detailed data audit.
    # The move stores only digests, not another copy of customer data.
    return hmac.new(session_secret().encode(), json.dumps(_normalize(value, key), sort_keys=True, default=str).encode(), hashlib.sha256).hexdigest()


def _put(snapshot, prefix, values):
    for key, value in (values or {}).items():
        if key.lower() not in NON_MATERIAL and _normalize(value, key) is not None:
            snapshot[f"{prefix}.{key}"] = _hash(value, key)


def _rows(connection, name, app_id):
    if not inspect(connection).has_table(name):
        return []
    t = table("los", name)
    return [dict(row) for row in connection.execute(select(t).where(t.c.application_id == app_id)).mappings()]


def approval_data(connection, app_id):
    """Fingerprint persisted approval inputs, not browser-provided assertions."""
    snapshot = {}
    for row in _rows(connection, "application_sections", app_id):
        if row["section_code"] in rework.DATA_SECTIONS or row["section_code"].startswith("custom_"):
            _put(snapshot, row["section_code"], row.get("payload"))
    for row in _rows(connection, "loan_requirement", app_id):
        _put(snapshot, "loan_requirement", {key: row.get(key) for key in (
            "requested_amount", "tenure_months", "purpose", "product_version_id", "repayment_frequency")})
        _put(snapshot, "product_fields", row.get("product_fields"))
    for row in _rows(connection, "application_documents", app_id):
        if row.get("stage") in {"Application", "Pre-Ops", "Credit", "PSR", "Guarantor"} and row.get("review_status") != "SUPERSEDED":
            _put(snapshot, f"customer_documents.{row['id']}", {key: row.get(key) for key in (
                "category", "file_hash", "sha256", "file_name", "party_reference")})
    heads = _rows(connection, "credit_appraisal_draft_heads", app_id)
    version = heads[0].get("current_version") if heads else None
    for row in _rows(connection, "credit_appraisal_tab_drafts", app_id):
        if row.get("cam_version") == version:
            _put(snapshot, f"cam.{row.get('tab_code')}", row.get("payload") or row.get("values") or {})
    return snapshot


def changed_inputs(before, after):
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def approval_impact(fields):
    """Conservatively classify unknown material product/custom fields as approval inputs."""
    credit, documents, kyc = False, False, False
    for path in fields:
        parts = path.split(".")
        section, field = parts[0], parts[-1]
        if field in CONTACT_FIELDS or section == "communication":
            documents = True
            if field in MONEY_FIELDS:
                credit = True
        else:
            credit = documents = True
            if section in rework.IDENTITY or section in {"customer_documents", "bank_accounts", "bank_details"}:
                kyc = True
    return {"credit": credit, "documents": documents, "kyc": kyc}


def _prior_approvals(connection, app_id):
    decisions = _rows(connection, "credit_decisions", app_id)
    approved = [r for r in decisions if r.get("decision_type") == "FINAL_CREDIT_APPROVAL" and
                r.get("status") == "APPROVED" and r.get("decision") == "APPROVE"]
    credit_state = next(iter(_rows(connection, "credit_workflow_state", app_id)), {})
    preops_state = next(iter(_rows(connection, "preops_case_state", app_id)), {})
    head = next(iter(_rows(connection, "credit_appraisal_draft_heads", app_id)), {})
    credit_reviewed = bool(approved or head.get("status") == "SUBMITTED" or
        any(r.get("status") in {"APPROVED", "PENDING_CHECKER"} for r in decisions))
    state = next(iter(_rows(connection, "post_sanction_workflow_state", app_id)), {})
    sanction = state.get("sanction") or {}
    docs = [r for r in _rows(connection, "application_documents", app_id) if
            str(r.get("category", "")).upper() in {"SANCTION_ORDER", "KFS", "SANCTION_SIGNED_COPY"}
            and r.get("review_status") != "SUPERSEDED"]
    return {"credit_approved": bool(approved), "credit_reviewed": credit_reviewed, "preops_verified": bool(preops_state.get("completed_steps") or preops_state.get("kyc_results")), "credit_version": max((r["version"] for r in approved), default=0),
            "sanction_completed": bool(sanction), "sanction_issued": bool(docs), "sanction_doc_ids": [r["id"] for r in docs]}


def _case_lock(connection, app_id):
    summary = table("los", "los_summary")
    current = connection.execute(select(summary).where(summary.c.application_id == app_id).with_for_update()).mappings().one_or_none()
    if not current:
        raise HTTPException(404, "Case not found")
    if current["status"] in CLOSED:
        raise HTTPException(423, "This case is closed and read-only.")
    state = next(iter(_rows(connection, "post_sanction_workflow_state", app_id)), {})
    if str((state.get("payout") or {}).get("status", "")).upper() in UNRESOLVED_PAYOUT:
        raise HTTPException(409, "Payout has succeeded or is unresolved. Reconcile it before any Stage Move.")
    return dict(current)


def _step(connection, product, stage):
    master = table("los", "workflow_master")
    config = connection.scalar(select(master.c.configuration).where(master.c.id == 1)) or {}
    flow = (config.get("products") or {}).get(product) or config
    for item in flow.get("stages", []):
        if item.get("label") == stage or item.get("code") == stage:
            steps = [s["label"] for s in item.get("steps", []) if s.get("label") and s.get("enabled", True)]
            chosen = item.get("entry_substage")
            if chosen in steps:
                return chosen
            if steps:
                return steps[0]
    raise HTTPException(409, f"{stage} is not enabled for this product. Admin must configure the workflow.")


def _move(connection, app_id, record, current, stage, step, status, user, message, *, owner=None):
    stamp = now()
    summary, history = table("los", "los_summary"), table("los", "stage_history")
    changed_stage = current["stage"] != stage
    connection.execute(summary.update().where(summary.c.application_id == app_id).values(
        stage=stage, sub_stage=step, status=status, stage_entered_at=stamp,
        assignee_user_id=owner))
    connection.execute(history.insert().values(application_id=app_id, actor_id=user,
        from_stage=current["stage"], to_stage=stage, from_sub_stage=current["sub_stage"], to_sub_stage=step,
        from_status=current["status"], to_status=status, remarks=message[:500],
        elapsed_seconds=max(0, int((stamp-current["stage_entered_at"]).total_seconds())) if current.get("stage_entered_at") else 0,
        created_at=stamp))
    # The new movement owns its allocation event. Retire older pending events
    # so a rapid return to the same physical stage cannot allocate twice.
    events = table("los", "allocation_stage_events")
    connection.execute(events.update().where(events.c.application_id == app_id,
        events.c.result == "PENDING").values(result="SUPERSEDED", processed_at=stamp))
    if changed_stage or owner is None:
        assignments = table("los", "allocation_assignments")
        connection.execute(assignments.update().where(assignments.c.application_id == app_id,
            assignments.c.stage_code == current["stage"], assignments.c.status.in_(("OPEN", "UNASSIGNED"))).values(
                status="CLOSED", released_at=stamp, remarks=message[:500]))
        if stage != "Application":
            events = table("los", "allocation_stage_events")
            connection.execute(events.insert().values(event_key=f"stage-move:{app_id}:{stamp.isoformat()}",
                application_id=app_id, stage_code=stage, source_stage=current["stage"], created_at=stamp,
                result="PENDING", details={"branch_id": record["branch_id"]}))
    return stamp


def _event(connection, move, actor, action, message, recipients=()):
    events, notifications = table("los", "stage_move_events"), table("los", "stage_move_notifications")
    stamp = now()
    event_id = connection.execute(events.insert().values(move_id=move["id"], actor_id=actor,
        action=action, message=message, created_at=stamp)).inserted_primary_key[0]
    for recipient in sorted(set(recipients)):
        connection.execute(notifications.insert().values(event_id=event_id, move_id=move["id"],
            application_id=move["application_id"], recipient_id=recipient, message=message[:500], created_at=stamp))


def _recipients(stage, source_owner=None):
    recipients = set(active_los_employees(stage_roles(stage)))
    if source_owner:
        recipients.add(source_owner)
    return recipients


def _notify(connection, move, actor, action, message, stage, source_owner=None):
    recipients = _recipients(stage, source_owner)
    if not recipients:
        admins = active_los_employees({"ADMIN", "SUPER_ADMIN"})
        _event(connection, move, actor, "NO_ELIGIBLE_USER",
               f"No eligible {stage} user. Admin must correct role/team assignment. {message}", admins)
    _event(connection, move, actor, action, message, recipients)


def _locked_record(connection, record, user):
    current = _case_lock(connection, record["id"])
    if (current["stage"], current["sub_stage"], current["status"], current.get("stage_entered_at")) != (
            record["stage"], record["sub_stage"], record["status"], record.get("stage_entered_at")):
        raise HTTPException(409, "Workflow changed. Refresh and try again.")
    require_case_visibility(user, record, connection)
    return current


def can_raise(record, user, roles):
    return (record["status"] not in CLOSED and record.get("stage") != "Application" and
        bool(set(roles) & stage_roles(record["stage"]) or set(roles) & {"SM", "BM"} and record["stage"] == "Application")
        and (record.get("assignee_user_id") == user or record["stage"] == "Application" and record.get("user_id") == user))


def start_move(record, user, target, issues, request_id, expected_stage, expected_step):
    app_id = record["id"]
    with database("los").begin() as connection:
        moves = table("los", "stage_moves")
        prior = connection.execute(select(moves).where(moves.c.application_id == app_id,
            moves.c.request_id == request_id)).mappings().one_or_none()
        if prior:
            if prior["raised_by"] != user or prior["target_stage"] != target or prior["issues"] != issues:
                raise HTTPException(409, "Request ID was already used with different details.")
            return public_move(dict(prior))
        current = _locked_record(connection, record, user)
        if active_move(connection, app_id, lock=True):
            raise HTTPException(409, "One Stage Move is already active. Add issues to that request or complete it first.")
        if (expected_stage, expected_step) != (current["stage"], current["sub_stage"]):
            raise HTTPException(409, "Your screen is stale. Refresh the case.")
        roles = los_role_codes(user, record["branch_id"])
        if not can_raise(record | current, user, roles):
            raise HTTPException(403, "Only the assigned officer for the current stage can move this case.")
        if current["stage"] in rework.ORDER and rework.ORDER.index(target) > rework.ORDER.index(current["stage"]):
            raise HTTPException(409, "Stage Move cannot move a case forward. Complete mandatory current-stage items through the normal workflow.")
        target_step = current["sub_stage"] if target == current["stage"] else _step(connection, record["product_code"], target)
        stamp = now()
        row = dict(application_id=app_id, active_application_id=app_id, request_id=request_id, version=1,
            status="OPEN", source_stage=current["stage"], source_step=current["sub_stage"] or "",
            source_status=current["status"], source_owner_id=current.get("assignee_user_id"),
            target_stage=target, target_step=target_step, raised_by=user, issues=issues,
            baseline=approval_data(connection, app_id), approval_snapshot=_prior_approvals(connection, app_id),
            changed_fields=[], created_at=stamp, updated_at=stamp)
        row["id"] = connection.execute(moves.insert().values(**row)).inserted_primary_key[0]
        _move(connection, app_id, record, current, target, target_step, STAGE_STATUS[target], user,
              "Stage Move opened: " + "; ".join(issues), owner=current.get("assignee_user_id") if target == current["stage"] else None)
        _notify(connection, row, user, "RAISED", f"Stage Move to {target}: {record['application_number']}", target)
        return public_move(row)


def public_move(row):
    return {key: value for key, value in row.items() if key not in {"baseline", "approval_snapshot", "active_application_id", "request_id"}}


def respond(record, user, move_id, version, message, action):
    app_id = record["id"]
    with database("los").begin() as connection:
        current = _locked_record(connection, record, user)
        move = active_move(connection, app_id, lock=True)
        if not move or move["id"] != move_id or move["version"] != version or move["status"] != "OPEN":
            raise HTTPException(409, "Stage Move was already updated. Refresh the case.")
        roles = los_role_codes(user, record["branch_id"])
        if action == "CANCEL":
            if user != move["raised_by"] and not roles & {"ADMIN", "SUPER_ADMIN"}:
                raise HTTPException(403, "Only the raiser or authorized Admin can cancel this Stage Move.")
        elif not roles & stage_roles(move["target_stage"]):
            raise HTTPException(403, "Only a target stage role can reply.")
        if current["stage"] != move["target_stage"] or current["sub_stage"] != move["target_step"]:
            raise HTTPException(409, "Target stage changed. Ask an administrator to review the case.")
        fields = changed_inputs(move["baseline"], approval_data(connection, app_id))
        impact = approval_impact(fields)
        prior = move["approval_snapshot"]
        redo_credit = impact["credit"] and prior.get("credit_reviewed", prior["credit_approved"])
        redo_kyc = impact["kyc"] and prior.get("preops_verified", False)
        redo_sanction = impact["documents"] and (prior["sanction_issued"] or prior.get("sanction_completed", False))
        stamp = now()
        # A cancellation cannot bypass invalidation of changes already persisted.
        if redo_credit or redo_sanction or redo_kyc:
            deps = set()
            archived = {}
            if redo_credit:
                deps |= rework.CREDIT_DEPS
            if redo_sanction:
                deps |= {"fee", "documents", "mandate", "qc"}
            if redo_kyc:
                deps.add("kyc")
                archived["preops"] = rework._reset_preops(connection, app_id, user, stamp, new_evidence=True)
            if redo_credit:
                archived["credit"] = rework._reset_credit(connection, app_id, user, message, stamp)
            archived["post_sanction"] = rework._reset_postops(connection, app_id, deps, user, stamp)
            changes = table("los", "case_data_changes")
            connection.execute(changes.insert().values(application_id=app_id, section_code="stage_move",
                action="STAGE_MOVE_REAPPROVAL", reason=message[:500], actor_id=user, changed_fields=fields,
                old_values={}, new_values={}, dependencies=sorted(deps), superseded_snapshot=rework._json(archived), created_at=stamp))
            if "fee" in deps:
                req, values = rework._row(connection, "loan_requirement", app_id)
                if values:
                    product_fields = dict(values.get("product_fields") or {})
                    for key in rework.FEE_FIELDS:
                        product_fields.pop(key, None)
                    connection.execute(req.update().where(req.c.application_id == app_id).values(product_fields=product_fields))
            stage = "Pre-Ops" if redo_kyc else "Credit" if redo_credit else "Sanction"
            step = _step(connection, record["product_code"], stage)
            _move(connection, app_id, record, current, stage, step, STAGE_STATUS[stage], user,
                  "Stage Move: approval evidence superseded; repeat existing workflow.", owner=None)
            status, active, closed = "REAPPROVAL", app_id, None
            notification_stage = stage
        else:
            _move(connection, app_id, record, current, move["source_stage"], move["source_step"], move["source_status"],
                  user, "Stage Move returned: " + message,
                  owner=move["source_owner_id"] if move["source_stage"] == current["stage"] or move["source_stage"] == "Application" else None)
            status, active, closed = ("CANCELLED" if action == "CANCEL" else "RETURNED"), None, stamp
            notification_stage = move["source_stage"]
        updates = dict(status=status, active_application_id=active, changed_fields=fields,
            reply=message, responded_by=user, version=version+1, updated_at=stamp, closed_at=closed)
        moves = table("los", "stage_moves")
        connection.execute(moves.update().where(moves.c.id == move_id).values(**updates))
        _notify(connection, move, user, action, f"Stage Move {status.lower()}: {record['application_number']}",
                move["source_stage"], move["raised_by"])
        if status == "REAPPROVAL":
            _notify(connection, move, user, "REAPPROVAL_REQUIRED",
                    f"Re-approval required: {record['application_number']}", notification_stage)
        return public_move(move | updates)


def add_issues(record, user, move_id, version, issues):
    with database("los").begin() as connection:
        _locked_record(connection, record, user)
        move = active_move(connection, record["id"], lock=True)
        if not move or move["id"] != move_id or move["version"] != version or move["status"] != "OPEN":
            raise HTTPException(409, "Stage Move was already updated. Refresh the case.")
        if user != move["raised_by"]:
            raise HTTPException(403, "Only the raiser may add issues to this request.")
        combined = list(dict.fromkeys([*move["issues"], *issues]))
        if len(combined) > 20:
            raise HTTPException(422, "Maximum 20 issues per move.")
        updates = dict(issues=combined, version=version+1, updated_at=now())
        t = table("los", "stage_moves")
        connection.execute(t.update().where(t.c.id == move_id).values(**updates))
        _notify(connection, move, user, "ISSUES_ADDED", "Additional Stage Move issues added.", move["target_stage"])
        return public_move(move | updates)


def finish_reapproval(connection, record, actor, to_stage, to_step, status):
    """Called inside normal workflow transition transactions, never bypassing their approval/validation."""
    move = active_move(connection, record["id"], lock=True)
    if not move or move["status"] != "REAPPROVAL":
        return
    stamp = now()
    if status in CLOSED:
        result = "REJECTED" if status in {"Rejected", "Declined"} else "CLOSED"
    elif to_stage in rework.ORDER and move["source_stage"] in rework.ORDER and rework.ORDER.index(to_stage) >= rework.ORDER.index(move["source_stage"]):
        prior = move["approval_snapshot"]
        fresh = _prior_approvals(connection, record["id"])
        if approval_impact(move["changed_fields"])["credit"] and prior["credit_approved"] and fresh["credit_version"] <= prior["credit_version"]:
            return
        if approval_impact(move["changed_fields"])["documents"] and prior["sanction_issued"] and not (set(fresh["sanction_doc_ids"]) - set(prior["sanction_doc_ids"])):
            return
        result = "RETURNED"
    else:
        return
    moves = table("los", "stage_moves")
    connection.execute(moves.update().where(moves.c.id == move["id"]).values(status=result,
        active_application_id=None, version=move["version"]+1, closed_at=stamp, updated_at=stamp))
    _notify(connection, move, actor, result, f"Stage Move {result.lower()}: {record['application_number']}",
            move["source_stage"], move["raised_by"])


def elapsed_visits(created_at, history, stage, status, at):
    """Elapsed wall time; only stage boundaries create visits, same-stage steps do not."""
    events = sorted(history, key=lambda row: (row["created_at"], row.get("id", 0)))
    current = events[0].get("from_stage") or "Application" if events else stage
    start = created_at or (events[0]["created_at"] if events else at)
    visits = []
    for row in events:
        when = max(start, row["created_at"])
        next_stage = row.get("to_stage") or current
        terminal = row.get("to_status") in CLOSED
        if next_stage != current or terminal:
            visits.append({"stage": current, "entered_at": start, "exited_at": when,
                "seconds": max(0, int((when-start).total_seconds())), "open": False})
            start, current = when, next_stage
            if terminal:
                break
    else:
        if status not in CLOSED:
            visits.append({"stage": current or stage, "entered_at": start, "exited_at": None,
                           "seconds": max(0, int((at-start).total_seconds())), "open": True})
        elif events and (not visits or visits[-1]["exited_at"] != events[-1]["created_at"]):
            end = max(start, events[-1]["created_at"])
            visits.append({"stage": current, "entered_at": start, "exited_at": end,
                           "seconds": max(0, int((end-start).total_seconds())), "open": False})
    totals = {}
    for visit in visits:
        totals[visit["stage"]] = totals.get(visit["stage"], 0) + visit["seconds"]
    return {"visits": visits, "stage_totals": totals, "total_seconds": sum(totals.values())}
