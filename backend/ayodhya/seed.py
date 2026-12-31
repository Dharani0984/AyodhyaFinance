"""Populate a local database with synthetic employee, customer and LOS records."""

import os
import hashlib
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select

PROJECT_CHECKLIST = [
    ("scope_product_catalog", "Foundation", "Confirm complete product and sub-product catalog", "Business signs off every product, sub-product, loan purpose and applicable product variation.", "PENDING", True),
    ("scope_policy_matrices", "Foundation", "Approve product policy matrices", "For each product: eligibility, amount, tenure, FOIR, LTV, ROI, fees, deviations and required documents are approved and versioned.", "PENDING", True),
    ("mysql_migrations", "Foundation", "Apply and verify MySQL migrations", "Identity, Customer and LOS migrations are applied on a clean staging database and the resulting schemas are reviewed.", "PENDING", True),
    ("branch_employee_masters", "Foundation", "Load branches, employees, roles and mappings", "Production branch hierarchy, employee IDs, reporting roles and active assignments are verified.", "PENDING", True),
    ("rbac_maker_checker", "Foundation", "Approve role and maker-checker matrix", "View, create, edit, delete, approve and disburse permissions are tested for each role and branch.", "PENDING", True),
    ("los_ui_workflow", "LOS", "Complete LOS application screens and workflow", "Borrower, guarantor, stage, sub-stage, query, deviation and action screens work for the approved process.", "IN_PROGRESS", True),
    ("los_inline_application", "LOS", "Complete branch application intake", "Employee captures borrower, loan request, branch, source employee and visit location in one application.", "IN_PROGRESS", True),
    ("los_product_configuration", "LOS", "Make LOS fields product-configurable", "Published product versions control the forms, required fields, validations and document checklist.", "IN_PROGRESS", True),
    ("los_psr_documents", "LOS", "Complete PSR visits, photos and document review", "Business, residence and address visits save data, location, images, reviewer status and history by sub-stage.", "IN_PROGRESS", True),
    ("los_kyc_workflow", "LOS", "Complete KYC and document scrutiny", "Required identity, address, property and business documents have configurable checks, rejection reasons and resubmission history.", "PENDING", True),
    ("los_queries_deviations", "LOS", "Complete query and deviation approvals", "Queries route to authorized roles; deviations capture justification, policy reference, decision and audit history.", "IN_PROGRESS", True),
    ("los_cibil_api", "Integrations", "Connect and validate CIBIL provider API", "Provider contract, credentials, consent, retries, error handling, report storage and reconciliation are approved and tested.", "PENDING", True),
    ("los_bank_summary_api", "Integrations", "Connect and validate bank account summary API", "Provider contract, credentials, statement ingestion, analysis output, retries and result audit are tested.", "PENDING", True),
    ("los_sanction_kfs", "LOS", "Complete sanction order, KFS and customer consent", "Approved terms generate correct sanction documents and KFS; consent is captured and retained for each product.", "IN_PROGRESS", True),
    ("los_esign", "Integrations", "Connect and test eSign provider", "Signing initiation, callback validation, retries, signed document retrieval and audit trail pass UAT.", "PENDING", True),
    ("los_disbursement_controls", "LOS", "Complete disbursement maker-checker and QC", "Only approved cases disburse; limits, beneficiary verification, transaction evidence, QC and rework are enforced.", "IN_PROGRESS", True),
    ("los_idfc_export", "Integrations", "Verify IDFC disbursement export", "Approved applications generate the agreed Excel output and sample files reconcile with IDFC requirements.", "PENDING", True),
    ("product_lap", "Products", "Approve and configure LAP", "LAP sub-products, policy thresholds, documents, pricing and sample applications are business-approved.", "IN_PROGRESS", True),
    ("product_micro_lap", "Products", "Approve and configure Micro LAP", "Micro LAP eligibility, policy limits, forms, documents and UAT cases are approved.", "PENDING", True),
    ("product_business_loan", "Products", "Approve and configure Business Loan", "Business Loan eligibility, policy limits, forms, documents and UAT cases are approved.", "PENDING", True),
    ("product_personal_loan", "Products", "Approve and configure Personal Loan", "Personal Loan eligibility, policy limits, forms, documents and UAT cases are approved.", "PENDING", True),
    ("product_secured_od", "Products", "Approve and configure Secured OD Bullet Scheme", "Bullet period, security, renewal, interest, repayment and documents are approved and tested.", "PENDING", True),
    ("product_remaining", "Products", "Add remaining approved products", "Business confirms no required product is missing and each product is configured from its approved policy version.", "PENDING", True),
    ("lms_account_creation", "LMS", "Create LMS loan accounts from sanctioned cases", "Only approved and eligible disbursement cases create one linked LMS account with validated terms.", "PENDING", True),
    ("lms_repayment_schedule", "LMS", "Generate repayment schedules", "Principal, interest, due dates, frequency, bullet structures and rounding reconcile to approved terms.", "PENDING", True),
    ("lms_apr_kfs", "LMS", "Verify APR, amortization and KFS calculations", "Representative products and edge cases reconcile with approved formulas and signed-off examples.", "PENDING", True),
    ("lms_collections", "LMS", "Complete collections and payment allocation", "Receipts, payment references, partial payments, reversals and allocation rules are tested end to end.", "PENDING", True),
    ("lms_nach", "Integrations", "Connect and test eNACH through Easebuzz", "Mandate creation, customer authorization, callbacks, retries, cancellations and reconciliation pass UAT.", "PENDING", True),
    ("lms_dpd_npa", "LMS", "Implement DPD, overdue and NPA tracking", "Rules are approved; daily calculations, back-dated receipts and corrections reconcile.", "PENDING", True),
    ("lms_foreclosure", "LMS", "Complete part-payment, foreclosure and closure", "Charges, approvals, payoff quote, receipt, account closure and NOC are verified.", "PENDING", True),
    ("lms_customer_statements", "LMS", "Complete loan statements and customer servicing", "Statements, balance certificates, due notices and service requests use verified account data.", "PENDING", True),
    ("accounts_chart", "Accounts", "Approve chart of accounts and branch mappings", "Finance approves GL accounts, branch dimensions, product mappings and accounting periods.", "PENDING", True),
    ("accounts_disbursement_posting", "Accounts", "Post disbursements to the general ledger", "Maker-checker-approved disbursements create balanced, traceable accounting entries.", "PENDING", True),
    ("accounts_repayments", "Accounts", "Post collections, fees, interest and taxes", "LMS transactions produce balanced accounting entries with approved fee and tax treatment.", "PENDING", True),
    ("accounts_reconciliation", "Accounts", "Complete bank and GL reconciliation", "Bank statements reconcile to disbursements and collections; exceptions are assigned and resolved.", "PENDING", True),
    ("accounts_reports", "Accounts", "Complete finance reports and period close", "Trial balance, GL, product/branch reports and period-close controls reconcile to source transactions.", "PENDING", True),
    ("integration_disbursement", "Integrations", "Connect disbursement bank/payment integration", "Bank/API contract, idempotency, approvals, callbacks, reversals and reconciliation pass controlled UAT.", "PENDING", True),
    ("integration_notifications", "Integrations", "Configure SMS, email and customer notifications", "Templates, consent, delivery status, retries and provider failure handling are verified.", "PENDING", False),
    ("security_secrets", "Security & Operations", "Secure third-party credentials and environment settings", "Credentials are stored in approved secrets storage, excluded from source control and rotated safely.", "PENDING", True),
    ("security_audit", "Security & Operations", "Complete security, audit and privacy review", "Access, sensitive data handling, audit events, session controls and retention are reviewed and approved.", "PENDING", True),
    ("ops_backup_restore", "Security & Operations", "Prove database backup and restore", "Automated backups run and a restore drill verifies recovery time and data integrity.", "PENDING", True),
    ("ops_monitoring", "Security & Operations", "Set up production logs, alerts and monitoring", "Application, database, integration and disbursement failures alert the assigned support team.", "PENDING", True),
    ("uat_workflow", "UAT & Go-live", "Complete role-wise end-to-end UAT", "Sales through QC, LMS account creation and Accounts posting pass with signed business results.", "PENDING", True),
    ("uat_products", "UAT & Go-live", "Complete UAT for every approved product", "Each product passes positive, negative, deviation, sanction, document and repayment scenarios.", "PENDING", True),
    ("uat_reconciliation", "UAT & Go-live", "Reconcile disbursement and accounting test transactions", "Test bank references, loan balances, schedules and GL entries reconcile with finance sign-off.", "PENDING", True),
    ("go_live_approval", "UAT & Go-live", "Obtain production readiness sign-off", "Business, Finance, Operations, Security and IT approve the release and rollback plan.", "PENDING", True),
    ("go_live_production", "UAT & Go-live", "Deploy and monitor controlled production launch", "Production migration, smoke checks, first-case monitoring and support ownership are complete.", "PENDING", True),
]

