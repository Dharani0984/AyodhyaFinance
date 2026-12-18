# Ayodhya Finance

## Modular monolith boundaries

The runtime is being moved one module at a time while preserving the existing
React routes and API payloads. The completed boundaries include `identity_org`, `masters`, `notification`, `audit`, `product_policy`, `documents`, and `insurance`.
Legacy
Identity, Customer and LOS database URLs remain supported during this
backward-compatible transition; the identity migration now uses `identity_`
table names. Do not treat the not-yet-migrated modules as completed boundaries.

| Module | Current table ownership | Public functions | Events published / consumed |
|---|---|---|---|
| `identity_org` | `identity_users`, `identity_roles`, `identity_user_branch_roles`, `identity_branches`, `identity_role_permission`, `identity_org_bulk_imports` | `Actor`, `branch_access`, `create_router`, `current_actor`, `has_role`, `identify`, `require_access_admin`, `require_master_role`, `require_super_admin`, `role_codes` | Publishes `identity.branch.changed` v1; consumes none |
| `product_policy` | `product_policy_products`, `product_policy_charges`, `product_policy_charge_mappings`, `product_policy_policies`, `product_policy_decisions` | `calculate_application_fees`, `calculate_schedule`, `calculate_stage_tat`, `check_eligibility`, `get_product`, `publish_snapshot`, `record_decision` | Consumes `product_policy.snapshot.updated` v1; publishes `product_policy.decision.recorded` v1 |
| `los` | Existing case, customer snapshot, application, document, query, stage history, workflow, sanction and project-checklist tables remain in the legacy LOS schema; module migration is pending | `handle_branch_changed_v1` (event handler) | Consumes `identity.branch.changed` v1 to update its local branch snapshot; publishes none |
| `documents` | `documents_template_versions`, `documents_pack_versions`, `documents_pack_items`, `documents_stamp_duty_rules`, `documents_stamp_certificates`, `documents_signing_sessions`, `documents_signers`, `documents_fallback_reviews` | `create_router`, `is_application_pack_signed` | Emits pack, template, e-stamp and signing audit records; provider work uses `integration_adapter.public` MOCK calls |
| `insurance` | `insurance_insurers`, `insurance_plans`, `insurance_premium_rates`, `insurance_form_mappings`, `insurance_elections`, `insurance_submissions`, `insurance_certificates`, `insurance_remittances` | `create_router` | Emits plan, election, mapping and insurer submission audit records; insurer submission uses `integration_adapter.public` MOCK calls |
| `audit` | `audit_events`, `audit_pending_changes`; legacy identity access-audit rows are count-verified before removal | `create_pending_change`, `decide_pending_change`, `get_pending_change`, `list_events`, `make_event`, `publish_event`, `subscribe_audit_consumer` | Consumes `audit.event.recorded` v1 |
| `notification` | `notification_templates`, `notification_audit_events`, `notification_deliveries` | `create_router`, `consume_notification_requested` | Consumes `notification.requested` v1; publishes `notification.audit.recorded` v1 |
| `masters` | `masters_vendors`, `masters_vendor_branches`, `masters_vendor_cities`, `masters_banks`, `masters_lenders`, `masters_states`, `masters_cities`, `masters_pincodes`, `masters_branch_serviceability`, `masters_reason_codes`, `masters_holidays`, `masters_weekly_offs`, `masters_working_hours`, `masters_audit_events`, `masters_bulk_imports` | `add_working_hours`, `create_router`, `get_bank_by_ifsc`, `get_city_by_pincode`, `get_lender`, `get_reason_code`, `get_vendor`, `is_working_day` | Publishes `masters.audit.recorded` v1 |

Cross-module imports inside `backend/app/modules` are checked by
`tests/test_architecture_boundaries.py`; imports are allowed only from another
module's `public.py`. `backend/ayodhya/api.py` is the composition root: it wires
routers and the in-process event bus. The branch event contract lives in
`backend/app/shared/events/contracts.py`. The bus has the same `subscribe` and
`publish` interface intended for a later Redis Streams adapter.

Identity table prefix migration is incremental: existing rows and IDs are
renamed in place by identity migration `0005_identity_table_prefixes`. Audit
copies and verifies legacy access-log rows before removing the identity copy.
Product-policy copies catalog snapshots into its own DB while retaining the
legacy source for current catalog writers. Masters
and notification each have their own migration folder and Alembic version
table; their URLs default to the current LOS schema unless
`MASTERS_DATABASE_URL` or `NOTIFICATION_DATABASE_URL` is set. Seed geography and
2026 general holidays with `PYTHONPATH=backend python -m app.modules.masters.seed`.
Seed calendar entries are marked `needs_review=true`; calendar helpers ignore
those entries until an administrator reviews them. Generate
`MASTER_ENCRYPTION_KEY` with Fernet before creating vendor bank details; APIs
return masked values and persist only encrypted bank JSON. Configure
`AUDIT_DATABASE_URL` and `PRODUCT_POLICY_DATABASE_URL` for their dedicated databases.

Use `make up`, `make down`, `make test`, `make migrate`, and `make lint` from
the repository root. Docker Compose starts the app, MySQL, Redis, Celery worker,
and the React development server.
Set `MASTER_ENCRYPTION_KEY` to a generated Fernet key before using vendor bank
fields.

### Support master APIs

Support master routes require the existing staff session and Admin/Super Admin
role. Notification template writes allow Policy Maker; approval/rejection allow
Policy Approver, and the maker cannot check their own version.

| Area | Routes | Notes |
|---|---|---|
| Master CRUD | `GET/POST /api/masters/{vendors|banks|lenders|states|cities|pincodes|branch_serviceability|reason_codes|holidays|weekly_offs|working_hours}`; `GET/PUT/DELETE /api/masters/{resource}/{id}` | Search and pagination; soft-delete and effective dates |
| Pincode | `GET /api/masters/pincode/{pincode}` | City/state lookup includes review status |
| Calendar | `GET /api/masters/calendar/is-working-day?day=YYYY-MM-DD&branch_id=…`; `GET /api/masters/calendar/add-working-hours?start=…&hours=…&branch_id=…` | Uses reviewed holidays, weekly offs, and working windows |
| Vendor/Pincode bulk | `GET /api/masters/bulk/{vendors|pincodes}/template.xlsx`; `POST /api/masters/bulk/{vendors|pincodes}/dry-run`; `POST /api/masters/bulk/{vendors|pincodes}/commit?batch_id=…` | Dry-run returns per-row errors; commit is limited to the dry-run creator |
| Master audit | `GET /api/masters/audit-events` | Changes are persisted and publish audit events |
| Notification templates | `GET/POST /api/notification/templates`; `GET/PUT/DELETE /api/notification/templates/{id}`; `POST /{id}/approve`, `POST /{id}/reject` | Versioned with maker-checker approval |

`notification.requested` events are recorded in a mock queue only. External SMS,
WhatsApp, and email delivery is not configured.

React, FastAPI services and MySQL. Each service owns its database and migration history.

## LOS schema

Set LOS_DATABASE_URL to a MySQL SQLAlchemy URL for a provisioned LOS database.
Install backend/services/los/requirements.txt and run Alembic from backend/services/los.

- Inspect planned SQL with `alembic upgrade head --sql`.
- Apply to an isolated development database with `alembic upgrade head`.
- Check the revision with `alembic current`.

The initial downgrade removes its tables and their data. Test it on a disposable database.

Employee, role, branch and customer identifiers reference records owned by their
respective services. The LOS write API will validate those references. Application
timestamps are stored as UTC. Each loan requirement references a product version so
subsequent configuration versions can be published independently.

Identity and Customer have independent Alembic configurations under
backend/services/identity and backend/services/customer. Use IDENTITY_DATABASE_URL and
CUSTOMER_DATABASE_URL respectively. All three use the same migration dependencies.


### Document packs and credit-life

Documents and credit-life data are stored in their own `ayodhya_documents` and
`ayodhya_insurance` schemas. The initial migration seeds only versioned DRAFT
metadata for the PERSONAL / EMPLOYEE pack codes (LD-01 through LD-14, with
LD-07 marked internal) and a DRAFT Kotak Complete Cover Group Plan. It does not
seed legal wording, premium rates, stamp-duty values, master-policy numbers or
customer data. Admins must upload approved English/Telugu wording, form mappings,
policy details and effective-dated rates through the APIs before generation can
pass validation. This is required because the available membership PDF is a
filled flattened sample and the requested Loan_Agreement.pdf was not available in
the workspace.

Ops routes include `GET /api/documents/templates`, `POST /api/documents/templates`,
`POST /api/documents/templates/{id}/approve`,
`POST /api/documents/applications/{id}/packs/generate`, pack list/detail/download,
`POST /api/documents/applications/{id}/packs/{pack_id}/stamp`, and a signing-session
route that rejects e-sign until successful e-stamp. Insurance routes maintain
plans, rate tables, mapping versions and elections, expose per-application status,
and submit signed forms through the MOCK adapter. Opt-out records a declined
LD-10 election and blocks insurer submission. Health declarations remain pending
until a customer e-sign integration supplies customer-confirmed data; staff APIs
do not accept a health declaration. Provider calls are MOCK only.

