"""Populate a local database with synthetic employee, customer and LOS records."""

import os
import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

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
        for code, role, branches, email, mobile in (
            ("SM001", "SM", (1,), "sm@example.test", "+910000000001"),
            ("BM001", "BM", (1, 2), "bm@example.test", "+910000000002"),
            ("CREDIT001", "CREDIT", (1, 2), "credit@example.test", "+910000000006"),
            ("SANCTION001", "SANCTION", (1, 2), "sanction@example.test", "+910000000008"),
            ("PRESAN001", "PRESANCTION", (1, 2), "presanction@example.test", "+910000000007"),
            ("PREOPS001", "PREOPS", (1, 2), "preops@example.test", "+910000000003"),
            ("POSTOPS001", "POSTOPS", (1, 2), "postops@example.test", "+910000000009"),
            ("DISBURSEMENT001", "DISBURSEMENT", (1, 2), "disbursement@example.test", "+910000000010"),
            ("QC001", "QC", (1, 2), "qc@example.test", "+910000000011"),
            ("SM002", "SM", (2,), "sm2@example.test", "+910000000004"),
            ("SUPER01", "SUPER_ADMIN", (1, 2), "super@example.test", "+910000000005"),
            ("POLICYMAKER01", "POLICY_MAKER", (1,), "policy.maker@example.test", "+910000000012"),
            ("POLICYAPPROVER01", "POLICY_APPROVER", (1,), "policy.approver@example.test", "+910000000013"),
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
            ("CREDITMGR001", "CREDIT_MANAGER", "Credit Manager", "credit.manager@example.test"),
            ("CREDITMGR002", "CREDIT_MANAGER", "Credit Manager Two", "credit.manager2@example.test"),
            ("CREDITANALYST001", "CREDIT_ANALYST", "Credit Analyst One", "credit.analyst1@example.test"),
            ("CREDITANALYST002", "CREDIT_ANALYST", "Credit Analyst Two", "credit.analyst2@example.test"),
            ("REGIONALCREDIT001", "REGIONAL_CREDIT", "Regional Credit Head", "regional.credit@example.test"),
            ("REGIONALCREDIT002", "REGIONAL_CREDIT", "Regional Credit Head Two", "regional.credit2@example.test"),
            ("CCO001", "CHIEF_CREDIT_OFFICER", "Chief Credit Officer", "cco@example.test"),
        )
        credit_test_user_ids = {}
        for employee_code, role_code, full_name, email in credit_test_users:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=employee["id"], branch_id=1, role_id=role_row["id"])
            credit_test_user_ids[employee_code] = employee["id"]
        manager_role = find_or_add(db, roles, ("code",), code="CREDIT_MANAGER")
        super_admin = db.execute(select(users).where(users.c.employee_code == "SUPER01")).mappings().one_or_none()
        if super_admin:
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                user_id=super_admin["id"], branch_id=1, role_id=manager_role["id"])
        # Synthetic branch officers make the branch -> SM/BM selectors usable in development.
        branch_officers = (
            (3, "DEMO_SM_NLR", "Demo SM - Nellore", "sm.nellore@example.test", "+910000000021", "SM"),
            (3, "DEMO_BM_NLR", "Demo BM - Nellore", "bm.nellore@example.test", "+910000000022", "BM"),
            (4, "DEMO_SM_TPT", "Demo SM - Tirupati", "sm.tirupati@example.test", "+910000000023", "SM"),
            (4, "DEMO_BM_TPT", "Demo BM - Tirupati", "bm.tirupati@example.test", "+910000000024", "BM"),
            (5, "DEMO_SM_HYD", "Demo SM - Hyderabad", "sm.hyderabad@example.test", "+910000000025", "SM"),
            (5, "DEMO_BM_HYD", "Demo BM - Hyderabad", "bm.hyderabad@example.test", "+910000000026", "BM"),
            (6, "DEMO_SM_RJM", "Demo SM - Rajamahendravaram", "sm.rajamahendravaram@example.test", "+910000000027", "SM"),
            (6, "DEMO_BM_RJM", "Demo BM - Rajamahendravaram", "bm.rajamahendravaram@example.test", "+910000000028", "BM"),
            (7, "DEMO_SM_KKD", "Demo SM - Kakinada", "sm.kakinada@example.test", "+910000000029", "SM"),
            (7, "DEMO_BM_KKD", "Demo BM - Kakinada", "bm.kakinada@example.test", "+910000000030", "BM"),
            (8, "DEMO_SM_VJA", "Demo SM - Vijayawada", "sm.vijayawada@example.test", "+910000000031", "SM"),
            (8, "DEMO_BM_VJA", "Demo BM - Vijayawada", "bm.vijayawada@example.test", "+910000000032", "BM"),
        )
        for branch_id, employee_code, full_name, email, mobile, role_code in branch_officers:
            role_row = find_or_add(db, roles, ("code",), code=role_code)
            employee = find_or_add_employee(db, users, employee_code, full_name, password, password_hash)
            employees[employee_code] = (employee["id"], role_row["id"])
            find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                        user_id=employee["id"], branch_id=branch_id, role_id=role_row["id"])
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
                    step_state={"Credit Allocation": "Completed", "CAM (Credit Appraisal Memo)": "In Progress",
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
                    step_state={"Credit Allocation": "Completed", "CAM (Credit Appraisal Memo)": "In Progress",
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
                    step_state={"Credit Allocation":"Completed","CAM (Credit Appraisal Memo)":"Completed",
                        "Deviations":"Completed","Recommendation":"Completed","Credit Approval":"In Progress"},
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
    print("Development sample data ready.")


def seed():
    """Run idempotent module seed transactions and always print reconciliation."""
    SEED_COUNTS.update(created=0, updated=0, skipped=0)
    try:
        _seed_all()
    finally:
        print("Seed summary: " + ", ".join(f"{key}={value}" for key, value in SEED_COUNTS.items()))
        print("Demo login accounts (employee code; password is DEMO_EMPLOYEE_PASSWORD):")
        for code in ("SUPER01", "SM001", "BM001", "PREOPS001", "CREDITMGR001", "CREDITMGR002",
                     "CREDITANALYST001", "CREDITANALYST002", "REGIONALCREDIT001",
                     "REGIONALCREDIT002", "CCO001"):
            email, _ = deterministic_employee_contact(code)
            print(f"  {code} · {email}")


if __name__ == "__main__":
    seed()