SEED_COUNTS = {"created": 0, "updated": 0, "skipped": 0}

DEMO_CREDIT_DEVIATION_TYPES = ("BUREAU", "EMPLOYMENT", "FOIR")
DEMO_CREDIT_DEVIATION_REASONS = (
    ("INCOME_STABILITY", "Income stability supported by verified records"),
    ("EMPLOYMENT_STABILITY", "Employment stability supported by verified records"),
    ("STRONG_REPAYMENT_HISTORY", "Repayment history supports review"),
    ("BANKING_STRENGTH", "Banking activity supports review"),
    ("DOCUMENTED_EXCEPTION", "Documented exception with supporting evidence"),
)


def seed_credit_dropdown_data(masters_connection, los_connection, reason_rows, policy_rows, created_at):
    """Add safe local Credit dropdown choices without approving policy routing."""
    for code, label in DEMO_CREDIT_DEVIATION_REASONS:
        existing = masters_connection.execute(select(reason_rows.c.id).where(
            reason_rows.c.code == code, reason_rows.c.reason_type == "DEVIATION",
            reason_rows.c.stage == "Credit", reason_rows.c.deleted_at.is_(None)).limit(1)).first()
        if existing:
            SEED_COUNTS["skipped"] += 1
            continue
        masters_connection.execute(reason_rows.insert().values(code=code, reason_type="DEVIATION", text=label,
            stage="Credit", status="ACTIVE", needs_review=False, created_by=None, updated_by=None,
            created_at=created_at, updated_at=created_at))
        SEED_COUNTS["created"] += 1

    existing_values = los_connection.execute(select(policy_rows.c.policy_value).where(
        policy_rows.c.product_code == "PERSONAL_EMPLOYEE",
        policy_rows.c.policy_key == "credit_deviation_approval_matrix",
        policy_rows.c.status.in_(("DRAFT_PENDING_APPROVAL", "PENDING_APPROVAL", "APPROVED"))
    ).order_by(policy_rows.c.version.desc())).scalars().all()
    from app.modules.los.services.credit_rules import credit_case_deviation_data
    configured_types = {kind for value in existing_values for kind in credit_case_deviation_data([], value)[1]}
    missing_types = sorted(set(DEMO_CREDIT_DEVIATION_TYPES) - configured_types)
    if not missing_types:
        SEED_COUNTS["skipped"] += 1
        return

    version = (los_connection.scalar(select(func.max(policy_rows.c.version)).where(
        policy_rows.c.product_code == "PERSONAL_EMPLOYEE",
        policy_rows.c.policy_key == "credit_deviation_approval_matrix")) or 0) + 1
    draft_matrix = {"rules": [
        {"deviation_type": kind, "max_amount": 300000, "max_count": 3, "role": "CREDIT_MANAGER"}
        for kind in missing_types
    ] + [
        {"deviation_type": kind, "max_amount": 1000000, "max_count": 5, "role": "REGIONAL_CREDIT"}
        for kind in missing_types
    ] + [
        {"deviation_type": kind, "max_amount": None, "max_count": 10, "role": "CHIEF_CREDIT_OFFICER"}
        for kind in missing_types
    ]}
    los_connection.execute(policy_rows.insert().values(product_code="PERSONAL_EMPLOYEE",
        policy_key="credit_deviation_approval_matrix", version=version,
        policy_value=draft_matrix, description="Development sample deviation routing options",
        status="DRAFT_PENDING_APPROVAL", effective_from=date.today(), effective_to=None,
        change_reason="Development/test dropdown sample; business approval required before use",
        created_by=None, approved_by=None, created_at=created_at, approved_at=None))
    SEED_COUNTS["created"] += 1


def deterministic_employee_contact(employee_code, salt=0):
    """Return stable, reserved example contact data for a seeded employee."""
    normalized = str(employee_code).strip().lower()
    digest = hashlib.sha256(f"{normalized}:{salt}".encode("utf-8")).hexdigest()
    # 7xxx dummy numbers are reserved for local demo identities by this seed.
    mobile = f"+91{7_000_000_000 + int(digest[:12], 16) % 1_000_000_000:010d}"
    email = f"{normalized}@seed.invalid"
    return email, mobile


def _employee_by(connection, users, field, value):
    return connection.execute(select(users).where(getattr(users.c, field) == value)).mappings().one_or_none()


def _unique_dummy_mobile(connection, users, employee_code, exclude_id=None):
    for salt in range(1000):
        _, candidate = deterministic_employee_contact(f"{employee_code}-relocated", salt)
        query = select(users.c.id).where(users.c.mobile == candidate)
        if exclude_id is not None:
            query = query.where(users.c.id != exclude_id)
        if connection.execute(query).scalar_one_or_none() is None:
            return candidate
    raise RuntimeError(f"Could not allocate a unique demo mobile for {employee_code}")