## Project layout

- `backend/` contains FastAPI services and their MySQL migrations.
- `frontend/` is the location for the React JS application.

## Run the LOS workflow locally

Use local MySQL 8, copy backend/.env.example to backend/.env,
and enter your local database credentials and a SESSION_SECRET of at least 32
random bytes. Set DEMO_EMPLOYEE_PASSWORD to a local-only password of at least
12 characters. The API, migrations and seed load these values from backend/.env.
The screening flow encrypts the bureau response before saving it. Keep
`INTEGRATION_ADAPTER_ENCRYPTION_KEY` stable. Keep the key in the environment or git-ignored `backend/.env`. For a manual
setup in Windows PowerShell, run the following once only if the key is absent:

```powershell
$key = .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
Add-Content .\backend\.env "INTEGRATION_ADAPTER_ENCRYPTION_KEY=$key"
```

Then restart the API. Never commit the key or replace it after encrypted bureau
data has been saved; a different key cannot decrypt old responses. Hosted
environments should load it from the secret store.
URL-encode reserved characters in a MySQL password when placing it in a database
URL (`@` becomes `%40`, for example), or SQLAlchemy will parse part of it as the
host name.

From the repository root:

```sh
python -m pip install -r backend/requirements.txt
python -m alembic -c backend/services/identity/alembic.ini upgrade head
python -m alembic -c backend/services/customer/alembic.ini upgrade head
python -m alembic -c backend/services/los/alembic.ini upgrade head
python -m alembic -c backend/app/modules/audit/alembic.ini upgrade head
python -m alembic -c backend/app/modules/product_policy/alembic.ini upgrade head
python -m alembic -c backend/app/modules/masters/alembic.ini upgrade head
python -m alembic -c backend/app/modules/notification/alembic.ini upgrade head
python -m alembic -c backend/app/modules/documents/alembic.ini upgrade head
python -m alembic -c backend/app/modules/insurance/alembic.ini upgrade head
PYTHONPATH=backend python -m app.modules.masters.seed
cd backend
python -m ayodhya.seed
python -m uvicorn ayodhya.api:app --reload
```

The LOS migration also creates the persistent Project completion checklist. Run
`python -m ayodhya.seed` after migrations to add the initial LOS, product, LMS,
Accounts, integrations, operations and go-live steps. The checklist is available
from the left navigation after employee sign-in. Any signed-in employee can view
it; only a Super Admin can change status, owner or notes. Statuses are Pending,
In progress, Completed and Blocked. Re-running the seed preserves checklist
updates already saved in the database.

Checklist items marked Completed should have reviewable evidence and an owner
sign-off. Third-party API steps remain pending until provider access, credentials
and successful end-to-end validation are available. The checklist is a delivery
tracker; it does not itself approve a production launch or authorize a loan
disbursement.

The seed can be rerun on the same local databases to fill missing sample rows and refresh the sample product field definitions. Existing employee passwords are preserved. Set RESET_DEMO_PASSWORDS=1 in backend/.env only when you want to reset demo employee passwords. In a separate terminal:

```sh
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open the Vite URL and sign in with employee code `SM001`, email
`sm@example.test`, or mobile `+910000000001` and the password you set. Create a
LAP draft, open its application ID in a new tab and submit it to Pre-Ops.
Refresh the register to see the application in the Pre-Ops count.

The current API runs in one FastAPI process and uses separate Identity, Customer
and LOS databases. CIBIL and bank statement analysis are shown as provider-ready
sections; no bureau score, bank analysis or third-party response is fabricated.
Provider endpoints and credentials must be configured when Ayodhya supplies them.
Uploaded PSR photos and loan documents are saved under backend/storage by default;
set DOCUMENT_STORAGE_PATH to move that folder. Keep it outside source control and
back it up using the organization's approved storage policy.

### Sample employees

New sample accounts use the password supplied via DEMO_EMPLOYEE_PASSWORD.

| Employee code | Role | Branch IDs |
| --- | --- | --- |
| SM001 | Sales Manager | 1 |
| SUPER01 | Super Admin | 1, 2 |
| BM001 | Branch Manager | 1, 2 |
| PREOPS001 | Pre-Ops | 1, 2 |
| SM002 | Sales Manager | 2 |
| CREDIT001 | Credit | 1, 2 |
| CREDITMGR001 | Credit Manager | 1 |
| CREDITMGR002 | Credit Manager Two | 1 |
| CREDITANALYST001 | Credit Analyst | 1 |
| CREDITANALYST002 | Credit Analyst | 1 |
| REGIONALCREDIT001 | Regional Credit Head | 1 |
| REGIONALCREDIT002 | Regional Credit Head Two | 1 |
| CCO001 | Chief Credit Officer | 1 |
| PRESAN001 | Pre-Sanction | 1, 2 |
| SANCTION001 | Sanction | 1, 2 |
| POSTOPS001 | Post-Ops | 1, 2 |
| DISBURSEMENT001 | Disbursement | 1, 2 |
| QC001 | Quality Check | 1, 2 |

The Loan Products workbook seeds all twelve products and keeps their versions
unpublished. LAP Normal (EMI) and LAP Secured (Bullet) are separate LAP variants.
The seed creates demo applications against these unpublished products for
workflow testing; those products remain unavailable for new application intake
until a checker approves the product and its mapped charge/document versions.

Open Employee access as SUPER01 to assign or revoke existing employees' branch
roles and view the audit log. Sign in again as the employee to reload their
assigned branches. APIs enforce branch access separately on every request.
All seeded employee accounts, including these Credit test users, use the local
`DEMO_EMPLOYEE_PASSWORD` value. The seed command refuses to create synthetic
accounts unless `ENVIRONMENT` is `dev`, `development`, `test`, or `testing`.
SUPER01 also receives the Credit Manager role in Branch 1 in those environments.
Credit Approval demo users are `CREDITMGR001`, `CREDITMGR002`,
`REGIONALCREDIT001`, `REGIONALCREDIT002`, and `CCO001`; their documented local
password is the value you set in `DEMO_EMPLOYEE_PASSWORD` (the same password is
used for all seeded employees). The approval chain demos are
`APP-CREDIT-APPROVAL-CM-001`, `APP-CREDIT-APPROVAL-REGIONAL-001`, and
`APP-CREDIT-APPROVAL-CCO-001`. They are development/test-only synthetic records.

### Credit Approval authority

Open **Masters → Policies** and select the Personal / Employee product. The
`Credit Approval authority matrix` is an effective-dated product policy. The
migration creates the requested Credit Manager (₹3,00,000), Regional Credit
Head (₹10,00,000), and CCO (above ₹10,00,000) values as a draft. A different
policy approver must approve a draft before it can route real cases. Saved
deviation authority roles raise the required level when they are higher than
the amount level. Every approval action is recorded in the approval-chain,
decision, stage-history, and audit records. Final Credit Approval freezes the
decision and moves to Conditions Review; loan-number generation is a later step.

Super Admins can open **Workflow master** to assign the supported application
sections to each workflow stage, change their display labels/order, configure
PSR sub-menu labels, edit operational sub-stages, and create custom main menus,
sub-menus, and form fields. Custom values are stored in the LOS master and custom
form data is saved per application with the current stage role checks. The same
stage ribbon and section menu design is used from Pre-Ops through QC. Workflow
transitions, application filters and document stage selection read the saved LOS
master. A save is rejected if it would remove a sub-stage still used by a live
application. The supported main-stage/action codes remain fixed so role checks
and approval controls cannot be bypassed by configuration. On an application,
the ribbon quick actions show open-query/rejected-document notifications and an
audit timeline from stage movements, section saves and document events. The gear
menu links Super Admins to workflow, product and employee access/audit setup.

Admins and policy makers/checkers can open **Product masters** to maintain
versioned products, charges and document checklists. Product edits create a new
version. Product intake remains closed until a different checker approves the
product and every mapped charge and document version. Policy rows support
product overrides with `GLOBAL_DEFAULT` fallback; the workbook values and known
Personal/Employee policy values are drafts until separately approved.

Sign in as PREOPS001 and open a submitted case. Enter review remarks and send
it to Credit. Credit, Pre-Sanction and Sanction roles record their respective
decisions. Post-Ops, Disbursement and QC roles can complete downstream actions.
The application records transitions and elapsed stage time. Each uploaded file
is linked to a workflow stage and sub-stage and can be verified by the assigned
stage role.
# Ayodhya Finance LOS · Phase 1 foundation

A single staff dashboard and FastAPI runtime are being delivered in phases. Phase 1 establishes a monorepo layout, MySQL/Redis development infrastructure, authentication/RBAC compatibility, branch-scoped SM/BM administration, the 12-product catalog as unpublished drafts (including the Personal/Employee configuration), and a versioned policy master with maker-checker controls.

## Monorepo map

```text
backend/                 Existing FastAPI runtime and database migrations
frontend/                React/Vite staff dashboard
services/identity_org/   Identity and organization ownership boundary
services/product_config/ Product catalog ownership boundary
services/policy_master/  Versioned policy ownership boundary
gateway/                 Current ASGI gateway facade; service extraction target
shared/python/           Shared event contracts and role vocabulary
infra/                   Docker Compose, images and MySQL bootstrap
```

The gateway currently imports the compatible API runtime under `backend/ayodhya`. This lets the team ship useful functionality without breaking the existing screens while later phases extract services behind the same gateway routes.

## Local start (Windows PowerShell)

From repository root, use the repository virtual environment (create it if absent):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -r backend\services\los\requirements.txt
$env:IDENTITY_DATABASE_URL = "mysql+pymysql://root:YOUR_PASSWORD@127.0.0.1:3306/ayodhya_identity"
$env:CUSTOMER_DATABASE_URL = "mysql+pymysql://root:YOUR_PASSWORD@127.0.0.1:3306/ayodhya_customer"
$env:LOS_DATABASE_URL = "mysql+pymysql://root:YOUR_PASSWORD@127.0.0.1:3306/ayodhya_los"
$env:AUDIT_DATABASE_URL = "mysql+pymysql://root:YOUR_PASSWORD@127.0.0.1:3306/ayodhya_audit"
$env:PRODUCT_POLICY_DATABASE_URL = "mysql+pymysql://root:YOUR_PASSWORD@127.0.0.1:3306/ayodhya_product_policy"
$env:INTEGRATION_ADAPTER_DATABASE_URL = "mysql+pymysql://root:YOUR_PASSWORD@127.0.0.1:3306/ayodhya_integration_adapter"
$env:SESSION_SECRET = "replace-with-at-least-32-random-bytes-before-use"
$env:DEMO_EMPLOYEE_PASSWORD = "ChooseADevPassword123!"
.\.venv\Scripts\python.exe -m alembic -c backend\services\identity\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\services\customer\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\services\los\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\app\modules\audit\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\app\modules\product_policy\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\app\modules\integration_adapter\alembic.ini upgrade head
Set-Location backend
..\.venv\Scripts\python.exe -m ayodhya.seed
..\.venv\Scripts\python.exe -m uvicorn ayodhya.api:app --reload --port 8000
```

