"""Case data correction policy and transactional invalidation of current evidence."""
from datetime import datetime, timezone
import json

from fastapi import HTTPException
from sqlalchemy import inspect, select

from app.shared.db import database, table

DATA_SECTIONS = {
    "borrower": "Borrower", "co_applicants_guarantors": "Co-applicants and guarantors",
    "guarantor": "Guarantor", "co_borrower": "Co-applicant",
    "employment_income": "Employment and income", "financial": "Financial",
    "loan_details": "Loan details", "product_details": "Product details",
    "bank_accounts": "Bank accounts", "bank_details": "Bank details",
    "bank_summary": "Bank summary", "bureau": "Bureau",
    "communication": "Nominee and communication", "references": "References",
    "psr": "Field visit", "psr_business": "Business visit", "psr_residence": "Residence visit",
    "psr_address": "Address visit",
}
REQUEST_SECTIONS = {**DATA_SECTIONS, "customer_documents": "Documents"}
CREDIT_ROLES = {"CREDIT", "CREDIT_ANALYST", "CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"}
STAGE_ROLES = {"Credit": CREDIT_ROLES, "Application": {"SM", "BM"}, "Pre-Ops": {"PREOPS", "OPS"},
               "Post-Ops": {"POSTOPS"}}
DIRECT_CORRECTION_ROLES = {"Pre-Sanction": {"PRESANCTION"}, "Sanction": {"SANCTION"},
                           "Post-Ops": {"POSTOPS"}, "QC": {"QC"}, "Disbursal": {"DISBURSEMENT"}}