def find_or_add_employee(connection, users, employee_code, full_name, password, hash_password):
    """Reconcile seeded identities without deleting or overwriting real users."""
    global SEED_COUNTS
    wanted_email, wanted_mobile = deterministic_employee_contact(employee_code)
    row = _employee_by(connection, users, "employee_code", employee_code)
    if row is None:
        row = _employee_by(connection, users, "email", wanted_email)
    if row is None:
        row = _employee_by(connection, users, "mobile", wanted_mobile)
        if row is not None and row.get("employee_code") not in (None, "", employee_code):
            moved_to = _unique_dummy_mobile(connection, users, row.get("employee_code") or f"legacy-{row['id']}", row["id"])
            connection.execute(users.update().where(users.c.id == row["id"]).values(mobile=moved_to))
            SEED_COUNTS["updated"] += 1
            row = None

    # An old seed may already own the deterministic number under a different
    # employee code. Preserve that account and move only its synthetic number.
    owner = _employee_by(connection, users, "mobile", wanted_mobile)
    if owner is not None and (row is None or owner["id"] != row["id"]):
        moved_to = _unique_dummy_mobile(connection, users, owner.get("employee_code") or f"legacy-{owner['id']}", owner["id"])
        connection.execute(users.update().where(users.c.id == owner["id"]).values(mobile=moved_to))
        SEED_COUNTS["updated"] += 1

    wanted = {"employee_code": employee_code, "email": wanted_email, "mobile": wanted_mobile,
              "full_name": full_name, "status": "active"}
    if row is None:
        values = {**wanted, "password_hash": hash_password(password)}
        result = connection.execute(users.insert().values(**values))
        identity = dict(zip((column.name for column in users.primary_key), result.inserted_primary_key))
        row = connection.execute(select(users).filter_by(**identity)).mappings().one()
        SEED_COUNTS["created"] += 1
        return row

    changes = {key: value for key, value in wanted.items() if row.get(key) != value}
    if os.environ.get("RESET_DEMO_PASSWORDS") == "1":
        changes["password_hash"] = hash_password(password)
    if changes:
        connection.execute(users.update().where(users.c.id == row["id"]).values(**changes))
        SEED_COUNTS["updated"] += 1
        return connection.execute(select(users).where(users.c.id == row["id"])).mappings().one()
    SEED_COUNTS["skipped"] += 1
    return row


def find_or_add(connection, target, keys, **values):
    """Reuse rows by natural key and leave existing data intact."""
    query = select(target).filter_by(**{name: values[name] for name in keys})
    row = connection.execute(query).mappings().one_or_none()
    if row is None:
        result = connection.execute(target.insert().values(**values))
        identity = dict(zip((column.name for column in target.primary_key), result.inserted_primary_key))
        row = connection.execute(select(target).filter_by(**identity)).mappings().one()
        SEED_COUNTS["created"] += 1
    else:
        SEED_COUNTS["skipped"] += 1
    return row


def _reconcile_seeded_preops_completion_states(connection, cases, now):
    """Keep dev/test demo completion labels consistent with the canonical rule registry."""
    from app.shared.rule_registry import evaluate_preops_readiness, incomplete_seeded_preops_completions
    from app.shared.db import table

    requirements = table("los", "loan_requirement")
    products = table("los", "product_versions")
    states = table("los", "preops_case_state")
    documents = table("los", "application_documents")
    queries = table("los", "application_queries")
    seeded = connection.execute(select(cases.c.id, requirements.c.product_version_id,
        states.c.completed_steps, states.c.step_state, states.c.kyc_consent,
        states.c.kyc_results, states.c.screening, products.c.product_code,
        products.c.sub_product_code).select_from(
            cases.join(requirements, requirements.c.application_id == cases.c.id)
            .join(products, products.c.id == requirements.c.product_version_id)
            .join(states, states.c.application_id == cases.c.id)
        ).where(cases.c.application_number.like("APP-%DEMO%"))).mappings().all()
    from app.modules.product_policy.public import get_application_product
    for row in seeded:
        completed = list(row["completed_steps"] or [])
        if not completed:
            continue
        product = get_application_product(row["product_code"], row["sub_product_code"] or "STANDARD")
        configuration = product.get("configuration") or {}
        checklist = product.get("document_checklist") or []
        required = set(configuration.get("required_documents") or [])
        required.update(item.get("document_code") or item.get("code") for item in checklist if item.get("mandatory"))
        accepted = connection.execute(select(documents.c.category).where(
            documents.c.application_id == row["id"], documents.c.review_status == "VERIFIED")).scalars().all()
        open_queries = connection.scalar(select(func.count()).select_from(queries).where(
            queries.c.application_id == row["id"], queries.c.status.in_(("OPEN", "RESPONDED", "REOPENED")))) or 0
        screening = dict(row["screening"] or {})
        screening["negative_list_enabled"] = configuration.get("negative_list_enabled", True)
        context = {"required_documents": sorted(required - {None}), "accepted_documents": accepted,
            "consent_recorded": bool((row["kyc_consent"] or {}).get("consented_at")),
            "kyc_results": row["kyc_results"] or {}, "screening": screening,
            "open_query_count": int(open_queries)}
        readiness = {step: evaluate_preops_readiness(step, context) for step in completed}
        invalid = incomplete_seeded_preops_completions(completed, readiness)
        if invalid:
            step_state = dict(row["step_state"] or {})
            for step in invalid:
                step_state[step] = "Needs Redo"
            connection.execute(states.update().where(states.c.application_id == row["id"]).values(
                step_state=step_state, updated_at=now))
            print(f"Seed consistency: {row['id']} · marked incomplete Pre-Ops steps Needs Redo: {', '.join(invalid)}")