The Integration Adapter uses its own `ayodhya_integration_adapter` database.
Keep `INTEGRATION_ADAPTER_DATABASE_URL` in `backend/.env` for the API runtime;
the migration script's process environment alone does not configure a separately
started FastAPI process. Restart FastAPI after changing `.env` or applying its
migration. If the negative-list API returns HTTP 503, check that URL and confirm
the Integration Adapter migration is at head.

In a second terminal:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Demo employee passwords come from `DEMO_EMPLOYEE_PASSWORD`. Seeded policy-maker and policy-approver accounts are `POLICYMAKER01` and `POLICYAPPROVER01`; Super Admin is `SUPER01`. Do not use the local fallback secrets outside development.

## Docker Compose

From repository root: `docker compose -f infra/compose/docker-compose.yml up --build`. The API container applies identity, customer and LOS migrations, seeds local demo records, then serves port 8000. Vite is available at port 5173; MySQL 8.4 and Redis 7 are included. Set `MYSQL_ROOT_PASSWORD`, `SESSION_SECRET`, and `DEMO_EMPLOYEE_PASSWORD` in the shell or a local Compose `.env` before using a shared environment.

## Phase 1 APIs

All routes require the existing secure employee session cookie except login.

| Area | Route | Purpose |
|---|---|---|
| Auth | `POST /api/login`, `POST /api/logout` | Employee JWT session and role capabilities |
| Org | `GET /api/org/branches` | Branch selector scoped to employee access |
| Org | `GET /api/org/branches/{branch_id}/source-users` | Active branch SM/BM selector values |
| Org | `POST/PUT/DELETE /api/org/branches[/{branch_id}]` | Create, edit, or soft-delete effective-dated branches with region and cluster |
| Org | `GET/POST/PUT/DELETE /api/org/roles[/{role_id}]` | List, create, edit, or deactivate roles |
| Org | `PUT /api/org/roles/{role_id}/permissions` | Replace the configurable role permission matrix |
| Org | `GET/POST/PUT/DELETE /api/org/employees[/{employee_id}]` | Admin employee directory and lifecycle; exit dates disable login automatically |
| Org | `GET /api/org/bulk/{branch|employee}/template.xlsx` | Download the matching Excel template |
| Org | `POST /api/org/bulk/{branches|employees}/dry-run` | Validate workbook rows without committing and return row-wise errors |
| Org | `POST /api/org/bulk/{branches|employees}/commit` | Commit a previously validated import batch |
| Product | `/api/product-versions` | Existing versioned product master; Personal/Employee Standard is seeded as unpublished draft |
| Product master | `GET/POST /api/masters/products` | List/create full product versions |
| Product master | `PUT/DELETE /api/masters/products/{version_id}` | Create the next product version or deactivate a version |
| Product master | `GET /api/masters/products/{product_code}/{sub_product_code}/history` | Product version history |
| Product master | `POST /api/masters/products/{version_id}/approve` or `/reject` | Maker-checker decision; maker cannot approve their own version |
| Product master | `GET/PUT /api/masters/products/{version_id}/mappings`, plus `/charges` and `/documents` | View/manage product-wise charge and checklist mappings |
| Charge master | `GET/POST /api/masters/charges` | List/create charge versions, including the draft GST rate |
| Charge master | `PUT/DELETE /api/masters/charges/{version_id}` | Create a new charge version or deactivate a version |
| Charge master | `GET /api/masters/charges/{charge_code}/history` | Charge version history |
| Charge master | `POST /api/masters/charges/{version_id}/approve` or `/reject` | Maker-checker decision |
| Document checklist | `GET/POST /api/masters/documents` | List/create checklist versions |
| Document checklist | `PUT/DELETE /api/masters/documents/{version_id}` | Create a new checklist version or deactivate a version |
| Document checklist | `GET /api/masters/documents/{document_type}/history` | Checklist version history |
| Document checklist | `POST /api/masters/documents/{version_id}/approve` or `/reject` | Maker-checker decision |
| Policy | `GET /api/policies?product_code=PERSONAL_EMPLOYEE` | Policy versions and maker/checker permissions |
| Policy | `GET /api/policies/{product_code}/{policy_key}/history` | Policy version history |
| Policy | `GET /api/policies/effective/{product_code}?as_of=YYYY-MM-DD` | Approved, effective policy values only |
| Policy | `POST /api/policies` | Maker creates a policy version draft |
| Policy | `POST /api/policies/{id}/draft`, `PUT /api/policies/{id}` | Maker starts or revises a version; edits create a new version |
| Policy | `POST /api/policies/{id}/approve`, `/reject` | Approver decision; self-approval is rejected |

Initial product, charge, checklist and policy master changes are seeded by LOS migration `0009` as `DRAFT_PENDING_APPROVAL`, with effective dates and version 1. The earlier Personal/Employee charge policy rows remain as `SUPERSEDED` history; charge terms are now in `charge_versions`. Personal/Employee eligibility values from migration `0007` remain as drafts. The effective policy API returns approved product-specific values first and falls back to approved `GLOBAL_DEFAULT` values.

## Database ownership

- Identity/org: `identity_users`, `identity_roles`, `identity_role_permission`, `identity_user_branch_roles`, `identity_branches`, employee and import tables.
- Audit: `audit_events` (append-only) and `audit_pending_changes` in `ayodhya_audit`; `identity_access_audit` is copied/count-verified then dropped.
- Product-policy: `product_policy_products`, `product_policy_charges`, `product_policy_charge_mappings`, `product_policy_policies`, and `product_policy_decisions` in `ayodhya_product_policy`. The original LOS catalog remains during the compatibility transition; new policy-engine reads use only the product-policy-owned snapshot.
- Customer: `customers` in the customer database.
- LOS: branch references, applications, sections, documents, queries, stage history, workflow, sanctions, and project checklist.
- Masters and notification continue to own their reference and template tables in their configured databases.

## Tests and Postman

Run `python -m pytest -q` from repository root. The collection is `tests/postman/phase1.postman_collection.json`; set `baseUrl`, log in to receive `ay_session`, and use the Org, Product, Charge, Document, Policy, Audit and Policy Engine folders. Migration smoke tests cover the audit copy/drop and policy snapshot copy on temporary SQLite databases. Production migrations must still be applied against the target MySQL databases before use.

## Audit, approvals and policy engine