CLOSED = {"Completed", "Disbursed", "Paid", "Rejected", "Cancelled", "Declined", "Lapsed", "Expired"}
ORDER = ("Application", "Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "QC", "Disbursal")
LABELS = {"kyc": "KYC and screening", "cam": "CAM and eligibility", "credit": "Credit approval",
          "fee": "Sanction and fee breakup", "documents": "Agreement and insurance documents / signatures",
          "mandate": "eNACH mandate", "qc": "QC and pre-disbursement clearance"}
TERM_FIELDS = {"requested_amount", "amount", "sanctioned_amount", "tenure_months", "approved_tenure_months",
               "sanctioned_tenure_months", "annual_interest_rate", "annual_rate_pct", "interest_rate",
               "rate", "fees", "roi", "interest_rate_pct", "loan_amount", "tenure", "fee_breakup", "fee_actuals", "selected_fee_options", "repayment_frequency",
               "sanction_fee_breakup", "sanction_fee_breakup_locked_at", "sanction_fee_breakup_kfs_reissue_required"}
FEE_FIELDS = ("sanctioned_amount", "annual_interest_rate", "sanctioned_tenure_months", "sanction_fee_breakup",
              "sanction_fee_breakup_locked_at", "sanction_fee_breakup_kfs_reissue_required")
CREDIT_DEPS = {"cam", "credit", "fee", "documents", "mandate", "qc"}
IDENTITY = {"borrower", "co_applicants_guarantors", "guarantor", "co_borrower"}
BANK = {"bank_accounts", "bank_details"}


def edit_stages(configuration):
    configured = (configuration or {}).get("application_data_edit_stages", list(STAGE_ROLES))
    if not isinstance(configured, list):
        return set()
    # Configuration can restrict editable stages, never add writes after final approval.
    return set(configured).intersection(STAGE_ROLES)


def edit_access(code, record, roles, actor):
    if record.get("status") in CLOSED:
        return False, "This case is closed and read-only."
    stage = record.get("stage")
    if code not in DATA_SECTIONS:
        return False, "This is workflow evidence, not editable application data."
    if stage not in edit_stages(record.get("configuration") or record.get("product_configuration")):
        return False, "Application data is read-only at this stage. Request a change."
    if not set(roles).intersection(STAGE_ROLES[stage]):
        return False, "Only the authorized officer for the current stage may edit application data."
    if stage == "Credit" and record.get("credit_terms_locked") and not record.get("stage_move_open"):
        return False, "Application data is locked after Credit approval. Request a change."
    if record.get("stage_move_open") and record.get("assignee_user_id") != actor:
        return False, "The current assigned officer must edit this case."
    if (stage != "Credit" or record.get("stage_move_open")) and record.get("assignee_user_id") and int(record["assignee_user_id"]) != int(actor):
        # Branch Managers may edit their sourcing officer's Application draft, as before.
        if stage != "Application" or "BM" not in roles:
            return False, "The current assigned officer must edit this case."
    if code == "loan_details" and record.get("credit_terms_locked") and not record.get("stage_move_open"):
        return False, "Loan terms are locked after Credit approval. Request a Credit reappraisal."
    return True, ""


def direct_correction_access(code, record, roles, actor):
    if code not in REQUEST_SECTIONS or record.get("status") in CLOSED:
        return False, "This section or case is read-only."
    allowed = DIRECT_CORRECTION_ROLES.get(record.get("stage"), set())
    if not allowed.intersection(roles) or record.get("assignee_user_id") != actor:
        return False, "Only the current assigned stage officer can make an OTP-verified correction."
    return True, ""


def changed_fields(before, after):
    def normalized(value):
        # Browser numeric entries often arrive as strings; avoid false dirty flags.
        if value is None or value == "":
            return None
        if isinstance(value, (float, int)) and not isinstance(value, bool):
            return str(value)
        return value
    return sorted(key for key in after if normalized(before.get(key)) != normalized(after[key]))


def dependencies(code, fields):
    if not fields:
        return []
    if code in IDENTITY or code == "customer_documents":
        out = CREDIT_DEPS | {"kyc"}
    elif code in BANK:
        out = CREDIT_DEPS
    elif code == "communication":
        out = {"fee", "documents", "mandate", "qc"}
    else:
        out = set(CREDIT_DEPS)
    if set(fields).intersection(TERM_FIELDS):
        out |= CREDIT_DEPS
    return [key for key in LABELS if key in out]


def _json(value):
    return json.loads(json.dumps(value, default=str))


def _row(connection, name, app_id):
    target = table("los", name)
    row = connection.execute(select(target).where(target.c.application_id == app_id)
        .with_for_update()).mappings().one_or_none()
    return target, dict(row) if row else {}


def lock_case(connection, app_id, expected_stage=None):
    _, current = _row(connection, "los_summary", app_id)
    if not current:
        raise HTTPException(404, "Application not found.")
    if current["status"] in CLOSED:
        raise HTTPException(409, "This case is closed and read-only.")
    if expected_stage is not None and current["stage"] != expected_stage:
        raise HTTPException(409, "The case moved to another stage. Refresh before saving.")
    return current


def credit_terms_locked(connection, app_id):
    decisions = table("los", "credit_decisions")
    return connection.execute(select(decisions.c.id).where(
        decisions.c.application_id == app_id, decisions.c.decision_type == "FINAL_CREDIT_APPROVAL",
        decisions.c.decision == "APPROVE", decisions.c.status.in_(("APPROVED", "SUPERSEDED"))).limit(1)).first() is not None


def _stamp():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _reset_credit(connection, app_id, actor, reason, stamp):
    state, prior = _row(connection, "credit_workflow_state", app_id)
    if prior:
        steps = dict(prior.get("step_state") or {})
        for label in ("CAM (Credit Appraisal Memo)", "Deviations", "Recommendation", "Credit Approval", "Conditions Review"):
            if label in steps:
                steps[label] = "Needs Redo"
        connection.execute(state.update().where(state.c.application_id == app_id).values(
            step_state=steps, decision_locked_at=None, updated_at=stamp))
    heads, head = _row(connection, "credit_appraisal_draft_heads", app_id)
    if head:
        connection.execute(heads.update().where(heads.c.application_id == app_id).values(
            current_version=head["current_version"] + 1, status="DRAFT", reopen_reason=reason,
            updated_by=actor, updated_at=stamp))
    # Preserve all decisions, CAM PDFs, conditions and approval chain rows; retire current authority.
    for name, statuses in (("credit_decisions", ("APPROVED", "PENDING", "PENDING_CHECKER")),
                           ("credit_approval_chain", ("PENDING", "APPROVED", "SKIPPED")),
                           ("credit_conditions", ("OPEN", "SATISFIED")),
                           ("credit_deviations", ("APPROVED", "PENDING"))):
        target = table("los", name)
        connection.execute(target.update().where(target.c.application_id == app_id,
            target.c.status.in_(statuses)).values(status="SUPERSEDED"))
    return prior


def _reset_preops(connection, app_id, actor, stamp, *, new_evidence=False):
    target, prior = _row(connection, "preops_case_state", app_id)
    if prior:
        steps = dict(prior.get("step_state") or {})
        labels = ["KYC Verification", "Screening (dedupe, bureau, CERSAI)", "Query Clearance"]
        if new_evidence:
            labels.append("Document Scrutiny")
        for label in labels:
            if label in steps:
                steps[label] = "Needs Redo"
        connection.execute(target.update().where(target.c.application_id == app_id).values(
            kyc_results={}, kyc_consent={}, screening={},
            completed_steps=[label for label in prior.get("completed_steps") or [] if label == "Document Scrutiny" and not new_evidence],
            step_state=steps, updated_by=actor, updated_at=stamp))
    return prior


def _reset_postops(connection, app_id, deps, actor, stamp):
    target, prior = _row(connection, "post_sanction_workflow_state", app_id)
    if (prior.get("payout") or {}).get("status") in {"SUCCESS", "PENDING", "TIMEOUT", "PROCESSING", "UNKNOWN", "INITIATED"}:
        raise HTTPException(409, "A completed or unresolved payout cannot be edited. Reconcile it first.")
    if not prior:
        return prior
    clear = {"qc", "bank_verification", "disbursement_request", "disbursement_approval",
             "payout_idempotency_key", "qc_maker_id"}
    labels = {"QC Checklist", "QC Approval", "Bank Verification", "Disbursement Request",
              "Disbursement Approval", "Payout (UTR)", "Pre-disbursement Clearance"}
    if "documents" in deps:
        clear |= {"agreement", "esign", "postops_maker_id"}
        labels |= {"Agreement Generation", "Agreement Verification", "eSign"}
    if "mandate" in deps:
        clear |= {"enach", "fallback_payment"}
        labels.add("eNACH Mandate")
    if "fee" in deps:
        clear |= {"sanction", "fee_breakup"}
        labels |= {"Sanction Decision", "Sanction Order + KFS", "Customer Acceptance"}
        approvals = table("los", "post_sanction_approvals")
        connection.execute(approvals.update().where(approvals.c.application_id == app_id,
            approvals.c.status.in_(("APPROVED", "PENDING"))).values(status="SUPERSEDED"))
    values = {key: None for key in clear if key in target.c}
    if "fee" in deps:
        values["conditions"] = []
    steps = {**(prior.get("step_state") or {})}
    for label in labels.intersection(steps):
        steps[label] = "Needs Redo"
    if "documents" in deps:
        docs = table("los", "application_documents")
        # Do not touch original/customer uploads or file hashes. Only retire generated evidence.
        categories = {"AGREEMENT", "AGREEMENT_SIGNED", "AGREEMENT_MOCK_SIGNED", "SIGNED_AGREEMENT", "INSURANCE"}
        if "fee" in deps:
            categories |= {"SANCTION_ORDER", "KFS", "SANCTION_ORDER_SIGNED", "KFS_SIGNED", "SANCTION_SIGNED_COPY"}
        generated_ids = set()
        for item in prior.get("documents") or []:
            if isinstance(item, dict) and item.get("id") and ("fee" in deps or item.get("category") not in {"SANCTION_ORDER", "KFS", "SANCTION_SIGNED_COPY"}):
                generated_ids.add(item["id"])
        from sqlalchemy import or_
        connection.execute(docs.update().where(docs.c.application_id == app_id,
            docs.c.stage.in_(("Sanction", "Post-Ops")), or_(docs.c.category.in_(categories), docs.c.id.in_(generated_ids)),
            docs.c.review_status != "SUPERSEDED").values(review_status="SUPERSEDED",
                review_remarks="Outdated after an authorized case data correction"))
        values["documents"] = [doc for doc in prior.get("documents") or []
            if doc.get("category") not in categories and doc.get("id") not in generated_ids]
    connection.execute(target.update().where(target.c.application_id == app_id).values(
        **values, step_state=steps, updated_by=actor, updated_at=stamp))
    return prior


def route_for(code, stage, deps, request_only=False):
    if request_only:
        if code == "loan_details" and ORDER.index(stage) >= ORDER.index("Credit"):
            return "Credit", "CAM (Credit Appraisal Memo)"
        if stage == "Application":
            return None
        if "kyc" in deps or "cam" in deps or ORDER.index(stage) < ORDER.index("Post-Ops"):
            return "Pre-Ops", "Document Scrutiny"
        return "Post-Ops", "Agreement Generation"
    if stage == "Application":
        return None
    if "kyc" in deps:
        return "Pre-Ops", "Document Scrutiny"
    if stage == "Pre-Ops":
        return None
    if stage == "Credit" or "credit" in deps:
        return "Credit", "CAM (Credit Appraisal Memo)"
    if "fee" in deps:
        return "Sanction", "Sanction Decision"
    if "documents" in deps:
        return "Post-Ops", "Agreement Generation"
    return None


def _return(connection, app_id, current, target, actor, reason, stamp):
    stage, step = target
    summary = table("los", "los_summary")
    history = table("los", "stage_history")
    connection.execute(summary.update().where(summary.c.application_id == app_id).values(
        stage=stage, sub_stage=step, status={"Application":"Draft","Pre-Ops":"Submitted","Credit":"Assigned"}.get(stage,"In Progress"), stage_entered_at=stamp,
        assignee_user_id=current.get("assignee_user_id") if stage == current["stage"] else None))
    connection.execute(history.insert().values(application_id=app_id, actor_id=actor,
        from_stage=current["stage"], to_stage=stage, from_sub_stage=current["sub_stage"], to_sub_stage=step,
        from_status=current["status"], to_status={"Application":"Draft","Pre-Ops":"Submitted","Credit":"Assigned"}.get(stage,"In Progress"), remarks=("[RETURN_TO_STEP] " + reason)[:500],
        elapsed_seconds=0, created_at=stamp))
    if stage != current["stage"]:
        assignments = table("los", "allocation_assignments")
        connection.execute(assignments.update().where(assignments.c.application_id == app_id,
            assignments.c.stage_code == current["stage"], assignments.c.status.in_(("OPEN", "UNASSIGNED"))).values(
            status="CLOSED", released_at=stamp, remarks=reason))
    return {"stage": stage, "step": step, "from_stage": current["stage"], "entered_at": stamp}


def record_change(connection, app_id, current, code, before, after, reason, actor, *, request_only=False, direct_correction=False):
    fields = ["loan_terms" if code == "loan_details" else code] if request_only else changed_fields(before, after)
    if not fields:
        return None
    reason = str(reason or "").strip()
    if not reason and not before and current["stage"] == "Application" and not request_only:
        reason = "Initial application data entry"
    if len(reason) < 3 or len(reason) > 500:
        raise HTTPException(422, {"message": "Enter the reason for changing case data.",
            "field_errors": [{"field": "change_reason", "message": "Enter 3 to 500 characters."}]})
    from app.modules.los.services.stage_move import open_move
    if open_move(connection, app_id):
        # During an open move, record edits without rerouting or invalidating on
        # every save. The atomic reply compares the original and final values.
        changes = table("los", "case_data_changes")
        connection.execute(changes.insert().values(application_id=app_id, section_code=code,
            action="STAGE_MOVE_EDIT", reason=reason, actor_id=actor, changed_fields=fields,
            old_values=_json({key: before.get(key) for key in fields}),
            new_values=_json({key: after.get(key) for key in fields}),
            dependencies=[], superseded_snapshot={}, created_at=_stamp()))
        return None
    deps = dependencies(code, fields)
    target = route_for(code, current["stage"], deps, request_only or direct_correction)
    if target and target[0] in {"Pre-Ops", "Credit"}:
        deps = [key for key in LABELS if key in set(deps) | CREDIT_DEPS]
    stamp = _stamp()
    archived = {}
    if current["stage"] != "Application" or credit_terms_locked(connection, app_id):
        if "kyc" in deps:
            archived["preops"] = _reset_preops(connection, app_id, actor, stamp, new_evidence=code == "customer_documents")
        if "credit" in deps:
            archived["credit"] = _reset_credit(connection, app_id, actor, reason, stamp)
        archived["post_sanction"] = _reset_postops(connection, app_id, deps, actor, stamp)
        if "fee" in deps:
            req, old_fields = _row(connection, "loan_requirement", app_id)
            product_fields = dict(old_fields.get("product_fields") or {})
            archived["fee_snapshot"] = {key: product_fields[key] for key in FEE_FIELDS if key in product_fields}
            for key in FEE_FIELDS:
                product_fields.pop(key, None)
            connection.execute(req.update().where(req.c.application_id == app_id).values(product_fields=product_fields))
    else:
        deps = []
    changes = table("los", "case_data_changes")
    connection.execute(changes.insert().values(application_id=app_id, section_code=code,
        action="REQUEST_CHANGE" if request_only else "EDIT", reason=reason, actor_id=actor,
        changed_fields=fields, old_values=_json({key: before.get(key) for key in fields}),
        new_values=_json({key: after.get(key) for key in fields}), dependencies=deps,
        superseded_snapshot=_json(archived), created_at=stamp))
    return _return(connection, app_id, current, target, actor, reason, stamp) if target else None


def allocate_return(app_id, branch_id, routed):
    if routed and routed["stage"] != routed["from_stage"]:
        from app.modules.los.services.allocation_service import allocate_stage_entry
        allocate_stage_entry(app_id, routed["stage"], routed["from_stage"], branch_id,
            entered_at=routed["entered_at"], event_key_override=f"data-change:{app_id}:{routed['entered_at'].isoformat()}")


def change_rows(app_id, engine=None):
    # Older read-only paths and isolated legacy fixtures can still view existing cases.
    engine = engine if engine is not None else database("los")
    if not inspect(engine).has_table("case_data_changes"):
        return []
    changes = table("los", "case_data_changes")
    with engine.connect() as conn:
        return [dict(row) for row in conn.execute(select(changes.c.id, changes.c.section_code,
            changes.c.action, changes.c.reason, changes.c.actor_id, changes.c.changed_fields,
            changes.c.dependencies, changes.c.created_at).where(changes.c.application_id == app_id)
            .order_by(changes.c.id.desc())).mappings()]


def has_correction_request(connection, app_id, section_code=None):
    if not inspect(connection).has_table("case_data_changes"):
        return False
    changes = table("los", "case_data_changes")
    query = select(changes.c.id).where(changes.c.application_id == app_id,
        changes.c.action == "REQUEST_CHANGE")
    if section_code:
        query = query.where(changes.c.section_code == section_code)
    return connection.execute(query.limit(1)).first() is not None


def current_revision_time(app_id, dependency="documents"):
    return next((row["created_at"] for row in change_rows(app_id) if dependency in row["dependencies"]), None)


def current_revision(app_id, dependency="documents"):
    return next((row["id"] for row in change_rows(app_id) if dependency in row["dependencies"]), 0)


def rework_summary(app_id, engine=None):
    rows = change_rows(app_id, engine)
    if not rows:
        return {"revision": 0, "changes": [], "outdated": [], "correction_requested": False, "document_correction_requested": False}
    last = rows[0]
    latest = {}
    for row in rows:
        for key in row["dependencies"]:
            latest.setdefault(key, row["created_at"])
    with (engine if engine is not None else database("los")).connect() as conn:
        def read(name):
            obj = table("los", name)
            return conn.execute(select(obj).where(obj.c.application_id == app_id)).mappings().one_or_none() or {}
        pre, credit, post = read("preops_case_state"), read("credit_workflow_state"), read("post_sanction_workflow_state")
        decision = credit.get("decision_locked_at")
        sanction = post.get("sanction") or {}
        agreement = post.get("agreement") or {}
        checks = {
            "kyc": "KYC Verification" in (pre.get("completed_steps") or []) and any("Screening" in s for s in pre.get("completed_steps") or []),
            "cam": bool(decision), "credit": bool(decision), "fee": bool(sanction.get("approved_at") and post.get("fee_breakup")),
            "documents": bool(sanction.get("customer_acceptance") and agreement.get("signed_at") or (post.get("esign") or {}).get("status") in {"SIGNED", "SUCCESS", "COMPLETED"}),
            "mandate": bool((post.get("enach") or {}).get("status") in {"ACTIVE", "SUCCESS", "APPROVED"} or (post.get("fallback_payment") or {}).get("status") == "APPROVED"),
            "qc": bool((post.get("qc") or {}).get("status") == "PASSED"),
        }
    return {"revision": last["id"], "changes": rows[:20],
            "correction_requested": any(row["action"] == "REQUEST_CHANGE" for row in rows),
            "document_correction_requested": any(row["action"] == "REQUEST_CHANGE" and row["section_code"] == "customer_documents" for row in rows), "outdated": [LABELS[key] for key in latest if not checks.get(key)]}