def _seed_all():
    from .api import database, password_hash, table
    from app.modules.los.api.credit_workflow import _minimal_pdf
    from app.modules.identity_org.events.branch_events import BRANCH_CHANGED, BRANCH_CHANGED_VERSION
    from app.shared.events.bus import event_bus
    from app.shared.events.contracts import BranchChangedV1

    environment = os.environ.get("ENVIRONMENT", "development").strip().lower()
    if environment not in {"dev", "development", "test", "testing"}:
        raise RuntimeError("Synthetic demo users and cases may only be seeded in development or test environments")
    password = os.environ["DEMO_EMPLOYEE_PASSWORD"]
    if len(password) < 12:
        raise ValueError("Choose a development password with at least 12 characters")
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    reason_rows = table("masters", "reason_codes")
    policy_rows = table("los", "policy_master")
    # The matrix is only a DRAFT; decision APIs continue to require an approved version.
    with database("masters").begin() as masters_db, database("los").begin() as los_db:
        seed_credit_dropdown_data(masters_db, los_db, reason_rows, policy_rows, now)

    employees = {}
    with database("identity").begin() as db:
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        branches = table("identity", "branches")
        branch_rows = (
            (1, "BR001", "Branch 1"),
            (2, "BR002", "Branch 2"),
            (3, "NLR", "Nellore"),
            (4, "TPT", "Tirupati"),
            (5, "HYD", "Hyderabad"),
            (6, "RJM", "Rajamahendravaram"),
            (7, "KKD", "Kakinada"),
            (8, "VJA", "Vijayawada"),
        )
        for branch_id, branch_code, branch_name in branch_rows:
            find_or_add(db, branches, ("id",), id=branch_id, branch_code=branch_code, name=branch_name,
                        status="active", created_at=now, updated_at=now)
        for code, role, branches in (
            ("SM001", "SM", (1,)),
            ("BM001", "BM", (1, 2)),
            ("CREDIT001", "CREDIT", (1, 2)),
            ("SANCTION001", "SANCTION", (1, 2)),
            ("DEMO_WORKFLOW001", "SANCTION", (1,)),
            ("DEMO_WORKFLOW001", "POSTOPS", (1,)),
            ("DEMO_WORKFLOW001", "DISBURSEMENT", (1,)),
            ("PRESAN001", "PRESANCTION", (1, 2)),
            ("PREOPS001", "PREOPS", (1, 2)),
            ("POSTOPS001", "POSTOPS", (1, 2)),
            ("DISBURSEMENT001", "DISBURSEMENT", (1, 2)),
            ("QC001", "QC", (1, 2)),
            ("SM002", "SM", (2,)),
            ("SM003", "SM", (1,)),
            ("SUPER01", "SUPER_ADMIN", (1, 2)),
            ("POLICYMAKER01", "POLICY_MAKER", (1,)),
            ("POLICYAPPROVER01", "POLICY_APPROVER", (1,)),
            ("LMSDEMO001", "LMS_COLLECTION_EXECUTIVE", (1,)),
            ("LMSDEMO002", "LMS_ACCOUNTS_CHECKER", (1,)),
        ):
            role_row = find_or_add(db, roles, ("code",), code=role)
            employee = find_or_add_employee(db, users, code,
                code.replace("0", " ").replace("1", "").title(), password, password_hash)
            employees[code] = (employee["id"], role_row["id"])
            for branch in branches:
                find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                            user_id=employee["id"], branch_id=branch, role_id=role_row["id"])
        # Credit-only test identities use the same local DEMO_EMPLOYEE_PASSWORD
        # as every other seeded account. They are guarded from production above.
        credit_test_users = (
            ("CREDITMGR001", "CREDIT_MANAGER", "Credit Manager"),
            ("CREDITMGR002", "CREDIT_MANAGER", "Credit Manager Two"),
            ("CREDITANALYST001", "CREDIT_ANALYST", "Credit Analyst One"),
            ("CREDITANALYST002", "CREDIT_ANALYST", "Credit Analyst Two"),
            ("CREDITANALYST003", "CREDIT_ANALYST", "Credit Analyst Three"),
            ("REGIONALCREDIT001", "REGIONAL_CREDIT", "Regional Credit Head"),
            ("REGIONALCREDIT002", "REGIONAL_CREDIT", "Regional Credit Head Two"),
            ("CCO001", "CHIEF_CREDIT_OFFICER", "Chief Credit Officer"),
        )
        credit_test_user_ids = {}
        for employee_code, role_code, full_name in credit_test_users:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=employee["id"], branch_id=1, role_id=role_row["id"])
            credit_test_user_ids[employee_code] = employee["id"]
        # Branch 1 operating team members are stable, dev/test-only identities.
        allocation_staff = (
            ("PREOPS002", "PREOPS", "Pre-Ops B"), ("PREOPS003", "PREOPS", "Pre-Ops C"),
            ("SANCTION002", "SANCTION", "Sanction Officer Two"), ("SANCTION003", "SANCTION", "Sanction Officer Three"),
            ("POSTOPS002", "POSTOPS", "Post-Ops Officer Two"), ("POSTOPS003", "POSTOPS", "Post-Ops Officer Three"),
            ("QC002", "QC", "QC Officer Two"),
        )
        for employee_code, role_code, full_name in allocation_staff:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            employees[employee_code] = (employee["id"], role_row["id"])
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=employee["id"], branch_id=1, role_id=role_row["id"])
        manager_role = find_or_add(db, roles, ("code",), code="CREDIT_MANAGER")
        super_admin = db.execute(select(users).where(users.c.employee_code == "SUPER01")).mappings().one_or_none()
        if super_admin:
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=super_admin["id"], branch_id=1, role_id=manager_role["id"])
        # Synthetic branch officers make the branch -> SM/BM selectors usable in development.
        branch_officers = (
            (3, "DEMO_SM_NLR", "Demo SM - Nellore", "SM"),
            (3, "DEMO_BM_NLR", "Demo BM - Nellore", "BM"),
            (4, "DEMO_SM_TPT", "Demo SM - Tirupati", "SM"),
            (4, "DEMO_BM_TPT", "Demo BM - Tirupati", "BM"),
            (5, "DEMO_SM_HYD", "Demo SM - Hyderabad", "SM"),
            (5, "DEMO_BM_HYD", "Demo BM - Hyderabad", "BM"),
            (6, "DEMO_SM_RJM", "Demo SM - Rajamahendravaram", "SM"),
            (6, "DEMO_BM_RJM", "Demo BM - Rajamahendravaram", "BM"),
            (7, "DEMO_SM_KKD", "Demo SM - Kakinada", "SM"),
            (7, "DEMO_BM_KKD", "Demo BM - Kakinada", "BM"),
            (8, "DEMO_SM_VJA", "Demo SM - Vijayawada", "SM"),
            (8, "DEMO_BM_VJA", "Demo BM - Vijayawada", "BM"),
        )
        for branch_id, employee_code, full_name, role_code in branch_officers:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            employees[employee_code] = (employee["id"], role_row["id"])
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                        user_id=employee["id"], branch_id=branch_id, role_id=role_row["id"])
        # Effective allocation masters. Upserts use natural identifiers to keep
        # repeated development/test seed runs stable.
        allocation_teams = table("identity", "allocation_teams")
        team_members = table("identity", "team_members")
        stage_maps = table("identity", "stage_team_map")
        team_specs = (
            ("SALES", "Sales", employees["BM001"][0]), ("PREOPS", "Pre-Ops Team", employees["PREOPS001"][0]),
            ("CREDIT", "Credit Team", credit_test_user_ids["CREDITMGR001"]),
            ("POSTOPS", "Post-Ops Team", employees["SANCTION001"][0]), ("QC", "QC Team", employees["QC001"][0]),
        )
        team_ids = {}
        for team_code, team_name, manager_id in team_specs:
            existing = db.execute(select(allocation_teams).where(allocation_teams.c.team_code == team_code,
                allocation_teams.c.scope_type == "BRANCH", allocation_teams.c.scope_id == 1,
                allocation_teams.c.status == "ACTIVE")).mappings().first()
            if existing:
                team_id = existing["id"]
            else:
                team_id = db.execute(allocation_teams.insert().values(team_code=team_code, name=team_name,
                    manager_user_id=manager_id, scope_type="BRANCH", scope_id=1,
                    effective_from=now.date(), status="ACTIVE")).inserted_primary_key[0]
                SEED_COUNTS["created"] += 1
            team_ids[team_code] = team_id
        member_specs = (
            ("SALES", ("SM001", "SM"), ("SM003", "SM"), ("BM001", "BM")),
            ("PREOPS", ("PREOPS001", "Pre-Ops A"), ("PREOPS002", "Pre-Ops B"), ("PREOPS003", "Pre-Ops C")),
            ("CREDIT", ("CREDITANALYST001", "Credit Analyst"), ("CREDITANALYST002", "Credit Analyst"),
                ("CREDITANALYST003", "Credit Analyst"), ("CREDITMGR001", "Credit Manager"),
                ("CREDITMGR002", "Credit Manager"), ("REGIONALCREDIT001", "Regional Credit Head"), ("CCO001", "Chief Credit Officer")),
            ("POSTOPS", ("DEMO_WORKFLOW001", "Workflow Officer"),
                ("SANCTION001", "Sanction Officer"), ("SANCTION002", "Sanction Officer"),
                ("SANCTION003", "Sanction Officer"), ("POSTOPS001", "Post-Ops Officer"),
                ("POSTOPS002", "Post-Ops Officer"), ("POSTOPS003", "Post-Ops Officer"),
                ("DISBURSEMENT001", "Disbursement Officer")),
            ("QC", ("QC001", "QC Officer"), ("QC002", "QC Officer")),
        )
        for team_code, *members in member_specs:
            for employee_code, level in members:
                user_id = credit_test_user_ids.get(employee_code) or employees[employee_code][0]
                exists = db.execute(select(team_members.c.id).where(team_members.c.team_id == team_ids[team_code],
                    team_members.c.user_id == user_id, team_members.c.effective_to.is_(None),
                    team_members.c.status == "ACTIVE").limit(1)).scalar_one_or_none()
                if exists:
                    continue
                db.execute(team_members.insert().values(team_id=team_ids[team_code], user_id=user_id,
                    level=level, scope_type="BRANCH", scope_id=1, capacity_cap=20,
                    availability="ACTIVE", effective_from=now.date(), status="ACTIVE"))
                SEED_COUNTS["created"] += 1
        stage_specs = (
            ("Application", "SALES", False, 1.0, {}),
            ("Pre-Ops", "PREOPS", True, 1.0, {"eligible_levels": ["Pre-Ops A", "Pre-Ops B", "Pre-Ops C"]}),
            ("Credit", "CREDIT", True, 1.0, {"eligible_levels": ["Credit Analyst"], "separate_cam_maker": True, "separate_recommender": True}),
            ("Pre-Sanction", "CREDIT", True, 1.0, {"eligible_levels": ["Credit Manager", "Regional Credit Head", "Chief Credit Officer"], "separate_credit_approvers": True}),
            ("Sanction", "POSTOPS", True, 1.0, {"eligible_levels": ["Workflow Officer"], "separate_credit_approvers": True}),
            ("Post-Ops", "POSTOPS", True, 1.0, {"eligible_levels": ["Workflow Officer"], "separate_qc_maker": True}),
            ("Disbursal", "POSTOPS", True, 1.0, {"eligible_levels": ["Workflow Officer"], "separate_credit_approvers": True}),
            ("QC", "QC", True, 1.0, {"eligible_levels": ["QC Officer"], "separate_postops_maker": True}),
        )
        for stage_code, team_code, auto_assign, weight, conflicts in stage_specs:
            exists = db.execute(select(stage_maps.c.id).where(stage_maps.c.stage_code == stage_code,
                stage_maps.c.team_id == team_ids[team_code], stage_maps.c.status == "ACTIVE",
                stage_maps.c.effective_to.is_(None))).scalar_one_or_none()
            if not exists:
                db.execute(stage_maps.insert().values(stage_code=stage_code, team_id=team_ids[team_code],
                    weight=weight, auto_assign=auto_assign, conflict_rules=conflicts,
                    effective_from=now.date(), status="ACTIVE"))
                SEED_COUNTS["created"] += 1
    with database("customer").begin() as db:
        customers = table("customer", "customers")
        customer_ids = [
            find_or_add(db, customers, ("customer_code",), customer_code=f"DEMO{index:03}",
                        full_name=name, mobile=f"+9190000000{index:02}",
                        email=f"demo{index}@example.test", customer_type="INDIVIDUAL", created_at=now)["id"]
            for index, name in enumerate(("Demo Customer", "Demo Retail Applicant", "Demo Business Applicant"), 1)
        ]
    # Seed snapshots are distributed through the same versioned branch event as
    # the live Identity API; the LOS module owns and updates its local reference.
    identity_branches = table("identity", "branches")
    with database("identity").connect() as db:
        branch_rows = db.execute(select(identity_branches)).mappings().all()
    for branch in branch_rows:
        event_bus.publish(BRANCH_CHANGED, BRANCH_CHANGED_VERSION, BranchChangedV1(
            branch_id=branch["id"], branch_code=branch["branch_code"], name=branch["name"], status=branch["status"],
        ))
    with database("los").begin() as db:
        products, cases, requirements, summary = (table("los", name) for name in (
            "product_versions", "application_details", "loan_requirement", "los_summary"
        ))
        checklist = table("los", "project_checklist")
        for position, (key, area, title, definition, status, blocking) in enumerate(PROJECT_CHECKLIST, 1):
            find_or_add(
                db, checklist, ("checklist_key",), checklist_key=key, area=area,
                title=title, definition_of_done=definition, status=status,
                is_blocking=blocking, sort_order=position, created_at=now,
            )
        # The migration seeds all approved-catalog placeholders, including the
        # two requested LAP variants. Demo applications must point at those
        # unpublished versions instead of creating a second published catalog.
        version_ids = {}
        for sub_product in ("STANDARD", "NORMAL", "SECURED_BULLET"):
            version_ids[("LAP_MORTGAGE", sub_product)] = db.execute(select(products.c.id).where(
                products.c.product_code == "LAP_MORTGAGE",
                products.c.sub_product_code == sub_product,
                products.c.version == 1,
            )).scalar_one()
        for index, (branch, creator, source, stage) in enumerate((
            (1, "SM001", "SM001", "Sales"),
            (1, "BM001", "SM001", "Pre-Ops"),
            (1, "SM001", "SM001", "Pre-Ops"),
            (2, "SM002", "SM002", "Sales"),
            (2, "BM001", "SM002", "Pre-Ops"),
        )):
            user_id, role_id = employees[creator]
            created = now - timedelta(days=index)
            record = find_or_add(db, cases, ("application_number",),
                                 application_number=f"APP-DEMO-{index + 1:03}",
                                 customer_id=customer_ids[index % len(customer_ids)], user_id=user_id,
                                 sourced_by_user_id=employees[source][0], branch_id=branch,
                                 role_id=role_id, created_at=created)
            find_or_add(db, requirements, ("application_id",), application_id=record["id"],
                        product_version_id=version_ids[("LAP_MORTGAGE", ("STANDARD", "NORMAL")[index % 2])],
                        requested_amount=200000 + index * 75000, tenure_months=24, product_fields={})
            sales = stage == "Sales"
            find_or_add(db, summary, ("application_id",), application_id=record["id"], stage=stage,
                        sub_stage="Application Entry" if sales else "Document Scrutiny",
                        status="Draft" if sales else "Submitted",
                        assignee_user_id=user_id if sales else employees["PREOPS001"][0],
                        stage_entered_at=created)
            if not sales and branch == 1:
                allocation_assignments = table("los", "allocation_assignments")
                already_allocated = db.execute(select(allocation_assignments.c.id).where(
                    allocation_assignments.c.application_id == record["id"],
                    allocation_assignments.c.stage_code == "Pre-Ops",
                    allocation_assignments.c.status == "OPEN")).scalar_one_or_none()
                if not already_allocated:
                    db.execute(allocation_assignments.insert().values(application_id=record["id"],
                        stage_code="Pre-Ops", team_id=team_ids["PREOPS"],
                        assigned_user_id=employees["PREOPS001"][0], assigned_at=created,
                        status="OPEN", assignment_kind="SEED", remarks="Uneven development demo load"))
        # Isolated Credit Appraisal demo case for the Credit Analyst login.
        # It is created once in dev/test and is never used to overwrite a live case.
        personal_version = db.execute(select(products.c.id).where(
            products.c.product_code == "PERSONAL_EMPLOYEE",
            products.c.sub_product_code == "STANDARD",
            products.c.version == 1)).scalar_one_or_none()
        if personal_version:
            credit_state = table("los", "credit_workflow_state")
            credit_assignments = table("los", "credit_assignments")
            application_sections = table("los", "application_sections")
            demo_number = "APP-CAM-DEMO-001"
            existing_demo = db.execute(select(cases.c.id).where(
                cases.c.application_number == demo_number)).scalar_one_or_none()
            if existing_demo is None:
                analyst_id = credit_test_user_ids["CREDITANALYST001"]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                demo = db.execute(cases.insert().values(application_number=demo_number,
                    customer_id=customer_ids[0], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                demo_id = demo.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=demo_id,
                    product_version_id=personal_version, requested_amount=300000,
                    tenure_months=24, purpose="Personal expenses", product_fields={}))
                db.execute(summary.insert().values(application_id=demo_id, stage="Credit",
                    sub_stage="CAM (Credit Appraisal Memo)", status="Assigned",
                    assignee_user_id=analyst_id, stage_entered_at=created))
                credit_state = table("los", "credit_workflow_state")
                db.execute(credit_state.insert().values(application_id=demo_id,
                    assigned_analyst_id=analyst_id, priority="NORMAL", tat_started_at=created,
                    tat_due_at=created + timedelta(hours=24), tat_paused_at=None, tat_breached=False,
                    step_state={"CAM (Credit Appraisal Memo)": "In Progress",
                        "Deviations": "Pending", "Recommendation": "Pending", "Credit Approval": "Pending"},
                    updated_at=created))
                credit_assignments = table("los", "credit_assignments")
                db.execute(credit_assignments.insert().values(application_id=demo_id,
                    analyst_id=analyst_id, assigned_by=credit_test_user_ids["CREDITMGR001"],
                    allocation_type="MANUAL", reason="Development CAM demo case",
                    workload_snapshot={"analyst_id": analyst_id, "branch_id": 1}, assigned_at=created))
                application_sections = table("los", "application_sections")
                demo_sections = {
                    "borrower": {"full_name": "Demo CAM Applicant", "date_of_birth": "1992-08-15",
                        "residential_address": "Branch 1, Demo Residence"},
                    "employment_income": {"employer_name": "Demo Employer Pvt Ltd", "employer_type": "Salaried",
                        "employment_type": "Salaried", "employment_months": 36, "gross_salary": 60000,
                        "net_salary": 52000, "other_income": 0, "existing_emis": 5000,
                        "salary_bank_name": "Demo Bank"},
                    "bureau": {"summary": {"score": 745, "active_loans": [], "dpd": [],
                        "enquiries": [], "written_off": False, "settled": False}},
                }
                for section_code, payload in demo_sections.items():
                    db.execute(application_sections.insert().values(application_id=demo_id,
                        section_code=section_code, payload=payload, completion_status="COMPLETE",
                        updated_by=creator_id, updated_at=created))
            foir_demo_number = "APP-CAM-DEMO-FOIR-001"
            existing_foir_demo = db.execute(select(cases.c.id).where(
                cases.c.application_number == foir_demo_number)).scalar_one_or_none()
            if existing_foir_demo is None:
                analyst_id = credit_test_user_ids["CREDITANALYST001"]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                foir_demo = db.execute(cases.insert().values(application_number=foir_demo_number,
                    customer_id=customer_ids[0], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                foir_demo_id = foir_demo.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=foir_demo_id,
                    product_version_id=personal_version, requested_amount=300000,
                    tenure_months=24, purpose="Development CAM FOIR test", product_fields={}))
                db.execute(summary.insert().values(application_id=foir_demo_id, stage="Credit",
                    sub_stage="CAM (Credit Appraisal Memo)", status="Assigned",
                    assignee_user_id=analyst_id, stage_entered_at=created))
                db.execute(credit_state.insert().values(application_id=foir_demo_id,
                    assigned_analyst_id=analyst_id, priority="NORMAL", tat_started_at=created,
                    tat_due_at=created + timedelta(hours=24), tat_paused_at=None, tat_breached=False,
                    step_state={"CAM (Credit Appraisal Memo)": "In Progress",
                        "Deviations": "Pending", "Recommendation": "Pending", "Credit Approval": "Pending"},
                    updated_at=created))
                db.execute(credit_assignments.insert().values(application_id=foir_demo_id,
                    analyst_id=analyst_id, assigned_by=credit_test_user_ids["CREDITMGR001"],
                    allocation_type="MANUAL", reason="Development CAM high FOIR demo case",
                    workload_snapshot={"analyst_id": analyst_id, "branch_id": 1}, assigned_at=created))
                foir_sections = {
                    "borrower": {"full_name": "Demo High FOIR Applicant", "date_of_birth": "1992-08-15",
                        "residential_address": "Branch 1, Demo Residence"},
                    "employment_income": {"employer_name": "Demo Employer Pvt Ltd", "employer_type": "Salaried",
                        "employment_type": "Salaried", "employment_months": 12, "gross_salary": 30000,
                        "net_salary": 28000, "other_income": 0, "existing_emis": 18000,
                        "salary_bank_name": "Demo Bank"},
                    "bureau": {"summary": {"score": 650, "active_loans": [], "dpd": [],
                        "enquiries": [], "written_off": False, "settled": False}},
                }
                for section_code, payload in foir_sections.items():
                    db.execute(application_sections.insert().values(application_id=foir_demo_id,
                        section_code=section_code, payload=payload, completion_status="COMPLETE",
                        updated_by=creator_id, updated_at=created))

            # One read-to-approve demo is seeded at each configured approval
            # level. These synthetic cases are development/test only and are
            # never used to overwrite a live application.
            approvals = table("los", "credit_approval_chain")
            demo_appraisals = table("los", "credit_appraisals")
            demo_decisions = table("los", "credit_decisions")
            approval_demos = (
                ("APP-CREDIT-APPROVAL-CM-001", 250000, ["CREDIT_MANAGER"]),
                ("APP-CREDIT-APPROVAL-REGIONAL-001", 250000, ["CREDIT_MANAGER", "REGIONAL_CREDIT"]),
                ("APP-CREDIT-APPROVAL-CCO-001", 250000, ["CREDIT_MANAGER", "REGIONAL_CREDIT", "CHIEF_CREDIT_OFFICER"]),
            )
            approval_chain_data = []
            for app_number, amount, roles_needed in approval_demos:
                already = db.execute(select(cases.c.id).where(cases.c.application_number == app_number)).scalar_one_or_none()
                if already is not None:
                    continue
                analyst_id = credit_test_user_ids["CREDITANALYST002"]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                result = db.execute(cases.insert().values(application_number=app_number,
                    customer_id=customer_ids[0], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                approval_id = result.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=approval_id,
                    product_version_id=personal_version, requested_amount=amount, tenure_months=24,
                    purpose="Development Credit Approval review", product_fields={}))
                db.execute(summary.insert().values(application_id=approval_id, stage="Credit",
                    sub_stage="Credit Approval", status="Awaiting Credit Approval",
                    assignee_user_id=analyst_id, stage_entered_at=created))
                db.execute(credit_state.insert().values(application_id=approval_id,
                    assigned_analyst_id=analyst_id, priority="NORMAL", tat_started_at=created,
                    tat_due_at=created + timedelta(hours=24), tat_paused_at=None, tat_breached=False,
                    step_state={"CAM (Credit Appraisal Memo)":"Pending",
                        "Deviations":"Pending","Recommendation":"Pending","Credit Approval":"In Progress"},
                    updated_at=created))
                db.execute(application_sections.insert().values(application_id=approval_id,
                    section_code="borrower", payload={"full_name":"Demo Credit Approval Applicant",
                        "date_of_birth":"1990-01-01","residential_address":"Branch 1, Demo Residence"},
                    completion_status="COMPLETE", updated_by=creator_id, updated_at=created))
                db.execute(application_sections.insert().values(application_id=approval_id,
                    section_code="employment_income", payload={"employer_name":"Demo Employer Pvt Ltd",
                        "employer_type":"Salaried","net_salary":70000,"existing_emis":5000},
                    completion_status="COMPLETE", updated_by=creator_id, updated_at=created))
                memo_pdf = _minimal_pdf(["Ayodhya Finance - Credit Appraisal Memo", app_number,
                    "Demo applicant", f"Recommended amount: INR {amount}", "Seeded approval-chain demonstration"])
                app_result = db.execute(demo_appraisals.insert().values(application_id=approval_id, version=1,
                    original_values={"monthly_salary":70000,"declared_obligations":5000},
                    assessed_values={"monthly_salary":70000,"declared_obligations":5000},
                    bank_analysis={"average_balance":50000,"salary_credit_count":6,"salary_credit_average":70000,"bounce_count":0,"emi_debits":5000},
                    bureau_summary={"score":750,"active_loan_count":0,"overdue_amount":0},
                    eligibility={"rules":[{"rule_code":"FOIR_MAX","actual_value":20,"threshold":50,"passed":True}],"policy_version":"DEMO"},
                    recommendation={"decision":"APPROVE","amount":str(amount),"tenure_months":24,"annual_rate_pct":"26"},
                    credit_memo={"risks":["Seeded demonstration case"],"mitigants":["Manual reviewer assessment"]},
                    comments=[],status="SUBMITTED",created_by=analyst_id,created_at=created,
                    memo_pdf=memo_pdf,memo_pdf_sha256=__import__("hashlib").sha256(memo_pdf).hexdigest()))
                appraisal_id = app_result.inserted_primary_key[0]
                if roles_needed[-1] != "CREDIT_MANAGER":
                    deviations_table = table("los", "credit_deviations")
                    db.execute(deviations_table.insert().values(application_id=approval_id,appraisal_id=appraisal_id,
                        rule_code="DEMO_AUTHORITY_ROUTE",deviation_type="DEMO",actual_value="Demo deviation",
                        policy_value="Review required",reason_code="DEMO_APPROVED",mitigant="Seeded approved deviation for approval chain demo",
                        approver_role=roles_needed[-1],status="APPROVED",maker_id=analyst_id,
                        checker_id=credit_test_user_ids["CREDITMGR001"],checker_comment="Development demo only",
                        created_at=created,updated_at=created))
                db.execute(demo_decisions.insert().values(application_id=approval_id, decision_type="RECOMMENDATION",
                    version=1, decision="APPROVE", payload={"remarks":"Seeded recommendation for approval flow","appraisal_id":appraisal_id},
                    status="APPROVED", maker_id=analyst_id, created_at=created))
                for level_index, role_code in enumerate(roles_needed, start=1):
                    status = "APPROVED" if level_index < len(roles_needed) else "PENDING"
                    decided_by = None
                    decided_at = None
                    decision = None
                    if status == "APPROVED":
                        decided_by = credit_test_user_ids["CREDITMGR001"] if role_code=="CREDIT_MANAGER" else credit_test_user_ids["REGIONALCREDIT001"]
                        decided_at = created - timedelta(hours=1)
                        decision = "APPROVE"
                    inserted_chain = db.execute(approvals.insert().values(application_id=approval_id,
                        chain_version=1,level_order=level_index,role_code=role_code,status=status,
                        assigned_to=None,started_at=created-timedelta(hours=2) if level_index>1 else created,
                        decided_by=decided_by,decided_at=decided_at,decision=decision,remarks="Seeded approval demo" if decision else None,
                        details={"required_role":roles_needed[-1],"amount_role":roles_needed[-1]}))
                    approval_chain_data.append({"id":inserted_chain.inserted_primary_key[0],"application_id":approval_id,
                        "role":role_code,"status":status})

            # A clean Pre-Ops practice case deliberately waits for consent at
            # KYC. It carries no completed KYC checks and belongs to PREOPS001.
            kyc_demo_number = "APP-PREOPS-KYC-DEMO-001"
            existing_kyc_demo = db.execute(select(cases.c.id).where(
                cases.c.application_number == kyc_demo_number)).scalar_one_or_none()
            if existing_kyc_demo is None:
                preops_user_id = employees["PREOPS001"][0]
                creator_id, creator_role_id = employees["SM001"]
                created = now
                allocation_assignments = table("los", "allocation_assignments")
                result = db.execute(cases.insert().values(application_number=kyc_demo_number,
                    customer_id=customer_ids[1], user_id=creator_id, sourced_by_user_id=creator_id,
                    branch_id=1, role_id=creator_role_id, created_at=created))
                kyc_demo_id = result.inserted_primary_key[0]
                db.execute(requirements.insert().values(application_id=kyc_demo_id,
                    product_version_id=personal_version, requested_amount=150000, tenure_months=24,
                    purpose="Pre-Ops KYC practice", product_fields={}))
                db.execute(summary.insert().values(application_id=kyc_demo_id, stage="Pre-Ops",
                    sub_stage="KYC Verification", status="In Progress", assignee_user_id=preops_user_id,
                    stage_entered_at=created))
                db.execute(application_sections.insert().values(application_id=kyc_demo_id,
                    section_code="borrower", payload={"full_name":"Demo KYC Practice Applicant",
                        "date_of_birth":"1992-08-15", "current_address":"Branch 1, KYC Practice Residence"},
                    completion_status="INCOMPLETE", updated_by=creator_id, updated_at=created))
                preops_state = table("los", "preops_case_state")
                db.execute(preops_state.insert().values(application_id=kyc_demo_id,
                    kyc_consent={}, kyc_results={}, screening={}, completed_steps=[], step_state={},
                    updated_by=preops_user_id, updated_at=created))
                db.execute(allocation_assignments.insert().values(application_id=kyc_demo_id,
                    stage_code="Pre-Ops", team_id=team_ids["PREOPS"], assigned_user_id=preops_user_id,
                    assigned_at=created, status="OPEN", assignment_kind="SEED",
                    remarks="Development/test KYC practice case"))
                print(f"KYC practice case: {kyc_demo_number} · id={kyc_demo_id} · assigned to PREOPS001")
            else:
                print(f"KYC practice case: {kyc_demo_number} · id={existing_kyc_demo} · existing case retained")
        allocation_assignments = table("los", "allocation_assignments")
        credit_state = table("los", "credit_workflow_state")
        for item in db.execute(select(cases.c.id, summary.c.assignee_user_id, summary.c.stage).select_from(
            cases.join(summary, summary.c.application_id == cases.c.id)
        ).where(summary.c.stage == "Credit", summary.c.assignee_user_id.is_not(None))).mappings():
            exists = db.execute(select(allocation_assignments.c.id).where(
                allocation_assignments.c.application_id == item["id"],
                allocation_assignments.c.stage_code == "Credit", allocation_assignments.c.status == "OPEN"
            )).scalar_one_or_none()
            if not exists:
                db.execute(allocation_assignments.insert().values(application_id=item["id"],
                    stage_code="Credit", team_id=team_ids["CREDIT"], assigned_user_id=item["assignee_user_id"],
                    assigned_at=now, status="OPEN", assignment_kind="SEED",
                    remarks="Seeded Credit workload example"))
        _reconcile_seeded_preops_completion_states(db, cases, now)
        for app_number in ("APP-CAM-DEMO-001", "APP-PREOPS-KYC-DEMO-001"):
            demo_id = db.execute(select(cases.c.id).where(cases.c.application_number == app_number)).scalar_one_or_none()
            if demo_id is not None:
                print(f"Seed case: {app_number} · id={demo_id}")
        # A branch-scoped Application-stage lead for the Hyderabad BM menu and
        # case-visibility smoke check. Reconcile by stable lead number only.
        app_stage_cases = table("los", "application_stage_cases")
        bm_hyd_id, _ = employees["DEMO_BM_HYD"]
        bm_case_number = "LD-BM-HYD-DEMO-001"
        bm_case = db.execute(select(app_stage_cases).where(
            app_stage_cases.c.lead_number == bm_case_number)).mappings().one_or_none()
        if bm_case is None:
            stage_steps = {"Lead Registration":"In Progress"}
            insert_result = db.execute(app_stage_cases.insert().values(
                lead_number=bm_case_number, application_number=None,
                branch_id=5, branch_name_snapshot="Hyderabad",
                sourcing_employee_id=bm_hyd_id, sourcing_employee_name_snapshot="Demo BM - Hyderabad",
                sourcing_employee_code_snapshot="DEMO_BM_HYD", sourcing_employee_role_snapshot="BM",
                product_code="PERSONAL_EMPLOYEE", sub_product_code="STANDARD",
                customer_name="Hyderabad BM Practice Applicant", mobile="9000000105", pan=None,
                email=None, date_of_birth=date(1992, 8, 15), requested_amount=150000,
                tenure_months=24, loan_purpose="Development BM menu practice", source="walk-in",
                stage="Application", step="Lead Registration", status="Lead", step_state=stage_steps,
                payload={}, sales_locked=False, created_by=bm_hyd_id, created_at=now, updated_at=now))
            bm_case_id = insert_result.inserted_primary_key[0]
            print(f"Hyderabad BM practice lead: {bm_case_number} · id={bm_case_id} · DEMO_BM_HYD")
        else:
            print(f"Hyderabad BM practice lead: {bm_case_number} · id={bm_case['id']} · existing case retained")
    print("Development sample data ready.")