| Area | APIs | Behavior |
|---|---|---|
| Audit viewer | `GET /api/audit/events`; `GET /api/audit/events/export.csv` | Filters by user, module, entity, action and date; read-only CSV export |
| Approval inbox | `GET /api/audit/pending-changes`; `POST /api/audit/pending-changes/{id}/decision` | Maker/checker records; self-approval is rejected; rejection requires a reason |
| Eligibility | `POST /api/policy-engine/eligibility` | Age at application/maturity, amount, tenure, FOIR, bureau, employer and LTV checks against approved effective rows. `test_mode` is policy-admin-only and marks draft results |
| Fees | `POST /api/policy-engine/fees` | Product-mapped approved charges, GST, actuals and net disbursal |
| Schedule | `POST /api/policy-engine/schedule` | EMI, bullet, interest-only cash flows and annualized APR |
| Workflow | Pre-Ops and Credit run eligibility; Sanction and Disbursement persist fee decisions | Each policy decision stores input, output and policy/product versions in `product_policy_decisions` |

The shared maker-checker utility is used for role/permission/access and disbursement changes. Existing versioned product, charge, and policy master routes continue to enforce maker/checker separation in their owner flows. Disbursement now waits for an independent checker before moving the application to QC.

## Admin dashboard masters

The React dashboard reuses the Organization Masters, Product/Charge/Document
Masters, Policy Master and Audit/Approvals screens inside a shared role-aware
administration shell. The shell groups links under Organisation, Products,
Vendors & Partners, Geography, Support, Governance and Settings. The authenticated
login response now includes role codes and the union of granted permission-matrix
codes; the API client sends the session cookie and an `X-Request-ID`, and returns
expired sessions to the sign-in screen.

Admin master screen inventory:

- Organisation: Branches, Employees, Roles & Permissions, Branch/Employee Excel
  import, and branch lead-form SM/BM preview.
- Products: Products, Charges, Documents and Policies; selected product details
  show charge/document mappings and product policy overrides beside global
  defaults.
- Vendors & Partners: Vendors, Banks and Lenders.
- Geography: States, Cities, Pincodes and Branch serviceability.
- Support: Reason Codes, Notification Templates, Holiday Calendar, Weekly Offs
  and Working Hours.
- Governance: Pending Approvals and read-only Audit Log with CSV export.
- Vendor and Pincode pages provide template download, dry run with row errors,
  and explicit commit. Branch and Employee Excel import remains in Organization.

The shared admin components live under `frontend/src/admin/`: `DataTable`,
`FormDrawer`, `StatusChip`, `ConfirmDialog`, `DiffViewer` and `FileUploader`.
Support master forms validate mobile, PAN, GST, IFSC and Pincode formats before
the API repeats server-side validation. Changes show effective dates, status,
soft-delete reasons and available history. Vendor bank details remain masked.

Run the React app from `frontend/` with `npm ci` and `npm run dev`. Run the
component tests with `npm test`, menu-group browser smoke checks with
`npm run test:e2e` (Chromium required), and produce the release bundle with
`npm run build`.


## LOS workflow redesign

Workflow migration `0011_workflow_redesign` versions the new 8-stage layout in
`workflow_master` and snapshots revisions in `workflow_master_versions`.
Revision `0012_workflow_case_normalization` maps legacy stage and step labels,
including submitted Sales cases into Pre-Ops and already disbursed QC cases
into Disbursal/Payout. Revision `0013_product_workflow_snapshots` stores the
stage and step definitions per product, and `0014_workflow_transition_matrix`
adds the permitted stage transitions. Existing application IDs and stage-history
row IDs are retained; history values are normalized in place. Downgrades keep
these workflow records to protect cases that have progressed under the new flow.

