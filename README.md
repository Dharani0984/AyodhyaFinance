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
| Calendar | `GET /api/masters/calendar/is-working-day?day=YYYY-MM-DD&branch_id=â€¦`; `GET /api/masters/calendar/add-working-hours?start=â€¦&hours=â€¦&branch_id=â€¦` | Uses reviewed holidays, weekly offs, and working windows |
| Vendor/Pincode bulk | `GET /api/masters/bulk/{vendors|pincodes}/template.xlsx`; `POST /api/masters/bulk/{vendors|pincodes}/dry-run`; `POST /api/masters/bulk/{vendors|pincodes}/commit?batch_id=â€¦` | Dry-run returns per-row errors; commit is limited to the dry-run creator |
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

Provision three MySQL 8 databases, copy backend/.env.example to backend/.env,
and enter your local database credentials and a SESSION_SECRET of at least 32
random bytes. Set DEMO_EMPLOYEE_PASSWORD to a local-only password of at least
12 characters. The API, migrations and seed load these values from backend/.env.
The screening flow encrypts the bureau response before saving it. Keep
`INTEGRATION_ADAPTER_ENCRYPTION_KEY` stable: `scripts\\setup.ps1` reuses a saved
key or creates one and writes it to the git-ignored `backend/.env`. For a manual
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
| REGIONALCREDIT001 | Regional Credit Head | 15ï]ô¶‰Ëkºwµçvöâ6öçG&öÂÂ6öæf–wW&VB7F—fR&V6öâ6öFS²f–Æ&ÆRÆ–fV7–6ÆR6÷fW&vR&VÖ–ç2–æ6ö×ÆWFRÀ ¥F†R7W'&VçBW†V7WF–öâ&W÷'BÂW"×7FvRÖçVÂæBWFöÖFVB66W2À§G&6V&–Æ—G’ÖG&—‚Â÷Vâ6÷fW&vRv2æBTB6–vâÖöfb6†V6¶Æ—7B&R–à¦&W÷'G2÷VB÷W'6öæÂÖV×Æ÷–VRÖÆöâöâäõB%Tæ÷"TådU$”d”TF&W7VÇB—0¦æ÷B73²7FvR6†VWG2F—7F–æwV—6‚Væ—Bô’Wf–FVæ6Rg&öÒ‡VÖâTBW†V7WF–öâà ¥F†R7W'&VçBW†V7WF–öâ&W÷'BÂW"×7FvRÖçVÂæBWFöÖFVB66W2À§G&6V&–Æ—G’ÖG&—‚Â÷Vâ6÷fW&vRv2æBTB6–vâÖöfb6†V6¶Æ—7B&R–à¦&W÷'G2÷VB÷W'6öæÂÖV×Æ÷–VRÖÆöâöâäõB%Tæ÷"TådU$”d”TF&W7VÇB—0¦æ÷B72âF†R6²F—7F–æwV—6†W2Væ—Bô’6÷fW&vRg&öÒ‡VÖâTBW†V7WF–öâà ¢222fW&–f–6F–öâ6†V6¶Æ—7B67&VVç0 ¤µ”2fW&–f–6F–öâÂFö7VÖVçB67'WF–ç’Â67&VVæ–ærÂVW'’6ÆV&æ6RæBF—6'W'6Â&æ°¥fW&–f–6F–öâW6RöæRfW&–f–6F–öä6†V6¶Æ—7F6ö×öæVçBâ—B6†÷w2öæR6VÆV7FVB6†V6°¦BF–ÖRÂ¶VW2F†R&Vv—7G'’Ö&6¶VB&VF–æW72Æ–æ·2f—6–&ÆRÂ&WV—&W2&VÖ&·2f÷ ¦Ö—6ÖF6‚÷"6ææ÷B×fW&–g’&W7VÇG2ÂGfæ6W2gFW"6fVB&W7VÇBÂ6öÆÆ6W2gVÆÇ§&VG’6†V6¶Æ—7BÂæB&V6öÖW2&VBÖöæÇ’gFW"F†R7FW—26ö×ÆWFVBâµ”26öç6Vç@¦V'2&÷fRF†R6†V6·2æB&Æö6·2ÆÂµ”27F–öç2VçF–Â&V6÷&FVBâF†"–çW@§W6W2öæÇ’—G2Æ7Bf÷W"F–v—G2à ¥F†R&6¶VæB¶VW2F†RW†—7F–ær÷2W&Ö—76–öç2Â7F—fR&V6öâÖ6öFR6†V6·2ÂVW'¦Æ–fV7–6ÆRÂVF—BWfVçG2Â&÷f–FW"6ÆÇ2æB&æ²×fW&–f–6F–öâöÆ–7’F‡&W6†öÆBà¥&÷f–FW"÷WF6öÖW2&R6†÷vâ2Wf–FVæ6S²F†R÷2FV6—6–öâ—26fVB6W&FVÇ’æ@§F†R&÷f–FW"&VfW&Væ6RæBÖF6‚66÷&R&VÖ–â–âF†R&W7VÇBâW"×&öGV7B6WGF–æw0¦&R7F÷&VB–âv÷&¶fÆ÷uöÖ7FW"æ6öæf–wW&F–öâç&öGV7G5·&öGV7Eö6öFUÖ  ¦§6öà§°¢'fW&–f–6F–öåö6†V6·2#¢°¢$µ”2fW&–f–6F–öâ#¢²'â"Â&F†""Â&FG&W72"Â&&æµö66÷VçB%ÒÀ¢%67&VVæ–ær#¢²&FVGWR"Â&'W&VR"Â&æVvF—fUöÆ—7B%ÒÀ¢%VW'’6ÆV&æ6R#¢²'VW&–W2%ÒÀ¢$&æ²fW&–f–6F–öâ#¢²&&æµö66÷VçB%Ğ¢ÒÀ¢&·–5÷&÷f–FW'2#¢°¢'â#¢&Öö6²"Â&F†"#¢&Öö6²"Â&FG&W72#¢&æöæR"Â&&æµö66÷VçB#¢&Öö6² ¢Ğ§Ğ¦  ¤ÆÆ÷vVBµ”2&÷f–FW"fÇVW2&RæöæVÂÖö6¶æBFFW&âæöæVÆVfW2F†R÷0¦ÖçVÂ&Wf–Wrf–Æ&ÆRæBF—6&ÆW2F†R&÷f–FW"7F–öââF†Rv÷&¶fÆ÷rWFFR§&V¦V7G26öæf–wW&F–öç2F†BöÖ—B&WV—&VB6†V6·2âÖ–w&F–öà¦3U÷fW&–f–6F–öåö6†V6¶Æ—7E÷6WGF–æw6FG2F†W6RFVfVÇG2FòW†—7F–ær&öGV7@§v÷&¶fÆ÷r6æ6†÷G2æB&V6÷&G2â&÷fVBv÷&¶fÆ÷rfW'6–öââFö7VÖVçBF"w&÷W0¦6öçF–çVRFò6öÖRg&öÒF†R&öGV7BFö7VÖVçB6†V6¶Æ—7C²&WV—&VBÖFö7VÖVçB66WFæ6P§'VÆW2&RVæ6†ævVBà §Â7FWÂF"ö6†V6²Â&WV—&VB&W7VÇBÂ67&VVâæB6fVB&V6÷&BÀ§ÂÒÒÒÂÒÒÒÂÒÒÒÂÒÒÒÀ§ÂFö7VÖVçB67'WF–ç’ÂV6‚ÖæFF÷'’Fö7VÖVçBw&÷WÂ66WFVBõfW&–f–VC²&V¦V7FVBFö7VÖVçG2&VÖ–â÷WG7FæF–æræB&WV—&Râ7F—fR&V¦V7F–öâ&V6öâÂ&RÔ÷2(i"Fö7VÖVçB67'WF–ç“²Æ–6F–öåöFö7VÖVçG6&Wf–Wr7FGW2æBVF—BWfVçBÀ§Âµ”2fW&–f–6F–öâÂ6öç6VçBÂ7W7FöÖW"6öç6VçBÂW'÷6RÂÖöFRÂ7F÷"æBF–ÖW7F×Âµ”26†V6¶Æ—7B†VFW#²&V÷5ö66U÷7FFRæ·–5ö6öç6VçFÀ§Âµ”2fW&–f–6F–öâÂâÂF†"ÂFG&W72Â&æ²66÷VçBÂV6‚fW&–f–VB÷"VF—FVB÷fW'&–FS²Ö—6ÖF6‚ö6ææ÷BfW&–g’æVVG2&VÖ&·2æBVW'’÷"&V6öâÖ6öFVB÷fW'&–FRÂµ”26†V6¶Æ—7BF'3²&V÷5ö66U÷7FFRæ·–5÷&W7VÇG6ÂVW'’F&ÆRæBVF—BWfVçBÀ§Â67&VVæ–ærÂFVGWRÂ'W&VRÂæVvF—fRÆ—7BÂFVGWR6†V6¶VBÂ'W&VRöÆ–7’FV6—6–öâ&V6÷&FVBÂ6öæf–wW&VBæVvF—fRÖÆ—7B6†V6²6ö×ÆWFVC²4U%4’föÆÆ÷w2&öGV7B6WGF–ærÂ67&VVæ–ær6†V6¶Æ—7BF'3²&V÷5ö66U÷7FFRç67&VVæ–ævæBFFW"6ÆÂÆörÀ§ÂVW'’6ÆV&æ6RÂVW&–W2Âæò÷VâÂ&W7öæFVB÷"&V÷VæVBVW'’&VÖ–ç2ÂVW'’6ÆV&æ6R6†V6¶Æ—7C²Æ–6F–öå÷VW&–W6æBDBWfVçG2À§ÂF—6'W'6ÂÂ&æ²66÷VçBVæç’ÖG&÷Â&÷f–FW"F‡&W6†öÆBÖWB÷"&V6öâÖ6öFVB÷fW'&–FR&V6÷&FVBÂF—6'W'6Â(i"&æ²fW&–f–6F–öâ6†V6¶Æ—7C²÷7B×6æ7F–öâv÷&¶fÆ÷r7FFRæBVF—BWfVçBÀ ¥'Vâ6†V6·2–âv–æF÷w2÷vW%6†VÆÂg&öÒF†R&W÷6—F÷'’&ö÷Bv—F€¦åÇ67&—G5ÇFW7Bç3æBåÇ67&—G5ÆS&Rç3gFW"Ç––ærF†RÖ–w&F–öâà¥F†RÆ—w&–v‡B7V—FR6öçF–ç2F†RVæB×FòÖVæB&RÔ÷2fÆ÷rF‡&÷Vv‚Fö7VÖVç@¥67'WF–ç’Âµ”2Â67&VVæ–ærÂVW'’&W7öç6RæB7&VF—B†æFöfbà ¢2227&VF—BæÇ—7B66W70 ¤7&VF—BæÇ—7G2W6RF†V—"÷vâ76–væVBÖ66RÆ—7Bg&öÒF†RF6†&ö&C²F†W’Fòæ÷@¦æVVBÆ–6F–öâ×7FvRÆVB66W72â7&VF—BÖævW'26â76–vâ66RFòâ7F—fP¦æÇ—7B–â7&VF—BÆÆö6F–öââF†RæÇ—7BF†Vâ÷Vç2F†B66Rg&öÒ¢¤×’7&VF—@¦66W2¢¢æB6âVF—B4ÒöæÇ’v†–ÆRF†R76–væÖVçB—2F†V—'2â÷F†W"æÇ—7G26ææ÷@¦÷Vâ÷"VF—BF†B66RâF†RVWVR–æ6ÇVFW2F†R76–væVBæÇ—7Bw2F—7Æ’æÖRà¢2Æö6Âv–æF÷w2FWfVÆ÷ÖVçB6öÖÖæG0 ¥'VâÖ–w&F–öç2Â6VVBF†RÆö6ÂFWfVÆ÷ÖVçBFF&6RÂæB7F'BF†R’g&öÒF†R&W÷6—F÷'’&ö÷C  ¦÷vW'6†VÆÀ¢åÇ67&—G5ÆÖ–w&FRç3ÔFF&6T†÷7B#rãããÔFF&6U÷'B33bÔFF&6UW6W"&ö÷BÔFF&6U77v÷&B#Ç–÷W"ÖÆö6Â×77v÷&Câ ¢åÇ67&—G5Ç6VVBç3¢åÇ67&—G5Ç'VâÖ&6¶VæBç3¦  ¥F†R6VVB—2&W7G&–7FVBFòFWfVÆ÷ÖVçB÷FW7BVçf—&öæÖVçG2â6VVFVBV×Æ÷–VRVÖ–Ç2æBGVÖ×’Öö&–ÆRçVÖ&W'2&RFW&—fVBg&öÒV6‚V×Æ÷–VR6öFRÂ6òF†V—"–FVçF—F–W2Fòæ÷BFWVæBöâ—FW&F–öâ÷&FW"â&W'Vææ–ærF†R6VVB&V6öæ6–ÆW2W†—7F–ær&÷w2æB&W6W'fW277v÷&B†6†W2VæÆW72$U4UEôDTÔõõ55tõ$E3Ó—2W‡Æ–6—FÇ’6WBâÆVv7’&÷w2F†Bö67W’æWvÇ’&W6W'fVBFVÖòÖö&–ÆR&R&WF–æVBæB76–væVBF–ffW&VçB7–çF†WF–2Öö&–ÆRâFF&6Rv÷&²—26öÖÖ—GFVB–âW"ÖÖöGVÆRG&ç67F–öç3²&W'Vææ–ærgFW"f–ÆVBÖöGVÆRf–æ—6†W2ç’&VÖ–æ–ærÖöGVÆRFFâF†R6öÖÖæB&–çG27&VFVBÂWFFVBæB6¶—VB6÷VçG2ÇW2F†R6VVFVBV×Æ÷–VR6öFW2B6ö×ÆWF–öâà ¤4ÒÖ÷VçBfÆ–FF–öâG&VG2çVÆÆæB&Ææ²fÇVW22Ö—76–ærâF†R&÷÷6VBFW&×2’&WGW&ç2f–VÆB×7V6–f–2C#"f÷"Ö÷VçB&F†W"F†â76–ærâ–×Æ–6—B¦W&ò–çFòF†RfVR÷66†VGVÆR6Æ7VÆF÷"à ¢22vÆö&ÂÆÆö6F–öâ+r'B ¥F†R7&VF—B7FvRæ÷r7F'G2B¢¤4Ò„7&VF—B&—6ÂÖVÖò’¢£²F†RöÆB¢¤7&VF—BÆÆö6F–öâ¢¢v÷&¶fÆ÷r7FW—2&WF—&VB'’Äõ2Ö–w&F–öâCövÆö&ÅöÆÆö6F–öæâW†—7F–ær7&VF—B66W2¶VWF†V—"76–væVBæÇ—7BæB7FW†—7F÷'’âW†—7F–ær÷Vâ7FvR÷væW'2&R&WF–æVBv†VâF†RÆÆö6F–öâvR&V6öæ6–ÆW2ÆVv7’&÷w2à ¥F†R7F—fRFVfVÇB7FvRÖ—26VVFVBf÷"'&æ6‚¢Æ–6F–öâ(i"6ÆW2†ÆVB6÷W&6–ær¶VW2F†R6VÆV7FVB4Òô$ÒæB—2æ÷BWFòÖ76–væVB“²&RÔ÷2(i"&RÔ÷2FVÓ²7&VF—BæB&RÕ6æ7F–öâ(i"7&VF—BFVÓ²6æ7F–öâÂ÷7BÔ÷2æBF—6'W'6Â(i"÷7BÔ÷2FVÓ²2(i"2FVÒâv÷&¶ÆöBW6W2F†R7FvRÖvV–v‡BæB66—G’6âFVÒÂÖVÖ&W'6†—æB7FvRÖÖVF—G2&R7V&Ö—GFVBF‡&÷Vv‚¢¤Ö7FW'2(i"÷&væ—6F–öâ(i"FV×2¢¢æB7F’VæF–ærVçF–ÂF–ffW&VçBWF†÷&—¦VB6†V6¶W"&÷fW2F†VÒâVffV7F—fRFFW2&R&WF–æVBv†VâÆFW"ÖVÖ&W'6†—÷"7FvRÖÖfW'6–öâ—2&÷fVBà ¥7FvRVçG'’7&VFW2öæR–FV×÷FVçBÆÆö6F–öâWfVçBâVÆ–v–&ÆRW6W'2×W7B&R7F—fRÂ–ââVffV7F—fRFVÒÖVÖ&W'6†—æB66÷RÂf–Æ&ÆRFöF’ÂæB&VÆ÷r66—G’â–bæòöæRVÆ–f–W2ÂF†R66R&VÖ–ç2–âF†RFVÒVWVRæBÆW'G2&R&V6÷&FVBf÷"F†BFVÒÖævW"æB7WW"FÖ–ââF†R&VBÖöæÇ’¢¤ÆÆö6F–öâ¢¢vR—2f—6–&ÆRöæÇ’Fò5UU%ôDÔ”ââ—BÇ6ò&V6öæ6–ÆW2W†—7F–ær66W2æB66W2v†÷6R7W'&VçB÷væW"—2öâÆVfR÷"–æ7F—fS²F†R6W'fW"&6¶w&÷VæB6†V6²&WVG2F†—2WfW'’Ö–çWFRâ7FvRF–ÖRÖÆ–Ö—B'&V6†W27&VFRÖævW"ÆW'Bâf÷"7&VF—BÂF†R6VVFVBFVÒÖöæÇ’76–vç27&VF—BæÇ—7BÆWfVÂÖVÖ&W'3²†–v†W"7&VF—BFVÒÆWfVÇ2&RÖVÖ&W'2f÷"F†R&VÆFVB&Wf–Wr7FvRÂæ÷BF†RæÇ—7BVWVRà ¢222FWfVÆ÷ÖVçBæBFW7BÆöv–ç0 ¤ÆÂ7–çF†WF–266÷VçG2&VÆ÷rW6RF†RÆö6ÂDTÔõôTÕÄõ”TUõ55tõ$FfÇVRâF†W6R66÷VçG2&R7&VFVBöæÇ’v†VâTåd•$ôäÔTåF—2FWfVÆ÷ÖVçB÷"FW7BâW†×ÆS¢FVçc¤DTÔõôTÕÄõ”TUõ55tõ$BÒ$Æö6ÄFVÖõ77v÷&C#2&à §ÂFVÒò&öÆRÂV×Æ÷–VR6öFW2À§ÂÒÒ×ÂÒÒ×À§Â6ÆW2Â4ÓÂ4Ó6Â$ÓÀ§Â&RÔ÷2Â$Tõ3Â$Tõ3&Â$Tõ36À§Â7&VF—BæÇ—7G2Â5$TD•DäÅ•5CÂ5$TD•DäÅ•5C&Â5$TD•DäÅ•5C6À§Â7&VF—B&÷fW'2Â5$TD•DÔu#Â5$TD•DÔu#&Â$Tt”ôäÄ5$TD•CÂ$Tt”ôäÄ5$TD•C&Â44óÀ§Â6æ7F–öâÂ4ä5D”ôãÂ4ä5D”ôã&Â4ä5D”ôã6À§Â÷7BÔ÷2Âõ5Dõ3Âõ5Dõ3&Âõ5Dõ36À§Â2Â3Â3&À§Â7WW"FÖ–âÂ5UU#À ¥F†R6VVB&–çG2F†R6÷'&W7öæF–ærFWFW&Ö–æ—7F–26VVBæ–çfÆ–FVÖ–Ç2æB7&VFVB÷WFFVB÷6¶—VB6÷VçG2â—BFöW2æ÷B&–çBF†R77v÷&BâF†R'&æ6‚FVÖò7F'G2v—F‚&RÔ÷2v÷&¶ÆöBöâöæRÖVÖ&W"6òÆÆö6F–öâ&Ææ6–ær—2f—6–&ÆRà ¢222ÆÆö6F–öâfW&–f–6F–öà ¤g&öÒ÷vW%6†VÆÂBF†R&W÷6—F÷'’&ö÷BÂÇ’Ö–w&F–öç2æB6VVBW6–ærF†RW†—7F–ær&ö¦V7B67&—G2ÂF†Vâ'Vâ67&—G5ÅÇFW7Bç3æB67&—G5ÅÆS&Rç3à ¢22vÆö&ÂÆÆö6F–öâ+r'B  ¥F†R¢¤ÆÆö6F–öâ¢¢vR†2Væ76–væVBÂ76–væVBæBv÷&¶ÆöBF'2v—F‚FVÒÂ7FvRÀ¦'&æ6‚ÂW6W"ÂDBæBÆ–6F–öâÖçVÖ&W"f–ÇFW'2â7WW"FÖ–â6VW2ÆÂFV×3²FVĞ¦ÖævW"6VW2öæÇ’FV×2f÷"v†–6‚F†W’&RF†RVffV7F—fRÖævW"ââÆ–6F–öâ×7FvP¦66R¶VW2—G26VÆV7FVB4Òô$ÒæB—2æWfW"WFòÖ76–væVBà ¤ÖçVÂ76–vâÂWFòÖ76–vâÂ'VÆ²76–vâæB(	Ä&Ææ6R7&÷72FVŞ(	Ò÷W&FRöâF†R÷væ–æp§7FvRFVÒöæÇ’â6æF–FFRÆ—7G2W†6ÇVFR÷WBÖöb×66÷RÂVæf–Æ&ÆRÂgVÆÂÖ66—G’æ@¦6öæfÆ–7BÖ&÷VæBV×Æ÷–VW3²W†6ÇVFVB6öæfÆ–7G26†÷r6†÷'B&V6öâöâ†÷fW"â&V76–væÖVç@§&WV—&W2&V6öââV6‚7F–öâ&V6÷&G2âVF—BWfVçBæBV&Æ—6†W2â–âÖ76–væÖVç@¦æ÷F–f–6F–öââFVÒÖævW'26â6WBÆVfRFFW2f÷"F†V—"÷vâFVÓ²÷Vâ66W2&P§&V6öæ6–ÆVB–ÖÖVF–FVÇ’à ¥7WW"FÖ–â6â&WGW&â66RFò—G2&Wf–÷W2&V6÷&FVBv÷&¶fÆ÷r7FWv—F‚&V6öâà¤FV6—6–öâ—2&VÖ–â&W7G&–7FVBFòF†RÖF6†–ærWF†÷&—G’&öÆRÂæBF†R66RvR6†÷w0¦&VBÖöæÇ’&ææW"Fò7WW"FÖ–ââÆÆ÷u÷7WW%ö÷fW'&–FV—2ôdc²F†R6V6öæBÖ&÷fW ¦÷fW'&–FR7F–öâ—2æ÷BVæ&ÆVB–âF†—2'BÂ6òâFÖ–â6ææ÷B'—72FV6—6–öâ&öÆRà ¤–âFWfVÆ÷ÖVçBæBFW7BÂ7WW"FÖ–â6âW6R¢¥f–Wr2W6W"¢¢v—F‚6VVFV@¦6VVBæ–çfÆ–F66÷VçG2âF†R’fÆ–FFW2F†R÷&–v–æÂ7WW"FÖ–â6W76–öâæB6–væV@§f–Wr6öö¶–RÂ&V¦V7G2F†RfVGW&R–â&öGV7F–öâÂæBVF—G2&÷F‚VçG'’æBW†—BâF†R §6†÷w2W'6—7FVçB(	Åf–Wv–ær2(
n(	Ò&ææW"v—F‚âW†—B7F–öâà