def seed():
    """Run idempotent module seed transactions and always print reconciliation."""
    SEED_COUNTS.update(created=0, updated=0, skipped=0)
    try:
        _seed_all()
    finally:
        print("Seed summary: " + ", ".join(f"{key}={value}" for key, value in SEED_COUNTS.items()))
        print("Demo login accounts (employee code; password is DEMO_EMPLOYEE_PASSWORD):")
        for code in ("SUPER01", "SM001", "SM003", "BM001", "DEMO_BM_HYD", "PREOPS001", "PREOPS002", "PREOPS003",
                     "CREDITMGR001", "CREDITMGR002", "CREDITANALYST001", "CREDITANALYST002",
                     "CREDITANALYST003", "REGIONALCREDIT001", "REGIONALCREDIT002", "CCO001",
                     "SANCTION001", "SANCTION002", "SANCTION003", "POSTOPS001", "POSTOPS002",
                     "POSTOPS003", "DEMO_WORKFLOW001", "DISBURSEMENT001", "QC001", "QC002"):
            email, _ = deterministic_employee_contact(code)
            print(f"  {code} · {email}")
        print("Demo workflow cases (existing cases are retained):")
        print("  APP-CAM-DEMO-001 · Credit Appraisal demo (existing)")
        print("  APP-PREOPS-KYC-DEMO-001 · KYC practice · PREOPS001")
        print("  LD-BM-HYD-DEMO-001 · Hyderabad BM Application-stage practice · DEMO_BM_HYD")


if __name__ == "__main__":
    seed()