Apply the LOS migrations from the repository root:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend\services\los\alembic.ini upgrade head
```

The case detail layout keeps workflow stages and steps in the case sidebar. Case
section links appear under **Applications** and are read from the active menu
assignments for the selected stage in `workflow_master`; there is no duplicate
horizontal section ribbon or hardcoded menu fallback. Configure menu and submenu
visibility in Workflow master. Valuation and Legal (TSR) are parallel and only
shown for products configured for those steps. The Documents section includes
an All documents / Rejected Docs filter. Unimplemented configured sections render
a placeholder. LMS boarding is published after payout as the
`lms.boarding.requested` v1 event.

Workflow master APIs: `GET /api/workflow-master`, `PUT /api/workflow-master`
(create a pending version), and
`POST /api/workflow-master/versions/{version_id}/approve|reject`. Approver
must differ from maker. Case movement history remains available at
`GET /api/branches/{branch}/cases/{number}/history`.

Workflow tests: `python -m pytest -q tests/test_workflow_redesign.py`.

## Personal / Employee Application stage

The Application-stage dashboard is available from the LOS workspace as **New Lead**. It supports lead intake, branch and active SM/BM assignment snapshots, duplicate checking, conversion, application sections, checklist documents, PSR visit evidence, fee breakup estimates, timeline, tasks, and Sales Submission. The flow is product- and workflow-configured; only approved, effective product/policy/checklist data is accepted.

#### Application field-to-screen map (Personal / Employee Loan)

Sales Submission checks required product fields, configured required sections, and open application queries. The canonical case page exposes the corresponding data in the following screens; the Financial screen writes employment/income to `employment_income` and mirrors product-configured fields into `loan_requirement.product_fields` so the Application Entry and product-policy checks read the same values.

| Rule / field | UI screen | Saved field / record |
|---|---|---|
| Borrower identity and contact | Application → Borrower | `borrower` section; customer profile |
| Requested amount, tenure, purpose and repayment frequency | Application → Financial → Loan details | `loan_details` section; `loan_requirement` |
| Employer name and employer type | Application → Financial → Employment & Income | `employment_income.employer_name`, `employer_type`; product `employer_name` |
| Designation, employed since and employee ID | Application → Financial → Employment & Income | `employment_income.designation`, `employment_since`, `employee_id`; product `employment_start_date`, `employee_id` |
| Employment type, gross salary and net salary | Application → Financial → Employment & Income | `employment_income.employment_type`, `gross_salary`, `net_salary`; product `employment_type`, `gross_monthly_salary`, `net_monthly_salary` |
| Other income, monthly obligations, salary bank and salary account confirmation | Application → Financial → Employment & Income | `employment_income.other_income`, `monthly_obligations`, `salary_bank_name`, `salary_account`; product salary bank field |
| Required product documents | Application → Documents | Application document rows, checklist category and review status |
| Open application queries | Application → Query | `application_queries`; resolve before Sales Submission |

At Sales Submission, **Application readiness** lists required fields and sections with Done/Missing status. Each missing entry links to its screen and focuses the field when available. The Submit to Pre-Ops action remains disabled until the required product fields and sections are complete and no open query remains. Backend product-field validation reports the `Financial` tab and field label (for example, `Financial tab · Employer name is required`).

Apply the incremental LOS migrations through head (currently `0033_preops_workspaces`) before starting the API. Lead conversion creates and links the canonical `application_details`, `loan_requirement`, and `los_summary` records; section and document saves are mirrored to the existing LOS tables, and Sales Submission updates canonical `los_summary` and `stage_history`. Existing converted Application-stage records are linked lazily when conversion is retried or the case is submitted. Revision 0032 backfills the Financial section from previously saved product fields without marking incomplete records complete. Configure private object storage with the `LOS_S3_*` variables for S3-compatible storage; otherwise the API uses its private local storage fallback. The document and PSR upload routes emit scan-request events for the configured scanner consumer.

### Pre-Ops: Personal / Employee Loan

The case workflow sidebar contains only configured workflow steps. **Query** is a case tab, not a Pre-Ops step, and opens the query list from the case tab row. Each Pre-Ops step has a registry-driven readiness panel; if the readiness API errors or returns an empty checklist, its action remains disabled.

| Pre-Ops step / rule | UI screen | Data / API | Completion check |
|---|---|---|---|
| Document Scrutiny · `PREOPS_REQUIRED_DOCUMENTS` | Pre-Ops → Document Scrutiny; document list and preview | Approved product document checklist; `application_documents`; `PATCH /branches/{branch}/cases/{number}/documents/{document_id}` | Every mandatory checklist category is accepted. Reject requires an active `DOCUMENT_REJECTION` reason from Masters and creates a linked re-upload query. |
| KYC Verification · `PREOPS_KYC_CONSENT` | Pre-Ops → KYC Verification → customer consent | `preops_case_state.kyc_consent`; `POST .../preops/kyc/consent` | Customer consent purpose, mode, actor and time must be recorded before any provider call. |
| KYC Verification · `PREOPS_KYC_PAN`, `PREOPS_KYC_AADHAAR`, `PREOPS_KYC_ADDRESS`, `PREOPS_KYC_BANK_ACCOUNT`, `PREOPS_KYC_RESULTS` | Pre-Ops → KYC Verification → one checklist tab per check, with customer consent at the top | `preops_case_state.kyc_results`; `POST .../preops/kyc/{pan,aadhaar,address,bank-account,manual}` | Each tab must be verified; the combined rule remains in force. Ops manual verification records result, remarks, actor and time in the audit log; provider action is optional per product. Consent is required before either path. Aadhaar requests contain last four digits only; offline mode additionally requires a verified Aadhaar document already attached to this case. Mismatch/cannot verify requires remarks and a Sales query or active reason-coded override. |
| Screening · `PREOPS_SCREENING_DECISION` | Pre-Ops → Screening (dedupe, bureau, CERSAI) | `POST .../preops/screening/dedupe`, `POST .../preops/screening/run`; encrypted raw bureau response and parsed summary in `preops_case_state.screening` | Dedupe and configured negative-list checks run; `workflow_master.configuration.products[product_code].negative_list_enabled` controls the negative-list check (default `true`). An empty list passes. Bureau records Pass, Refer, or Fail; CERSAI is skipped when product config disables it. Bureau threshold/version comes from the policy master. |
| Query Clearance · `PREOPS_QUERY_CLEARANCE` | Pre-Ops → Query Clearance; case tab → Query | `application_queries`; create/respond/clear/reopen endpoints | No Open, Responded or Reopened query remains. Open queries pause TAT until Ops clears them. Refer and Fail decisions enter the configured Credit Deviation Review step for controlled review. |

The integration adapter owns `ayodhya_integration_adapter` and its Alembic root. LOS calls its interface only through `app.modules.integration_adapter.public`. Configure `INTEGRATION_ADAPTER_DATABASE_URL`, a generated `INTEGRATION_ADAPTER_ENCRYPTION_KEY`, and provider-specific `INTEGRATION_<PROVIDER>_{MODE,BASE_URL,API_KEY,TIMEOUT_SECONDS,MAX_RETRIES}` values using the secret store or local environment. `.env.example` contains names and placeholders only. Until provider specifications are supplied, provider operations must stay in MOCK mode; UAT/PROD transport, provider retry/backoff, and live circuit recovery are not enabled. **Settings → Developer tools → Mock control** is labelled Testing only and is visible only to SUPER_ADMIN outside production. The API rejects outcome changes in `ENVIRONMENT=production` and whenever that provider is configured as PROD. API call logs are PII-masked. **Masters → Screening → Negative list** manages entries (SHA-256 values and masked suffixes) and CSV uploads. Per-product enablement is configured in Workflow master and defaults to ON.

Pre-Ops API examples (all paths below are appended to `/api`):

- `GET /branches/{branch}/cases/{number}/preops/state`
- `GET /branches/{branch}/cases/{number}/preops/readiness?step=Document%20Scrutiny`
- `GET /branches/{branch}/cases/{number}/preops/reason-codes/{DOCUMENT_REJECTION|KYC_OVERRIDE|DUPLICATE_OVERRIDE}`
- `POST /branches/{branch}/cases/{number}/preops/kyc/consent|pan|aadhaar|address|bank-account`
- `GET /branches/{branch}/cases/{number}/preops/screening/dedupe`, `POST .../screening/run`, `GET .../screening/bureau-raw`
- `POST /branches/{branch}/cases/{number}/preops/{document-scrutiny|kyc-verification|screening-dedupe-bureau-cersai|query-clearance}/complete`
- `POST /branches/{branch}/cases/{number}/queries`, `POST .../queries/{id}/respond|clear|reopen`
- `GET|PUT /integration/mock-control` (SUPER_ADMIN, non-production MOCK providers only), `GET /integration/api-calls`, and `/integration/negative-list` CRUD/bulk routes
- `POST /branches/{branch}/cases/{number}/preops/kyc/manual` for Ops result + remarks, with consent and audit
- Los workflow migrations `0034_screening_product_flag` and `0035_verification_checklist_settings` supply the default-on negative-list switch, per-product verification checks and optional KYC provider settings

The API enforces Pre-Ops writes for Ops/Admin; Sales can respond to queries, and Credit can read bureau results. Existing module migrations run with `scripts\\setup.ps1` (fresh local MySQL 8, seed separately) or `scripts\\migrate.ps1` (existing database). The adapter is included as the tenth migration root. `scripts\\e2e.ps1` and its Playwright backend use an already running local MySQL server and do not invoke Docker; pass `-DatabaseHost`, `-DatabasePort`, `-DatabaseUser`, and `-DatabasePassword` or set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, and `MYSQL_ROOT_PASSWORD`. They create isolated E2E databases, so the MySQL user must have `CREATE DATABASE` privileges. Recent project reports note that the browser flow requires local MySQL and Playwright Chromium; execution status is recorded per run rather than inferred from this setup guide.

Relevant endpoints are rooted at `/api/los/application`:
- `GET /options`, `GET /branches/{branch_id}/sourcing-employees`, `GET /pincodes/{pincode}`
- `POST /leads`, `GET /leads`, `GET /leads/export.csv`, `GET /dedupe`
- `POST /leads/{case_id}/convert`, `GET /cases/{case_id}`, `PUT /cases/{case_id}/sections/{section_code}`
- `POST /cases/{case_id}/documents`, `GET /cases/{case_id}/documents/{document_id}/download`
- `POST /cases/{case_id}/psr/photos`, `GET /cases/{case_id}/psr/photos/{photo_id}`
- `POST /cases/{case_id}/submit`, `GET /tasks`

The React dashboard runs from `frontend` with `npm install` and `npm run dev`. Build verification uses `npm run build`; component tests use `npm test`; browser tests use `npm run test:e2e`.

### Compact application shell

The shared `frontend/src/AccordionSidebar.jsx` renders both the permission-filtered
global menu and each case's workflow stages. Pass ordered `items` with optional
`children`, `status`, `permission`, `disabled`, and `onSelect` fields. The shell
keeps one parent open, auto-expands the active route, supports keyboard navigation,
and switches to an icon rail with flyouts when `collapsed` is true. The case detail
uses the active stage's `workflow_master` menu assignments for case sections and
the configured stage and step data for workflow navigation. The global menu
reuses existing role-filtered navigation entries. `frontend/src/formatters.js`
exports the shared Indian amount, DD MMM YYYY date, and mobile masking formatters.
The global ribbon and case summary remain sticky while the sidebar scrolls inside
its own viewport. Sidebar collapse preference is stored per employee when browser
storage is available.

## Personal / Employee Credit and Pre-Sanction

Revision `0036_credit_approval_and_loan_numbers` aligns the Credit workflow and
migrates active cases without replacing application or stage-history records.
Personal / Employee steps are Credit Allocation, CAM (Credit Appraisal Memo),
Deviations, Recommendation, and Credit Approval. Pre-Sanction contains
Conditions Review. Credit Approval moves a case to Pre-Sanction; completing
Conditions Review moves it to Sanction.

The prior access error came from a split source of truth: the Personal / Employee
`credit_workspace.enabled` flag is approved in `workflow_master`, while the
Credit API was looking for it in the approved product-policy snapshot. The API
now reads the per-product workflow setting. A Super Admin edits the product in
Settings → Workflow master and saves a pending revision; a different Super
Admin must approve that revision before it takes effect. Product eligibility,
pricing, allocation caps, deviation routes and authority limits still come only
from approved product policies. Missing policy values continue to block the
corresponding action.

### Credit Appraisal Memo (CAM)

Migration `0037_credit_appraisal_workspace` adds one saved draft per application
and stores the generated versioned PDF with its SHA-256 digest on each appraisal.
The assigned Credit Analyst or Credit Manager enters seven tabs: Applicant,
Income and obligations, Bureau, Bank analysis, Eligibility, Proposed terms, and
Risks and mitigants. Other roles are read-only; cases without an assigned analyst
link back to Credit Allocation. Each saved tab advances automatically. Readiness
uses the seven `cam_rules` entries in `backend/app/shared/rules/rule_registry.json`;
the tab validator and case readiness response use that same rule list and fail
closed if it is missing or invalid. Editing an earlier tab invalidates later
completed tabs so the analyst must review FOIR, eligibility, fees, and terms
again. Eligibility is calculated by the approved policy engine; failed rules
still require a configured deviation type, active reason, and mitigant. CAM
submission repeats the policy checks, records an audit event, creates a
versioned multi-page PDF, and opens Deviations or Recommendation. The PDF remains
downloadable from CAM history.

When no Pre-Ops bureau result is available, the analyst records a manual result.
The score must be 300–900, active loan count 0–50, overdue amount non-negative,
and report date cannot be in the future. Bank analysis records average balance,
salary-credit count and average, bounces, and EMI debits. FOIR includes declared
obligations, bank EMI debits, existing bureau EMI values, and the proposed EMI.
The memo PDF includes applicant and employment details, analyst and timestamp,
policy results, terms, fees, and strengths. The case API exposes the readiness
items and their UI tab/field mappings; submit remains disabled until all seven
registered checks pass.

Unexpected API failures include a request reference in the response and are
logged server-side with that same reference. For local diagnosis only, set
`ENVIRONMENT=development` (or `test`) before starting the API; error panels then
show a **Show technical details** expander with the request path, exception and
traceback. Production responses never include exception details. The Credit
approval inbox query gives the approval status and case status distinct field
names to avoid ambiguous row mappings. CAM amount parsing and quote calculation
errors return a validation or configuration response instead of an unhandled
server error; they do not bypass product limits or approved fee/policy checks.

In development or test only, `python -m ayodhya.seed` creates
`APP-CAM-DEMO-001` (standard review) and `APP-CAM-DEMO-FOIR-001` (high-FOIR
review) in Branch 1, both assigned to `CREDITANALYST001`. Sign in with employee
code `CREDITANALYST001` and the local `DEMO_EMPLOYEE_PASSWORD` value. The local
password is set in `backend/.env`; do not commit it. Production seeding is
rejected, and existing applications are never overwritten.

The same development/test seed adds active Credit deviation reason labels and
draft sample types (`BUREAU`, `EMPLOYMENT`, `FOIR`) so failed Eligibility rules
have complete dropdown choices. If an approved matrix already exists, the seed
adds only missing sample types as a separate draft version. These samples are
display-only and cannot authorize a decision; a different checker must approve
the product deviation matrix in Masters before CAM submission can use it. After
pulling these changes, rerun `.\scripts\seed.ps1` from the repository root,
then restart the API.

| CAM tab | Required input or check | Saved data |
| --- | --- | --- |
| Applicant | Analyst remarks; name, age, employer, employment date, residence, product, amount and tenure are shown | Draft tab `applicant` |
| Income and obligations | Assessed salary, other income and obligations; reason for changed values; FOIR includes proposed EMI | Draft tab `income`; recalculated at preview and submission |
| Bureau | Pre-Ops result or manually entered score, active loans, overdue and report date | Draft tab `bureau`; manual ranges validated |
| Bank analysis | Average balance, salary-credit count and average, bounces, EMI debits | Draft tab `bank_analysis`; values and counts validated |
| Eligibility | Approved policy result; each failed rule needs deviation type, active reason, and mitigant | `POST .../appraisal/eligibility-preview`; failed rules are stored as deviations and rechecked on submit |
| Proposed terms | Amount, tenure, rate within approved limits; fee quote, EMI, and APR | `POST .../appraisal/terms-preview`; approved product settings |
| Risks and mitigants | Each required text is at least 10 characters; strengths are optional | Draft tab `risks` |

Credit domain data is persisted in `credit_workflow_state`,
`credit_assignments`, `credit_appraisals`, `credit_deviations`,
`credit_conditions`, `credit_decisions`, `loan_numbers` and
`loan_number_counters`. Credit step indicators now use the migrated current
step state rather than marking earlier steps complete from stale labels. Every workflow action appends a
`stage_history` row and publishes an LOS audit event. Credit eligibility and
policy versions are resolved through `product_policy.public`; reason codes,
calendar hours and condition templates use `masters.public`; bureau and bank
statement analysis use the `integration_adapter.public` MOCK implementation.
Allocation amount caps, deviation routes, authority bands, rate bands and
thresholds must exist in approved product configuration or policy rows; the
workspace does not supply fallback business limits.

The Credit API's exact availability guard is
`workflow_master.configuration.products[product_code].credit_workspace.enabled
is True`; migration `0036_credit_approval_and_loan_numbers` sets it for existing
Personal / Employee product flows. The visible HTTP 500 reported after that
migration is not the same response as the availability guard (which returns
409). Its backend cause must be diagnosed from the request-correlated server
traceback; the browser now shows a retry message and the API logs unhandled
tracebacks with the `X-Request-ID`, method, and path. Do not infer the cause of
a 500 from the availability setting.

The Credit Approval screen currently uses the approved amount authority matrix
to select the final approver. The multi-level approval-chain inbox, delegation,
escalation, and step-specific demo users/cases are not yet implemented; do not
use the current screen as evidence that those requested features are available.

Credit endpoints (all under `/api/los/credit`):

- `GET /queue?branch_id=...`, `GET /cases/{application_id}`, `GET /options`
- `POST /cases/{application_id}/allocate`
- `POST /cases/{application_id}/appraisal`, `POST /cases/{application_id}/appraisal/comments`
- `GET /cases/{application_id}/memo.pdf`
- `POST /cases/{application_id}/deviations/{deviation_id}/decision`
- `POST /cases/{application_id}/recommendation`,
  `POST /cases/{application_id}/recommendation/{decision_id}/decision`
- `POST /cases/{application_id}/queries/{query_id}/respond`
- `GET /cases/{application_id}/conditions/templates`,
  `POST /cases/{application_id}/conditions`,
  `POST /cases/{application_id}/final-approval`
- `GET /loan-numbers/{loan_number}`, `POST /loan-numbers/{loan_number}/void`

Final Credit Approval publishes `los.credit_approved` v1. Its LOS event consumer
then creates exactly one immutable loan number, writes stage history and audit,
and publishes `los.loan_number_generated` v1. Approval retries return the same
number. The default pattern is `AF{YY}{SEQ:05d}` (for example `AF2600123`).
Formats are stored per product in the approved workflow master, with optional
branch overrides, and changes use the existing different-maker/checker approval
flow. The dedicated screen is **Masters → Loan number formats**. Supported
fields are `{YY}`, `{SEQ:05d}` (sequence is required), `{BRANCH}`, and `{PRODUCT}`.
An approved effective date can schedule a format change; until that date the
latest eligible approved format remains active.

The sequence is global within a year, even when products or branches use different
formats. This prevents collisions when a configured format does not include a
branch or product token. Sequences are never reused. Gaps are expected when an
issued number is later voided, or if a process stops after the number transaction
commits but before downstream event delivery; the stored number and audit/history
remain the source of truth. A sanction rejection, case cancellation/rejection
before disbursal, or expired sanction marks the number `VOID` with a reason; it is
never deleted or reactivated. Database constraints and triggers protect number
identity and history from edits, including Admin edits.

Numbers are mapped in `loan_numbers` to application ID, branch, product, generated
time, approver and `ACTIVE`/`VOID` state. They appear in the case header, summary,
timeline, Credit Approval and global application search. `get_loan_number(application_id)`
is the public LOS lookup for Sanction, KFS, agreement, insurance forms (Loan
Account No.) and future LMS use. Search endpoints are
`GET /api/los/credit/loan-numbers/search?q=...`,
`GET /api/los/credit/loan-numbers/by-application/{application_id}`, and
`GET /api/los/credit/loan-numbers/{loan_number}`; branch access is enforced.

The case workflow sidebar opens the configured Credit and Pre-Sanction step
workspace. Credit roles can allocate and prepare the CAM; deviation decisions
require the routed role and a different employee from the maker. Credit Approval
is maker/checker protected, and the CAM preparer/recommendation maker cannot
approve. Pre-Sanction roles record conditions. Workflow enablement uses the
normal pending-revision maker/checker approval flow.

Apply both the LOS and Masters migrations before using these endpoints:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend\services\los\alembic.ini upgrade head
.\.venv\Scripts\python.exe -m alembic -c backend\app\modules\masters\alembic.ini upgrade head
```

Credit collection is in `tests/postman/phase1.postman_collection.json` under
**Credit and Pre-Sanction · Personal / Employee**. Run focused checks with
`python -m pytest backend/app/modules/los/tests/test_credit_rules.py backend/app/modules/integration_adapter/tests/test_mock_analysis.py tests/test_architecture_boundaries.py`.


## Disbursal fee breakup

The application has no login-fee collection step. LOS migration `0028_disbursal_fee_model` archives the existing receipt table and retires the legacy policy without deleting historical data. Migration `0030_retire_login_fee_step` removes the retired step from active workflow configurations and advances any case still on it to Sales Submission while retaining its stage history. Migration `0031_prune_orphan_workflow_steps` removes unlabeled rows from active workflow step lists so they cannot render as blank navigation items. Product Policy migration `pp_0002_disbursal_fee_model` archives the old policy row and retires its active version.

LOS migration `0029_post_sanction_workflow` is retry-safe when MySQL has already created its tables or index during an interrupted upgrade; it keeps those objects and resumes the remaining migration work.

`POST /api/policy-engine/fees` is the single fee calculator. It uses approved product and charge mappings to return charge lines with taxable base, GST, gross charge, total fees, net disbursal, policy versions and APR. EMI and scheduled interest remain calculated on the gross sanctioned amount; APR uses net disbursal. Event charges are included only when selected. Legal & inspection charges use code `LEGAL_INSPECTION`, are non-refundable, capped at ₹2,000 including GST, and are not mapped to Personal/Employee Loan until business confirms.

Sanction acceptance locks the fee breakup, calculation inputs and policy versions. Any change after sanction requires maker-checker approval and a verified re-issued KFS. Disbursement is blocked unless the current breakup matches the accepted sanction breakup and the payout equals net disbursal. An approved payout publishes `accounts.disbursement.posted` v1 with gross sanctioned amount, charge lines and GST, total fees and net payout for Accounts to post vouchers.

The same calculator output is shown in the Fees tab and case screens for the Sanction Order/KFS, Agreement and Disbursement Request/Approval. Admin charge mappings continue through the existing maker-checker workflow.

### Sanction through Disbursal · Personal / Employee

The configured Personal / Employee workflow continues from Final Credit
Approval through Sanction, Post-Ops, QC and Disbursal. Security Creation is
disabled for this product. State and maker/checker proposals are recorded in
`post_sanction_workflow_state` and `post_sanction_approvals`; generated and
signed PDFs are retained in `application_documents`. Each committed action
adds stage history where the stage moves and publishes an LOS audit event.

Product and fee policy reads use `product_policy.public`; templates, reason
codes and working calendars use `masters.public`; external integrations use
`integration_adapter.public` in MOCK mode. Expired sanctions return to the maker-checker decision step. Sanction validity, TAT, approval
bands, penny-drop match score and payment-mode bands must exist in an approved
policy version. No fallback limits are supplied. eSign, eNACH, penny-drop and
payout outcomes are configured in the approved product integration settings.
For Telugu PDF generation, set `LOS_TELUGU_FONT_PATH` to a Telugu-capable TTF
font on the application host.

Post-Sanction API routes use `/api/los/post-sanction`:

- `GET /cases/{application_id}`, `GET /cases/{application_id}/options`,
  `GET /tasks?branch_id=...`
- `POST /cases/{application_id}/sanction` and
  `POST /cases/{application_id}/sanction/{approval_id}/decision`,
  `POST /cases/{application_id}/sanction/reapproval`
- `POST /cases/{application_id}/acceptance`
- `POST /cases/{application_id}/agreement/generate`,
  `/agreement/verify`, `/esign`, `/enach`,
  `/conditions/{condition_id}/complete`, `/pre-disbursement-clearance`
- `POST /cases/{application_id}/qc/checklist`, `/qc/approval`
- `POST /cases/{application_id}/bank-verification`, `/disbursement-request`,
  `/disbursement-approval/{approval_id}`, `/payout`

Successful payout uses the locked net disbursal and the same idempotency key on
retries. It publishes `accounts.disbursement.posted`, `disbursement_completed`
and `loan_ready_for_boarding`; LMS consumption is intentionally deferred.
Applications are read-only after successful payout. Legacy one-shot Sanction,
QC, Post-Ops and payout actions reject cases whose product has this workflow
enabled.

The case detail page renders the current Sanction, Post-Ops, QC or Disbursal
step in the shared workflow sidebar. Run LOS and Masters migrations before
starting the application. Focused adapter and architecture tests:

```powershell
python -m pytest backend\app\modules\integration_adapter\tests\test_post_sanction_mocks.py tests\test_architecture_boundaries.py
```

### Document and insurance APIs

The new `documents` and `insurance` modules own their schemas and migration
histories. Apply both migrations after configuring their DB URLs. Template and
stamp-rule writes, insurer plans/rates and form mappings use Admin maker-checker
approval. The Documents tab can request pre-disbursal pack generation and show
pack, stamp, signer and election status. Download is available per generated
pack. E-stamp uses only an approved state/document rule; e-sign rejects unless a
successful stamp certificate exists. Pack versions cannot be regenerated after
an e-sign session starts. Mock integration outcomes are configurable through
`integration_mock` on the product setup.

`Loan_Agreement.pdf` and an unfilled Kotak form were not available in this
workspace. The available insurance file is a filled, flattened sample, so its
personal values were not reused. The migrations seed DRAFT labels and field-name
mapping only. A checker-approved legal template and blank field-addressable
membership form are prerequisites for production-quality merged PDFs and insurer
form flattening; the APIs intentionally do not invent wording, stamp charges,
premium rates, or policy numbers.

## Personal / Employee Loan UAT test pack

Run the backend/API, migration, policy, architecture and frontend component
tests plus the production frontend build from Windows PowerShell:

```powershell
.\scripts\test.ps1
```

For local MySQL 8 set MYSQL_ROOT_PASSWORD, DEMO_EMPLOYEE_PASSWORD,
SESSION_SECRET and INTEGRATION_ADAPTER_ENCRYPTION_KEY in the environment.
Run setup and seed explicitly in the same PowerShell session.

```powershell
.\scripts\setup.ps1
.\scripts\seed.ps1
```

Setup creates missing databases and runs all ten Alembic configurations.
For an existing schema use scripts/migrate.ps1. Neither command seeds data.
Use a dedicated local database prefix. The isolated E2E runner needs CREATE
and DROP DATABASE privileges and ports 8000 and 5173 free.

Run the Playwright UI suite separately:

```powershell
.\scripts\e2e.ps1
```

Playwright starts an isolated, uniquely named MySQL test schema, applies all
migrations, seeds deterministic data, and starts the API and Vite servers via
`frontend/playwright.config.js`. Some UI specs use deterministic API fixtures;
the suite does not yet implement the complete Lead-to-Payout journey or one
negative UI flow for every stage. Install Chromium with
`npx playwright install chromium` or set `PLAYWRIGHT_CHROMIUM_PATH` before
running it.

### Completion rule registry and field map

`backend/app/shared/rules/rule_registry.json` is the machine-readable
source for rule labels, check functions, stage, severity, and UI tab/field
bindings. The API readiness endpoint and Sales Submission gate use its
evaluator; section completion validators use its required-field semantics.
The frontend does not calculate a second checklist. A missing, empty, or failed
readiness response shows an unavailable error and keeps submission disabled.
The frontend production build runs `scripts/check-rule-registry.mjs` and fails
when a rule has no field mapping or referenced test.

| Rule / requirement | Screen | Field or action |
|---|---|---|
| Borrower identity and contact | Application → Borrower | Full name, mobile, email, DOB, PAN, Aadhaar last four |
| Employment and income completion | Application → Financial | Employer name/type, designation, employed since, employee ID, employment type, gross/net salary, bank and salary-account availability |
| Loan details completion | Application → Financial | Purpose, requested amount, tenure |
| Required documents | Application → Documents Upload | Document category and uploaded evidence; verification status is shown per row |
| Open application query | Application → Query | Query subject / respond and close |
| Amount and tenure limits | Lead Registration | Requested amount and tenure fields; approved product policy thresholds |
| Mobile and PAN format | Lead Registration / Borrower | Mobile number and PAN |
| FOIR, bureau score, and age limits | Credit Appraisal / Bureau / Lead Registration | Declared financials, score, DOB; policy thresholds from approved policy master |
| Rate corridor, APR, and fee lock | Sanction / Fees | Annual interest rate and locked fee breakup; approval/reissue is required for a changed accepted breakup |
| QC rework destination | QC Checklist | Failed Post-Ops step |
| Payout amount and retry idempotency | Disbursal / Payout | Locked net payout amount and payout reference |
| Maker-checker separation | Approval workspace | Approval action and maker/checker identities |
| Exit reason code | Workflow action / reason control | Configured active reason code; available lifecycle coverage remains incomplete |

The current execution report, per-stage manual and automated cases,
traceability matrix, open coverage gaps and UAT sign-off checklist are in
`reports/uat/personal-employee-loan/`. A `NOT RUN` or `UNVERIFIED` result is
not a pass; stage sheets distinguish unit/API evidence from human UAT execution.

The current execution report, per-stage manual and automated cases,
traceability matrix, open coverage gaps and UAT sign-off checklist are in
`reports/uat/personal-employee-loan/`. A `NOT RUN` or `UNVERIFIED` result is
not a pass. The pack distinguishes unit/API coverage from human UAT execution.

### Verification checklist screens

KYC Verification, Document Scrutiny, Screening, Query Clearance and Disbursal Bank
Verification use one `VerificationChecklist` component. It shows one selected check
at a time, keeps the registry-backed readiness links visible, requires remarks for
mismatch or cannot-verify results, advances after a saved result, collapses a fully
ready checklist, and becomes read-only after the step is completed. KYC consent
appears above the checks and blocks all KYC actions until recorded. Aadhaar input
uses only its last four digits.

The backend keeps the existing Ops permissions, active reason-code checks, query
lifecycle, audit events, provider calls and bank-verification policy threshold.
Provider outcomes are shown as evidence; the Ops decision is saved separately and
the provider reference and match score remain in the result. Per-product settings
are stored in `workflow_master.configuration.products[product_code]`:

```json
{
  "verification_checks": {
    "KYC Verification": ["pan", "aadhaar", "address", "bank_account"],
    "Screening": ["dedupe", "bureau", "negative_list"],
    "Query Clearance": ["queries"],
    "Bank Verification": ["bank_account"]
  },
  "kyc_providers": {
    "pan": "mock", "aadhaar": "mock", "address": "none", "bank_account": "mock"
  }
}
```

Allowed KYC provider values are `none`, `mock` and `adapter`. `none` leaves the Ops
manual review available and disables the provider action. The workflow update API
rejects configurations that omit required checks. Migration
`0035_verification_checklist_settings` adds these defaults to existing product
workflow snapshots and records an approved workflow version. Document tab groups
continue to come from the product document checklist; required-document acceptance
rules are unchanged.

| Step | Tab/check | Required result | Screen and saved record |
| --- | --- | --- | --- |
| Document Scrutiny | Each mandatory document group | Accepted/Verified; rejected documents remain outstanding and require an active rejection reason | Pre-Ops → Document Scrutiny; `application_documents` review status and audit event |
| KYC Verification | Consent | Customer consent, purpose, mode, actor and timestamp | KYC checklist header; `preops_case_state.kyc_consent` |
| KYC Verification | PAN, Aadhaar, Address, Bank account | Each Verified or audited Override; mismatch/cannot verify needs remarks and query or reason-coded override | KYC checklist tabs; `preops_case_state.kyc_results`, query table and audit event |
| Screening | Dedupe, Bureau, Negative list | Dedupe checked, bureau policy decision recorded, configured negative-list check completed; CERSAI follows product setting | Screening checklist tabs; `preops_case_state.screening` and adapter call log |
| Query Clearance | Queries | No Open, Responded or Reopened query remains | Query Clearance checklist; `application_queries` and TAT events |
| Disbursal | Bank account penny-drop | Provider threshold met or reason-coded override recorded | Disbursal → Bank Verification checklist; post-sanction workflow state and audit event |

Run checks in Windows PowerShell from the repository root with
`.\scripts\test.ps1` and `.\scripts\e2e.ps1` after applying the migration.
The Playwright suite contains the end-to-end Pre-Ops flow through Document
Scrutiny, KYC, Screening, query response and Credit handoff.

### Credit Analyst access

Credit Analysts use their own assigned-case list from the Dashboard; they do not
need Application-stage lead access. Credit Managers can assign a case to an active
analyst in Credit Allocation. The analyst then opens that case from **My Credit
cases** and can edit CAM only while the assignment is theirs. Other analysts cannot
open or edit that case. The queue includes the assigned analyst's display name.
# Local Windows development commands

Run migrations, seed the local development database, and start the API from the repository root:

```powershell
.\scripts\migrate.ps1 -DatabaseHost 127.0.0.1 -DatabasePort 3306 -DatabaseUser root -DatabasePassword "<your-local-password>"
.\scripts\seed.ps1
.\scripts\run-backend.ps1
```

The seed is restricted to development/test environments. Seeded employee emails and dummy mobile numbers are derived from each employee code, so their identities do not depend on iteration order. Rerunning the seed reconciles existing rows and preserves password hashes unless `RESET_DEMO_PASSWORDS=1` is explicitly set. Legacy rows that occupy a newly reserved demo mobile are retained and assigned a different synthetic mobile. Database work is committed in per-module transactions; rerunning after a failed module finishes any remaining module data. The command prints created, updated and skipped counts plus the seeded employee codes at completion.

CAM amount validation treats `null` and blank values as missing. The Proposed terms API returns a field-specific 422 for Amount rather than passing an implicit zero into the fee/schedule calculator.

## Global allocation · Part 1

The Credit stage now starts at **CAM (Credit Appraisal Memo)**; the old **Credit Allocation** workflow step is retired by LOS migration `0040_global_allocation`. Existing Credit cases keep their assigned analyst and step history. Existing open stage owners are retained when the Allocation page reconciles legacy rows.

The active default stage map is seeded for Branch 1: Application → Sales (lead sourcing keeps the selected SM/BM and is not auto-assigned); Pre-Ops → Pre-Ops Team; Credit and Pre-Sanction → Credit Team; Sanction, Post-Ops and Disbursal → Post-Ops Team; QC → QC Team. Workload uses the stage map weight and capacity cap. Team, membership and stage-map edits are submitted through **Masters → Organisation → Teams** and stay pending until a different authorized checker approves them. Effective dates are retained when a later membership or stage-map version is approved.

Stage entry creates one idempotent allocation event. Eligible users must be active, in an effective team membership and scope, available today, and below capacity. If no one qualifies, the case remains in the team queue and alerts are recorded for that team manager and Super Admin. The read-only **Allocation** page is visible only to SUPER_ADMIN. It also reconciles existing cases and cases whose current owner is on leave or inactive; the server background check repeats this every minute. Stage time-limit breaches create a manager alert. For Credit, the seeded team map only assigns Credit Analyst level members; higher Credit Team levels are members for the related review stage, not the analyst queue.

### Development and test logins

All synthetic accounts below use the local `DEMO_EMPLOYEE_PASSWORD` value. These accounts are created only when `ENVIRONMENT` is development or test. Example: `$env:DEMO_EMPLOYEE_PASSWORD = "LocalDemoPassword123"`.

| Team / role | Employee codes |
|---|---|
| Sales | `SM001`, `SM003`, `BM001` |
| Pre-Ops | `PREOPS001`, `PREOPS002`, `PREOPS003` |
| Credit Analysts | `CREDITANALYST001`, `CREDITANALYST002`, `CREDITANALYST003` |
| Credit approvers | `CREDITMGR001`, `CREDITMGR002`, `REGIONALCREDIT001`, `REGIONALCREDIT002`, `CCO001` |
| Sanction | `SANCTION001`, `SANCTION002`, `SANCTION003` |
| Post-Ops | `POSTOPS001`, `POSTOPS002`, `POSTOPS003` |
| QC | `QC001`, `QC002` |
| Super Admin | `SUPER01` |

The seed prints the corresponding deterministic `@seed.invalid` emails and created/updated/skipped counts. It does not print the password. The Branch 1 demo starts with Pre-Ops workload on one member so allocation balancing is visible.

### CAM draft persistence

CAM tabs are saved in the LOS database by application, CAM version, and tab. The case workspace reads the saved tab payloads and completion states from the API; switching tabs saves the current values first. A stale version receives a conflict response and cannot overwrite another user's newer changes. Submitting a CAM reads the saved version and does not delete draft data on validation failure. Reopening a submitted CAM creates the next version by copying the previous tab values and statuses. Existing aggregate drafts are copied by LOS migration `0041_versioned_cam_tab_drafts`; the migration retains the legacy rows and does not reset demo progress. The seed creates a demo case only if it is missing and does not modify CAM draft tables. Nothing resets a demo case automatically. To inspect a reset scope, use `scripts\\reset-demo.ps1 -ApplicationNumber APP-CAM-DEMO-FOIR-001`; it previews the draft rows it would remove. Only add `-ConfirmReset` after reviewing that preview. The command is blocked outside development/test and preserves submitted CAM/PDF history, audit events, decisions and loan data.

### Allocation verification

From PowerShell at the repository root, apply migrations and seed using the existing project scripts, then run `scripts\\test.ps1` and `scripts\\e2e.ps1`.

## Global allocation · Part 2

The **Allocation** page has Unassigned, Assigned and Workload tabs with team, stage,
branch, user, TAT and application-number filters. Super Admin sees all teams; a team
manager sees only teams for which they are the effective manager. An application-stage
case keeps its selected SM/BM and is never auto-assigned.

Manual assign, auto-assign, bulk assign and “Balance across team” operate on the owning
stage team only. Candidate lists exclude out-of-scope, unavailable, full-capacity and
conflict-bound employees; excluded conflicts show a short reason on hover. Reassignment
requires a reason. Each action records an audit event and publishes an in-app assignment
notification. Team managers can set leave dates for their own team; open cases are
reconciled immediately.

Super Admin can return a case to its previous recorded workflow step with a reason.
Decision APIs remain restricted to the matching authority role, and the case page shows
a read-only banner to Super Admin. `allow_super_override` is OFF; the second-approver
override action is not enabled in this part, so an admin cannot bypass a decision role.

In development and test, Super Admin can use **View as user** with seeded
`@seed.invalid` accounts. The API validates the original Super Admin session and a signed
view cookie, rejects the feature in production, and audits both entry and exit. The app
shows a persistent “Viewing as …” banner with an Exit action.

### Local Windows document-pack PDF generation
The HTML pack renderer uses WeasyPrint when its native dependencies are available.
On Windows, if WeasyPrint cannot load a native DLL (for example
`libgobject-2.0-0`), the default `auto` renderer uses installed Microsoft Edge
through the existing frontend Playwright dependency instead. From the repository
root run `cd frontend; npm ci` once, and ensure Edge and Node.js are installed.
Restart the backend, then retry the existing case's pre-disbursal pack generation.
No loan data or approval needs to be recreated. To explicitly select the browser
renderer, set `DOCUMENT_PDF_RENDERER=chromium` in the backend environment.
For a custom browser binary, set `DOCUMENT_CHROMIUM_EXECUTABLE` to its absolute
path. Linux servers default to WeasyPrint; browser mode on Linux requires an
installed Playwright Chromium browser. Review generated PDFs for correct fonts
and pagination before customer signing.
