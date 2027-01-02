# Delivery status

| Phase | Status | Verified | Unverified | Open defects |
|---|---|---|---|---|
| 0 — BASELINE AND TOOLING | Baseline recorded | MySQL 8.4.13, ten upgrades, two seeds, BM login and assigned lead, PDF, Ruff, compileall, tests, build | Windows PowerShell 5.1, existing DB upgrade, full UI | T05, U01–U05, A01–A10 |
| 1 — UI FOUNDATION | Implemented with verification limits | Shared feedback, checklist, seeded role menus and BM preview | Windows, full live handoffs, every legacy form | U05, U06, A01–A10 |
| 2 — APPLICATION STAGE DEFECTS | Implemented; live happy path passed | Isolated MySQL lead conversion, Application forms, documents/PSR, linked nominee, query and Sales Submission to Pre-Ops | Windows, existing DB, exhaustive negative paths, downstream consumers and full click benchmark | A02, A04–A10 (partial / later scope), T05 |
| 3 — PARTIES (MULTIPLE CO-APPLICANTS AND GUARANTORS) | Waiting | — | All | See DEFECTS.md |
| 4 — ALLOCATION, TEAMS, NOTIFICATIONS | Waiting | — | All | See DEFECTS.md |
| 5 — PRE-OPS | Waiting | — | All | See DEFECTS.md |
| 6 — CREDIT | Waiting | — | All | See DEFECTS.md |
| 7 — eNACH (EASEBUZZ) COMPLETE | Waiting | — | All | See DEFECTS.md |
| 8 — SANCTION TO DISBURSAL | Waiting | — | All | See DEFECTS.md |
| 9 — END-TO-END TESTING AND HARDENING | Waiting | — | All | See DEFECTS.md |

## Phase 0 execution

- Python 3.12 with pypdf 7.4.0. Backend 186 passed, 6 subtests, 2 warnings. Entire pytest suite including backend 278 passed, 8 subtests, 5 warnings.
- Vitest 126 passed in 30 files. Vite built with chunk and lucide warnings.
- Fresh local MySQL, no Docker. Seed summary created/updated/skipped 216/0/32 then 0/0/213. No existing shared database used.
- Playwright 1 passed, 13 failed. Only the seeded Hyderabad BM test used live APIs. Fixture failures are listed in DEFECTS.md. The runner returns failure. Windows scripts unverified.
- Direct Python requirements pinned. The isolated runner uses temporary credentials, never reuses an existing server, and removes only schemas created by this run.

## Manual check in a dedicated local development environment

1. Use local MySQL 8, Node 22 and Python 3.12. Install requirements-dev.txt, run npm ci in frontend, install Playwright Chromium. Set MYSQL_ROOT_PASSWORD and DEMO_EMPLOYEE_PASSWORD (12+ characters), SESSION_SECRET (32+ random bytes), SESSION_COOKIE_SECURE=0 and a stable INTEGRATION_ADAPTER_ENCRYPTION_KEY (Fernet). Keep existing keys. Use the same PowerShell session for setup, seed and API.
2. Run scripts/test.ps1 then scripts/e2e.ps1 with ports 8000 and 5173 free. Inspect each failing spec before starting manual servers.
3. Run scripts/setup.ps1 -DatabasePrefix ayodhya_phase0 on a dedicated local prefix. Run scripts/seed.ps1 twice. Confirm repeat counts and unchanged case progress. No reset is needed.
4. Run scripts/run-backend.ps1. In another terminal run npm --prefix frontend run dev. Open http://localhost:5173. Use the demo password from the environment.
5. Sign in as DEMO_BM_HYD and open Leads. Confirm LD-BM-HYD-DEMO-001 under Hyderabad. Check menu visibility and scrolling at each width. Sign out between users.
6. Check SM001 for sales, PREOPS001 for APP-PREOPS-KYC-DEMO-001, CREDITANALYST001 for assigned Credit work, CREDITMGR001 for manager visibility, SANCTION001, POSTOPS001 and QC001 for their queues, and SUPER01 for administration. Compare access to the assigned branch and role. Record discrepancies, do not approve or reset a shared case.

## Phase 1 execution

- Backend pytest passed 187 tests and 6 subtests with 2 warnings. Full pytest including backend passed 279 tests and 8 subtests with 5 warnings. Ruff F821/F401 and compileall passed. Vitest passed 130 tests in 31 files.
- Playwright passed 31 of 31 in the final run. 18 used live APIs (17 seeded menus and the Hyderabad BM sign-in and lead). 13 used fixture APIs. Screenshots and layout checks covered 1366, 1536 and 1920 px. Production build passed with bundle size and lucide warnings.
- The isolated runner applied all migrations and seeded twice (216 created, then 0 created and 0 updated). Tests use Chromium on Linux. Windows PowerShell 5.1 and existing installations are unverified.
- Pre-Ops, Credit and Application UI transitions use fixture APIs. No shared workflow or approval data was changed. Fresh seed lacks an effective approved Personal / Employee product. Read-only lead preview and the conversion guard are covered. Successful live conversion, KYC, credit decisions, document packs and eNACH are outside this verification.

## Phase 1 manual checks

Use the existing local demo password. Sign out between accounts. Do not reset data.

1. At 1366×768, 1536×864 and 1920×1080 sign in as DEMO_BM_HYD, collapse and expand the navigation. Open Leads and open LD-BM-HYD-DEMO-001. Scroll and check the summary, stage list and lead details. When there is no effective approved product, check the explanation beside Convert to Application and click Retry.
2. Compare BM001 and DEMO_BM_HYD. BM001 manages a team and sees Allocation. Both have Leads. Use SM001 for the non-manager sales menu. Check PREOPS001, CREDITMGR001, SANCTION001 and QC001 for Allocation.
3. Use CREDIT001, CREDITANALYST001, REGIONALCREDIT001, CCO001, PRESAN001, POSTOPS001 and DISBURSEMENT001 for the operations menu. Check POLICYMAKER01, POLICYAPPROVER01 and SUPER01 for Masters and Settings.
4. In a local browser with DEMO_BM_HYD, go offline before opening Leads, restore the connection and click Retry. Check the error toast can be dismissed and the lead list returns. On a disposable draft open a party removal dialog and cancel. Confirm the party remains.
5. With PREOPS001 open APP-PREOPS-KYC-DEMO-001. Check the consent explanation and pending checks. With CREDITANALYST001 open an assigned case. Collapse the stage panel and check that the return control, when available, stays inside it.


## Phase 2 manual verification (PowerShell 5.1; Windows unverified)

- Use a dedicated local database prefix or an existing development installation; never reset
  a shared case. Run `git pull --ff-only origin development`, install requirements-dev.txt and
  frontend dependencies, then run `scripts/test.ps1` and `scripts/e2e.ps1` with the real local
  MySQL password in MYSQL_ROOT_PASSWORD. Ports 8000 and 5173 must be free for E2E.
- For manual setup use `scripts/setup.ps1 -DatabasePrefix ayodhya_phase2`, then explicitly run
  `scripts/seed.ps1` with DEMO_EMPLOYEE_PASSWORD set. Run `scripts/run-backend.ps1` in that
  session and `npm --prefix frontend run dev` in another. Use existing SESSION_SECRET and
  INTEGRATION_ADAPTER_ENCRYPTION_KEY or generate local keys before setup.
- Sign in as POLICYMAKER01 and POLICYAPPROVER01 (separate accounts) to configure and approve
  Personal / Employee STANDARD and its document checklist through Masters. Configure branch
  working hours, holidays and TAT policies. The synthetic E2E catalogue is not for manual use.
- DEMO_BM_HYD: choose Hyderabad and open LD-BM-HYD-DEMO-001. Convert, edit Borrower and wait
  for Saved hh:mm, switch to Financial and back, confirm persisted data. Complete Borrower,
  Financial, References, Parties, Nominee and Communication as required by approved policy.
- Documents: upload allowed checklist files twice; check reset and success; try invalid
  format and retry. PSR: enter visit data, upload house, business and selfie photos with
  capture time and coordinates according to product rules.
- Select a saved related party as nominee, confirm autofill and edit the party, reopen the
  nominee. Check Other person, relationship and adult validation.
- Raise a linked query, respond, ask SUPER01 to clear/reopen/clear it. Check the paused clock
  and blocked submit while outstanding. Complete the remaining checks, confirm Application
  Entry tick, then click Sales Submission. Check Pre-Ops / Document Scrutiny and that Sales is
  locked. PREOPS001 is the existing Branch 1 practice login; Hyderabad requires a scoped
  Pre-Ops employee through normal assignment. Do not start KYC as part of this phase.
- Passwords for all demo logins are the configured demo seed password (not a published secret).


## Phase 2 execution

- Python backend: 194 passed, 6 subtests, 2 warnings. Whole pytest suite: 286 passed,
  8 subtests, 5 warnings. Ruff F821/F401 and compileall passed. Frontend: 131 tests in
  31 files passed; production build passed with lucide and chunk-size warnings.
- Real local MySQL 8.4.13, all migrations, two seed runs (216 created then 0 created / 0
  updated). Test-only synthetic catalogue and approved working hours in disposable schemas.
  The normal seed still requires approved product configuration. No shared case was changed.
- Full Playwright run initially had 30 passed, 1 failed (PSR upload). Two defects were
  found in the live browser: capture timestamp alias and disabled multipart fields. Both
  corrected. Final focused MySQL Playwright run passed 1/1 in 19.4 seconds, including seven
  checklist uploads, three PSR photos, linked nominee, query round trip, draft persistence,
  automatic Application Entry completion and Sales Submission to Pre-Ops with persisted lock.
  Final complete regression run: 31 passed (1.1m), 18 live API tests (one full Application
  workflow and 17 seeded role-navigation tests), 13 fixture API tests. No failures.
- Click comparison for one draft editing/navigation task: old controls required opening
  Borrower, Save draft, opening Financial (3 clicks); new browser test opens Borrower,
  waits for autosave, opens Financial (2 clicks). This is a workflow action count, not a
  full measured before/after UX benchmark.
- Windows PowerShell scripts, existing local database upgrades, all negative UI paths,
  every query link/assignee (currently role-based), nominee downstream consumer and full Pre-Ops processing remain
  unverified. No Phase 3 work started.

## Phase 2 follow-up — consistent Application workspace navigation

- Direct Application Register links and lead conversion now open the same intake workspace for linked Application-stage cases. The route uses the real server-returned link, not a guessed ID. No case data, permission or approval is updated by navigation.
- Older string-only configurations display known informational and later-stage tabs with appropriate non-blocking metadata; structured product tab configuration and server validation remain authoritative.
- Real isolated MySQL / Chromium verification: Hyderabad BM converted the assigned lead, reopened it by canonical case URL, saw the Application sections (including Bank Summary), and completed the same workflow through Sales Submission. Fixture SM test also reopens via the canonical route. Backend: 194 passed, 6 subtests passed, 2 warnings. Frontend: 133 passed, 31 files. Full Playwright suite: 31 passed (1.1m). Build and compileall passed.
- Existing unlinked cases and Windows PowerShell 5.1 are unverified; no reset or backfill is required by this frontend change.

## Phase 2 follow-up — mandatory document checklist and visible workflow rail

- Application case details now return the approved document catalogue projected against the same rule registry as Sales Submission. Mandatory/optional rows are separate; duplicate uploads cannot count as different requirements. Upload-ready rows distinguish upload evidence from Pre-Ops review. Required codes missing approved upload configuration are explicitly identified; no documents or product policies are invented or backfilled.
- Linked canonical review decisions are read by the case's storage key, matching the same physical upload without changing data. Rejected-only categories no longer count as uploaded; pending review is accepted for Sales readiness. BM is denied review; an authorised admin review after the Pre-Ops handoff is reflected by the checklist.
- Application sections are now a single sticky tab strip, with a separate coloured workflow rail. Future stages stay visible and locked; the real BM browser test verifies all eight stages at 1366/1536/1920px. No database migration, reset, or permission change is needed for this fix.
- Verification: backend 195 passed (plus 6 subtests; 2 warnings), frontend 133 passed, build and compileall passed. Full Playwright on isolated MySQL with canonical review regression: 31 passed (1.1m). Existing Windows database and PowerShell 5.1 are unverified.

- After the final layout adjustment, the focused BM (real MySQL) and SM browser regressions both passed (2 passed, 23.6s).

## Phase 2 follow-up — stale branch selection and expanded navigation

- The supplied Windows log was at commit `4160f8e`, before the independent workflow rail/checklist change, and showed successful Branch 5 requests followed by repeated Branch 1 denials.
- Login and Application options exclude inactive, deleted, future and expired branches using the same predicate as branch authorization. Super Admin retains its existing global access to effective branches; ordinary employees retain only active role assignments. A read-only authenticated session refresh recovers from cached branch denials, while incompatible case links are cleared rather than rewritten into another branch.
- Added an effective-date/access regression and browser coverage for stale branch URLs, cached branch choices, one Application section strip and non-overlapping stage buttons with the global sidebar expanded.
- Backend: 196 passed, 6 subtests, 2 warnings. Frontend: 133 passed (31 files); production build and compileall passed. No data reset, new migration or privilege bypass; existing Windows branch configuration and PowerShell execution remain unverified.

- Full Playwright suite on isolated MySQL: 31 passed (1.0m), including stale branch recovery and expanded Hyderabad BM navigation at three desktop widths.

## Phase 2 follow-up — missing document dropdown options and compact upload UI

- The seed migration creates seven Personal / Employee Loan checklist versions awaiting maker-checker approval. An approved product can still reference unapproved or incomplete document versions in an older installation. The actual status of the reported Windows database is not known; the new catalogue exposes the precise reason for each unavailable category.
- An unavailable document is listed but cannot be selected for upload. Only approved, effective, mapped document versions with upload limits are accepted by the backend. No existing business data is changed and no approval is automated.
- Manual recovery: sign in as an authorised policy checker (demo `POLICYAPPROVER01`), open Masters > Products > Documents, filter Pending approval, inspect and approve the mapped versions individually. If a document is not mapped or its limits/effective dates need revision, the maker (`POLICYMAKER01`) creates the corrected version/mapping on a new product version and a separate checker approves it. BM (`DEMO_BM_HYD`) opens the existing draft, selects Documents Upload and Refresh checklist. No reseed or case reset is necessary.
- Upload controls now appear before the checklist, with normal-sized checkboxes, compact tabs, file format/size guidance, optional preview and upload history. Existing uploads are retained. Windows database and PowerShell 5.1 execution remain unverified.
- Verification: backend 197 passed, 6 subtests, 2 warnings; frontend 133 passed (31 files); production build and compileall passed. Initial Playwright run: 30 passed, 1 Query inbox timeout while the frontend was being adjusted; a clean isolated BM rerun passed (22.8s). Final full isolated MySQL/Chromium suite: 31 passed (1.1m), including one-approved/six-pending master scenario, forbidden BM approval and unapproved upload, checker approval, seven real uploads, reset, Sales Submission, canonical review, and alignment at 1366/1536/1920px. Screenshots inspected at these sizes. Existing Windows data, PowerShell scripts on Windows, and manual master-filter UI operation are unverified.

## Phase 2 follow-up — Allocation queue on split MySQL schemas

- The Windows error log showed MySQL 1146 and a SQLAlchemy cartesian-product warning on the Allocation queue. Reflected Identity tables were joined into a query executed against LOS; the previous latest-assignment correlation fix did not address this database boundary. The queue now reads LOS cases and assignments independently, selects the latest current-stage assignment by a correlated alias, and enriches rows using Identity team and effective stage mappings. The authenticated manager/team filter, assignment candidates, conflict restrictions and audit lifecycle are retained.
- Added real MySQL/Playwright assertions to seeded role navigation: open Allocation and require a successful queue response for managers, check unique case IDs and team metadata, check filtered overview and unauthorized team/non-manager denials. No database migration, duplicate table, seed reset or permission grant is needed.
- Verification: backend 197 passed, 6 subtests and 2 warnings; frontend 133 passed (31 files), build and compileall passed. Initial isolated MySQL/Chromium suite: 31 passed (1.2m), with a SQLAlchemy warning still emitted on the latest-assignment join. Added explicit matching case/stage join conditions and reran the full suite: 31 passed (1.0m), zero allocation queue failures or SAWarning messages in the browser runner log. Real BM/Pre-Ops/Credit Manager/Sanction/QC/Super Admin queue calls and team filters succeeded, unauthorized SM/foreign team calls returned 403. Windows execution and real assignment mutations from the Allocation screen remain unverified.

## Phase 2 follow-up — organisation mapping and allocation workspace

- Staff directory includes branch filter, employee/role search, branch effectiveness and inactive-access reasons; reporting manager selector shows active BMs for the selected branch. Profile edits preserve other branch assignments and never return password hashes. Session branch choices display the actual master name.
- Settings > Employee access selects staff by branch and shows assignment actions and audit. Super Admin requests an SM/BM transfer with a reason and (SM only) a destination reporting BM; independent administrator approves under Governance > Pending Approvals. The selected branch role moves on approval only. Open applications/leads, source team memberships and BM reports must be reassigned explicitly first. Other role transfers, future-effective scheduling and automatic case reallocation are not implemented.
- Teams uses named branch options; Allocation shows queue counts, branch/customer names, application-number alerts, workload and responsive filters. Organisation menu visibility respects its permissions; the full LOS stage/action permission registry and global stage-team resolution were not redesigned.
- Verification on this revision: backend 200 passed, 6 subtests, 2 warnings; expanded backend/tests 292 passed, 8 subtests, 5 warnings; frontend 134 passed, production build and compileall passed. Focused MySQL/Chromium organisation transfer test 1 passed (19.9s), with screenshot inspected. Windows PowerShell and existing Windows data remain unverified. No schema migration or business data reset is required.
- Final full isolated MySQL/Chromium Playwright regression: 32 passed (1.1m), including the new branch transfer test, lead conversion through Sales Submission, Pre-Ops and all seeded role menus. No Phase 3 work started.

## Phase 2 follow-up — personal details, address and customer registration

- Added customer creation before conversion for unconverted leads, with saved drafts, reference personal fields, conditional spouse and sub-occupation, structured two-address capture and server-side PIN master lookup, and review/submission. Registration creates a stable customer code only after the server accepts the mandatory profile. Existing converted cases are not reset.
- Customer migration `0003_customer_onboarding` adds nullable profile, original lead reference and PAN uniqueness constraints; no backfill. Drafts store data on the lead, not in the customer master. The LOS row lock serializes conversion; customer identity creation is idempotent across a failed LOS link, but the two databases are not one distributed transaction. Retry the original lead rather than creating another one.
- Borrower data is prefilled without marking KYC verified or bypassing approved document, bank, PSR or other Sales Submission requirements. A registered customer profile is visible in Borrower, and identity fields are read-only for this application.
- Initial occupation/identity/proof choices are built into the feature. OTP verification, identity correction, verified referral lookup, configurable demographic master and district master remain outside this increment. Existing cases/legacy-only creation endpoints are unchanged.
- Manual: stop both servers, pull development, use local `scripts/migrate.ps1` with the actual database password and existing prefix (backup first), launch backend and frontend; sign in as DEMO_BM_HYD or SM001 and create a new lead with synthetic test details. Confirm no ID on draft, fill required customer information, submit, and reopen the same application/customer ID. Use a new lead if the practice lead has already been converted; do not reset existing data.
- Actual verification: backend 204 passed (6 subtests, 2 warnings); expanded backend/tests 296 passed (8 subtests, 5 warnings); frontend 134 passed (31 files), production build and compileall passed. First full isolated MySQL/Chromium suite 32 passed (1.3m); final suite 32 passed (1.7m) including draft persistence without ID, incomplete conversion rejection, submitted customer profile retrieval and same ID on retry, Personal / Employee loan through Sales Submission, and existing role navigation. Lead screenshot inspected at 1366px. Existing Windows data, upgrade execution on Windows and PowerShell 5.1 remain unverified.

## Phase 2 follow-up — unavailable legacy product configuration

- The reported case `APP-DEMO-005` references `LAP/STANDARD`; current seed uses `LAP_MORTGAGE` variants without rewriting existing cases. Missing, inactive, expired or unapproved product versions must not prevent authorised history access. Read-only case summary reports the precise product code and the required administrative action; legacy mutation/readiness/eligibility handlers fail closed with 409. Branch checks and product maker-checker are unchanged.
- Review Masters > Products for the **exact** product/sub-product and its active status, approval and effective dates; publish a business-approved version through separate maker and checker, or investigate an explicitly approved migration of the legacy case. Never silently substitute a different product or reset data. Existing Windows product records were not inspected.
- Regression: expanded backend/tests 297 passed, 8 subtests, 9 warnings; frontend 134 passed. New focused SQL-backed legacy case test passed (read-only, history, 409, 403, 404 and restored approved detail). Windows case and live browser flow for this specific defect are not verified.

## Phase 2 follow-up — approved checklist product mapping

- Document master now identifies product/sub-product, exact version, effective mapping and upload availability. Filter mapped/unmapped documents for a specific product version, open that product, and revise the approved version safely via a new draft. Missing required categories are visible; the mapping selects one version per canonical category. Checker reviews the saved mapping, not unsaved maker selections. Product revision copies applicable charges and publishes their snapshot.
- Product publication validates mandatory configured categories, effective dates, upload limits and approval of mapped documents. Existing approval requirements for product terms/charges and separate checker are not relaxed. Document mapping writes are audited and serialized with product approval.
- Manual: log in as POLICYMAKER01; Masters > Products > Documents; select Personal / Employee Loan / STANDARD and the effective approved version (or existing pending draft). For a missing mapping, open product document mapping; create a new draft if approved; select Aadhaar, PAN, Address Proof, Photograph, Salary Slips, Bank Statement and Employment ID as required by the product; save document mapping. If charge mapping is missing, configure the business-approved applicable charge(s) and save. Use POLICYAPPROVER01 to approve any pending checklist/charge versions and then publish the product draft. Return to DEMO_BM_HYD and the same application; Documents > Refresh checklist; upload only the newly enabled required files. Password is the locally configured DEMO_EMPLOYEE_PASSWORD; no seed reset or migration required.
- Verification: backend 298 passed, 8 subtests, 9 warnings; frontend 136 passed (32 files), build and source checks passed. Focused isolated MySQL/Chromium: 2 passed (35.6s); full regression: 32 passed (1.3m), including document version approval without immediate activation, product mapping approval, updated PAN limit on the existing case, all seven uploads, Sales Submission and Pre-Ops. The product-master mapping interaction is covered by component tests; the Application screenshot was inspected at 1366px. The existing Windows database and its actual approved charge/document records remain unverified.

## Phase 2 follow-up — independent product document mapping

- Product terms/charges retain their own approval cycle. Use Products > Product Document Mapping to choose an effective loan variant, select multiple exact document versions, set mandatory/review flags, and submit with a reason. A different checker approves or rejects with remarks; prior mapping stays active until approval. The new mapping becomes effective immediately and is inherited by later terms versions. No product or document master version is created just to add an existing approved document.
- LOS migration `0047_document_mapping_revisions` adds independent mapping history with before/after, maker, checker, decision and effective date. Existing assignments are used as fallback before first independent approval. Existing uploads are not deleted; new approved requirements can affect in-flight applications. No Phase 3 changes.
- Manual: back up the existing database, stop servers, pull development and run `scripts/migrate.ps1` with the actual existing MySQL credentials/prefix. Login POLICYMAKER01, select Personal / Employee Loan / STANDARD, map all required approved documents, enter reason, submit. Login POLICYAPPROVER01, approve any pending document master versions first, then open same mapping, enter remarks, approve. Login DEMO_BM_HYD, reopen the same Application > Documents > Refresh checklist; verify uploads are available and product terms version has not changed. Use local DEMO_EMPLOYEE_PASSWORD.
- Verification: 298 backend tests (8 subtests, 9 warnings), 136 frontend tests (32 files), production build and compile checks passed; the API regression checks mandatory/duplicate rejection, pending revision, self-approval, rejection and unchanged product history. Real isolated MySQL/Chromium Playwright regression verified lead conversion, Sales Submission, Pre-Ops, seeded role menus and independently approved PAN mapping on the existing BM application. The new mapping workspace is covered by component tests; checker API and resulting BM screen are covered by live browser regression, not manual Windows UI testing. Existing Windows database and its approved business records remain unverified.

## Allocation approval serialization hotfix

- Fixed pending-change JSON snapshots containing SQL date, datetime and Decimal values, including an existing allocation team member's effective dates. Only audit JSON fields are encoded; the active membership remains unchanged until a different authorized checker approves.
- Regression coverage: full pytest 299 passed, 8 subtests passed (9 warnings); focused Playwright organisation-access on isolated real MySQL 1 passed, including an edit of an existing dated team member, unchanged capacity before approval, same-maker denial and approved capacity update.
- No schema migration or permission grant introduced by this patch. Existing Windows database and the reported Hyderabad case assignment were not accessed or verified. Full browser suite was not rerun for this hotfix.

## Branch-aware allocation and multi-branch team coverage

- Stage team selection now resolves the application's branch: an effective branch-specific mapping wins over a region mapping and a global fallback. Unassigned cases resolve the current approved mapping; existing assigned cases retain their recorded team in the queue. Stage entry and return routing use the same branch-aware resolver.
- In Masters → Teams, add a branch team for local ownership or a global team for shared coverage. Under Team members, select one or more exact branches grouped by region (including different named regions). One pending request inserts branch memberships together after separate checker approval; duplicate overlapping memberships reject the entire approval. Existing single-record edits are preserved. Region selection is a snapshot of selected branches, not automatic access to newly opened branches. Legacy numeric region scope remains supported.
- Grant the employee the correct stage role for each branch separately in Settings → Employee access, with approval. Team membership never grants branch login access. Manual/automatic candidates require approved branch access and stage role, team scope, member scope, availability, capacity and conflict checks. Branch-filtered team/workload lists and common eligible candidates for bulk assignment are shown; workload counts remain employee-wide, not additional capacity per branch.
- No database migration or automatic permission grants. Reconciliation uses the branch-aware map and preserves existing owners when no effective target mapping exists. Configuring teams/stage maps remains required for branches previously using only the Branch 1 seed mapping.
- Verification: 302 backend pytest passed (8 subtests, 9 warnings); 137 Vitest passed across 33 files; Vite production build passed (chunk warning); isolated real MySQL organisation-access Playwright 1 passed, including two approved branch grants, multi-branch membership approval, same-maker denial, duplicate prevention and branch-scoped workload. Full browser suite, existing Windows data, full live case handoff/auto-retry across every branch and concurrent cross-team assignment were not rerun.

## Reference master date hotfix

- Optional blank effective, empanelment and agreement dates are stored as SQL NULL rather than empty strings; malformed date types/values, blank required holiday dates and reversed ranges (including partial updates) return 422. Existing date values are preserved when omitted.
- Reference master forms send null for empty dates. The HTML entry now links the existing Ayodhya logo as favicon. No database migration, role changes or approval bypass.
- Verification: 303 backend tests passed (8 subtests, 9 warnings), Vite production build passed (chunk-size warning), isolated real MySQL/Chromium Playwright 1 passed (Cities, Pincodes, Reason Codes API save with empty dates, invalid date rejection, Cities form save, workflow and branch cases GET 200 for all seeded branches). Existing Windows database, reported GET 500 root cause and full browser suite not verified.

## Session restore follow-up

- Revalidate cached employee profile via /api/session before loading protected workflow or branch cases. Restore fresh approved branch roles and route; invalid/expired session returns to sign-in with a persistent message, not a dashboard with stale access. A 401 on the session verification itself is expected when the cookie is expired.
- No schema, credential, expiry, role or approval policy changes. 137 Vitest passed; Vite build passed; 12 existing mocked Playwright tests and 2 focused session tests passed (one mocked, one real isolated MySQL with stale branch, removed cookie and re-login). First live regression run failed because its request recorder still included a previous page's in-flight lead request; after waiting for the initial page's requests to settle, the rerun passed. Full live browser suite and existing Windows session not verified.
- Application Register remains selected-branch scoped. For a Hyderabad case, select Hyderabad with approved PREOPS access; assignment/team membership alone does not grant access. A cross-branch personal work queue is not added by this session change.

### Pre-Ops review and Credit ownership handoff (2026-12-18)
- First global Credit allocation now creates the Credit workflow state, keeps the active owner and assignment history synchronized, and clears stale ownership when a case becomes unassigned. Existing cases with a missing owner are repaired at startup/maintenance only when the current allocation, summary, approved team, active membership and branch role agree.
- Credit CAM still denies unassigned or different analysts. The UI displays the server's access explanation instead of a generic retry message. CAM draft reads also enforce assigned-case access.
- Pre-Ops can review saved borrower, parties, financial, bureau and bank summary records without editing them. PAN/DOB and available identity/address/bank values prefill KYC fields; document previews stay tied to the selected checklist group.
- Verification: 146 LOS/identity backend tests passed (6 subtests), 138 frontend unit tests passed, production build passed, and the mocked browser Pre-Ops workflow including saved PAN/DOB and co-applicant checks passed. The user's existing Windows/MySQL dataset and the full live Credit handoff were not accessed; a genuinely different analyst assignment still requires manager reassignment.

## Document workflow — Part A foundation (2026-12-21)

- Added independent versioned product/sub-product/language policy with all nine stages, conditional
  requirements, generation/verification stage, signer roles, signing method, stamping and ordering.
  Personal/Employee rules are repeatable unapproved suggestions; no invented approved templates.
- Template master supports static text-field fillable PDF mapping and flattening without an added
  footer, HTML draft edit/version workflow, active flag, standard data dictionary and read-only
  real-case preview with missing fields grouped by owner. Same-maker approval denied; original
  template and issued/signed record history unchanged.
- Added universal Documents navigation fallback, Query badge, stage policy display and a document
  request form (party, reason, due date) using the existing query API.
- Part A remains **partial**: see DOC-A-01 through DOC-A-06. Parts B, C and D have not started.
- Tests: frontend 176 passed in 38 files; build passed (existing chunk-size warning).
  Playwright attempted twice; first run had one launch failure, one interrupted and 15 not run;
  system Chromium retry had one launch failure and 16 not run (browser executable missing).
  No successful browser test or viewport validation. SQLite migration idempotency tested.
- Final backend run: 390 passed, 8 subtests passed, 9 warnings; pinned pypdf 7.4.0.
  Preview API, independent checker, stale revision, PDF flattening and migration regressions passed.

## Document workflow — Part B (Sanction)

- Approved policy now drives new Sanction generation, with conditional insurance, KFS without
  stamp, approved fee/data validation, pinned revision and integrity hashes. Existing legacy
  issued records are retained. Repeated issue is idempotent; identical PDFs are rejected.
- Configured manual verification and local MOCK confirmation require every required signer;
  configured transition preserves the assigned summary owner. SignDesk UAT submits each configured
  document separately, saves request references and signer links, blocks repeat creation, and does
  not infer acceptance from invitation creation. No real transport was exercised.
- Tests: final backend 399 passed, 8 subtests passed, 9 warnings (first full run had one architecture
  failure, corrected by exporting the public interface). Frontend 177 passed across 38 files;
  production build passed with chunk-size warning; Python compileall and diff checks passed.
  Playwright attempted: 0 passed, 1 failed at browser launch, 1 interrupted, 15 not run; missing
  browser binary. Ruff unavailable in workspace. No real Windows/MySQL or live vendor E2E run.
- Part B remains partial; see DOC-B-01 through DOC-B-05. Part C/D not started. No deployment.

## Document workflow — Part C (Post-Ops)

- Approved independent policy consumed at generation/readiness, including legacy Sanction
  cases once approved mapping exists. Separate original PDF/hash for consolidated agreement and
  applicable deed; parties, schedule, fees and required signers checked. Existing legacy
  issued agreements remain intact. Signed evidence per document, no duplicate original upload,
  manual physical stamp/signature attestations, and ordered test stamp then test signing.
- Explicit non-production EASEBUZZ_MODE=MOCK only: EMI from approved agreement schedule,
  recorded attempts, failed retry with unique reference and separate failed-mandate fallback
  approval with actor and evidence. Clearance validates current evidence and moves to QC.
- Final full run: 406 backend tests passed, 8 subtests passed, 9 warnings; 179 frontend tests
  passed in 38 files; Vite production build passed (chunk-size warning). Ruff F821/F401 and
  compileall passed. Database-backed readiness and actual English PDF render passed. Route
  tests use isolated SQLite and synthetic PDFs, not legal documents or production provider.
- Playwright attempt: 0 passed, 1 failed at launch, 1 interrupted, 15 not run (Chromium absent).
  Live MySQL, provider and viewport tests unverified. Part C partial; see DOC-C-01 to DOC-C-06.
  Part D not started. No UAT or production deployment.

## Document workflow — Part D (QC and Disbursal)

- Pinned the Sanction/Post-Ops owner across stage entries with branch/team eligibility,
  independent QC assignment and same-owner return when eligible. No silent substitute.
- QC combines configured checks with party requirements; rework archives evidence,
  invalidates downstream progress and requires fresh independent approval.
- Explicit non-production MOCK bank verification and payout; enforce locked net amount,
  beneficiary and independently approved proposal. Known failure requires fresh approval;
  success/uncertain replay does not call the adapter again. Persist unsigned approved
  outputs and event publication intent separately; retry outputs without another payout.
  All mock output pages are visibly marked. No fabricated UMRN or production transport.
- Verification: final backend 409 passed, 8 subtests passed, 9 warnings; frontend 180
  passed in 38 files; production build passed with existing chunk-size warning.
  Ruff F821/F401, compileall and staged source checks passed. Playwright attempted:
  0 passed, 1 failed at browser launch, 1 interrupted, 15 not run (Chromium absent).
  The API scenario uses isolated SQLite, synthetic PDFs, simulated owner allocation and
  mock adapters; actual Credit-to-payout on MySQL, provider, viewport and live boarding
  remain unverified. Part D remains partial; see DOC-D-01 through DOC-D-05.
  No UAT or production deployment.

## A–D audit and corrective regression

- Canonical repository `Dharani0984/AyodhyaFinance`, development parent `4e9376f`; all
  four preceding A–D commit SHAs and per-requirement findings are recorded in
  [LOS_DOCUMENT_WORKFLOW_AUDIT.md](LOS_DOCUMENT_WORKFLOW_AUDIT.md).
- Agreement readiness now reports missing schema/connection or ineffective product configuration
  without exposing SQL or secrets; server-side guard still blocks generation. The exact error
  reference from the existing Windows case has not been reproduced.
- Agreement verification confirms recorded Sanction acceptance rather than checking a future
  signature, and current navigation highlights one step. Old signed PDFs and audit evidence
  are not rewritten. Read-only document context does not persist schedule decisions.
- Actual backend: 411 passed, 8 subtests passed, 9 warnings. Actual frontend: 182 passed across
  38 files. Vite production build passed (existing large-chunk warning).
- Playwright Chromium: 15 passed, 3 skipped with fixture routes; with isolated MySQL enabled,
  36 passed, zero failed/skipped (includes fixture-routed tests and live login, access, master
  and session tests). All service migrations and two seed runs completed in isolated schemas.
  The new Post-Ops readiness/verification test uses mocked API responses and checks viewport
  overflow/one active step at 1366, 1536 and 1920 px; it is not a real payout E2E.
- Direct isolated MySQL document-context probe: six seeded Personal/Employee cases loaded;
  five legacy LAP cases correctly had no effective approved product policy. None had a
  complete signed Sanction or schedule. The probe did not exercise live agreement generation.
- All A–D functional gaps are listed in the audit; not a production-ready sign-off.
  No UAT/production deploy, no user database access or destructive migration.

## Single product document configuration

- Canonical source for Personal/Employee new generated documents: approved workflow configuration.
  One all-stage screen per product/sub-product/language; template master separated from
  execution. Customer upload checklist remains a distinct evidence configuration. Legacy
  mapping IDs and revisions are viewable, not automatically copied or approved. Existing
  database rows and signed PDFs untouched. No schema migration required.
- Approval checks all configured Personal/Employee execution stages with applicable
  insurance, co-applicant and guarantor shape. Other unsupported generation stages
  cannot be approved; the UI explains which stages reuse existing documents.
- Legacy Personal/Employee case may proceed with an approved new configuration without
  regenerating accepted Sanction documents; generic legacy pack mutation cannot bypass.
  Existing agreement cannot be silently replaced.
- Manual acceptance: log in as an authorized master maker, open Products > PDF document
  configuration, select correct product/sub-product and accepted language, inspect all
  stages and link exact approved legal template versions (do not upload duplicates or pick
  unrelated wording). Review missing template list, save a draft and have a different
  authorized Admin approve. Reopen the existing Post-Ops case as assigned owner, Refresh
  readiness, generate once and review the consolidated PDF. Keep Sanction signed evidence
  and older versions intact. No live vendor traffic or UAT/production deployment.
- Final verified tests: backend 413 passed, 8 subtests passed, 9 warnings; frontend 184 passed
  across 38 files; Vite production build passed (existing chunk-size warning). Playwright
  Chromium with isolated MySQL: 38 passed, no failures/skips on final full run; targeted
  run 11 passed. Earlier full run 36 passed and one seed-login test failed; final rerun
  passed that test. Browser suite includes fixture-routed readiness/verification and
  real configuration API/login, not a complete credit-to-payout case. Local customer
  database, legal PDF content, live vendors and full A–D business execution remain
  unverified. No deployment.

## A–D follow-up: workflow query gate and Windows migration compatibility

- Added a transactional case query gate to Sanction through Disbursal advancement.
  The Post-Ops workspace points the user to Query. Agreement generation, test mandate
  initiation and test payout are blocked before writing an agreement or calling their
  adapter when a query is outstanding. The payout replay and maker-checker paths
  remain intact.
- LOS migration 0042 uses Alembic's batch operation on SQLite. The MySQL alter
  remains unchanged. Rows, index and foreign key were verified, and the downgrade
  refuses to rewrite an automated allocation as a human assignment. No new revision
  is required for an already upgraded installation.
- Linux backend/API: 413 tests passed, plus 8 subtests. Migration regressions: 14
  passed on SQLite 3.46.1, including 0047 → 0048. Frontend: 184 tests passed across
  38 files; Vite built with the existing large-chunk warning. Playwright: 16 passed,
  4 MySQL-only scenarios skipped in fixture mode; focused Post-Ops/Sanction: 2
  passed, including the query link and 1366/1536/1920 layout checks.
- Isolated MySQL 8.4.13 initialized, but its UNIX socket could not bind on this
  runner. No successful live MySQL or full Credit-to-payout browser run is claimed.
  No user database, signed PDFs, payment providers, UAT or production were touched.
- Remaining A–D acceptance includes per-party Documents/Query and downstream TAT,
  approved legal templates and joint-life/multiple-guarantor evidence, live signing
  and mandate status, and an actual Credit-to-payout run with independent roles.
  On Windows PowerShell 5.1, run `git pull --ff-only origin development`, then
  `.\scripts\test.ps1`. With local MySQL and Chromium installed, run
  `.\scripts\e2e.ps1` using the dedicated local database setup; the current
  browser suite is not by itself a complete A–D acceptance test.

## A–D follow-up: same-owner allocation and payout checker

- Allocation now hides substitute candidates for pinned cases and rechecks the
  recorded owner under the manual assignment transaction. The queue explains
  how to recover a case whose original owner lost effective access.
- Disbursal checker review requires the case's assignment to the currently
  approved Disbursal team and the separate checker's active team membership,
  in addition to the existing branch, amount and maker-checker checks.
- Fresh development/test Branch 1 seed data has a single execution role path
  via DEMO_WORKFLOW001. Legacy approved maps are unchanged by reseeding and
  may require authorized stage-map correction. No schema migration is required.
- Isolated regressions cover actual Identity selection and LOS allocation on
  separate SQLite databases, Post-Ops/QC/rework/Disbursal return, denial of a
  substitute when the owner loses access, and a checker with the role but not
  the team. The application API regression uses synthetic PDFs and mock payout.
- A full live browser run was not verified: local MySQL requires a socket
  unavailable in this runner; the alternative fresh SQLite bootstrap hit the
  existing customer 0003 migration's unsupported constraint alteration. This
  does not alter or reset any existing user database.

## A–D follow-up: party evidence, query permissions, and TAT

- Added optional saved-party tags to Application and later-stage evidence, per-party
  filtering, and a document query linked to a particular saved party. Existing
  files and signatures are not copied, altered, or assigned to guessed parties.
  Related-party uploads do not satisfy the main applicant/case checklist.
- Added an operational Application Query tab. Downstream responders use the actual
  assigned branch role, and the raiser or authorized reviewer clears/reopens.
  Permissions returned by the API drive the available actions on the case screens.
- Added durable query pause windows and working-time TAT projection for the
  Sanction/Post-Ops/QC/Disbursal workspace and task list. Overlapping intervals are
  counted once; a query raised after a breach does not reset it.
- Apply additive LOS migrations 0049 and 0050 using the normal development
  migration process before testing. No historic query timing or document ownership
  is fabricated. Existing dates and untouched signed artifacts remain intact.
- Still open: complete cross-case query inbox and configured per-party signing
  and QC for multiple guarantors; approved Kotak form and mapping; live SignDesk/
  Easebuzz; and live MySQL Credit-to-payout acceptance. No UAT/production deployment.

## Confirmed ten-step workflow — Step 1 Alerts

Audited directly against Dharani0984/AyodhyaFinance development f6b482a (three
commits beyond 827a875). Audit:
| Area | Existing | Step 1 change |
|---|---|---|
| API | Shared main.jsx request, direct fetches in bulk masters, screening and application/PSR upload helper | Central apiClient, JSON, multipart and binary operations; static contract guards direct fetch calls |
| Feedback | Existing bottom-right provider, multiple local admin toasts, auto-expiring errors | One provider, top-right stack, persistent errors, four types, read aggregation, modal and reference |
| Validation | Application mapping and per-screen messages | Reused mapping, named-form fallback, native invalid warning |
| Diagnostics | Development traceback and raw path | Safe reference and exception type only; production detail UI hidden |
| Data | Existing workflow/approvals | No data migration, no permission or maker-checker change |

Actual backend test run: 421 passed, 8 subtests passed, 13 warnings (isolated middleware
HTTP reference/error test included). Frontend: 201 passed across 42 files; production build
passed (existing dependency/bundle warnings). Ruff F821/F401 and compileall passed.
Playwright attempted: 21 failed to start Chromium (launcher exists but binary is absent);
0 browser cases executed. Browser installation failed with ECONNRESET. Isolated MySQL
initialization succeeded, but server startup failed because the environment disallows
Unix socket creation; live browser tests and all three viewport widths are unverified.
Added browser regression for persistent error, modal reference, dev detail and inline
field error including 1366, 1536 and 1920 widths. Earlier unit runs caught assignment label
classification and test fixture import issues; corrected, full suites rerun. No customer
database or live vendor tests; native file links/iframe previews, individual screen-action
coverage, unnamed field hints and exhaustive disabled-control explanations remain open.
No deployment. Stop here until the user confirms next.

## 22 Dec 2026 — latest specification, Step 2 (partial)

Baseline: remote development abce974e76730abd058e88470f0f2f260bc14bf4; verified local tree a35d5c73b4ec94b9427049c8b3782433d51b3d3b. Existing reference master CRUD retained; added record history snapshots and filtered pagination, simple reference forms/list filters, searchable product-name landing list. No data migration or destructive operations. Other versioned masters remain unchanged.

Verification in Linux: pytest 422 passed, 8 subtests passed, 13 warnings. Vitest 204 passed / 43 files on the final frontend code; build passed with existing large-chunk / dependency warnings. Ruff F821/F401 and compileall passed; full Ruff failed: baseline 633 findings, changed tree 632. Initial Playwright launch failed (system Chromium missing); reused available Chromium 158 binary and reran all fixture specs: 18 passed, 4 live MySQL tests skipped, 0 failed. New reference master history/product list bounds passed at 1366/1536/1920; fixed a discovered header/drawer button overlap. Real MySQL, Windows and exhaustive visual checks of all screens remain unverified. Do not claim full Step 2 completion.

### 22 Dec 2026 — Step 2 continuation (partial)

Audit: products already have immutable versions and mappings; charges and checklist items already have revision history; policy master and runtime resolution already have effective records; administrator role is available through the session. Reused those endpoints and tables, adding admin-only direct-save mode with stale-write checks and shared product readiness validation. Prior mappings and existing approved records are preserved. The product name opens Terms, Charges, Documents and History tabs. Supported policy editor saves current values directly. No seed or database schema deletion; no UAT/production deployment.

Verification: pytest 424 passed, 8 subtests passed, 13 warnings; Vitest 206 passed across 43 files; production frontend build passed (existing chunk-size warning); Ruff F821/F401 passed, full Ruff 632 findings (same as previous increment); Playwright 19 passed, 4 live MySQL tests skipped, including product editor bounds at 1366/1536/1920. The tests exercise local SQLite/API and fixture-driven browser paths, not actual MySQL or UAT. Windows, full-case immutable financial/document snapshot scenarios, every master screen and full Step 2 migration remain unverified. Direct edits of independent document mappings, templates, teams, deviations, company/stamping rules and related migrations are outstanding.

### 22 Dec 2026 — Step 2 template continuation (partial)

Audit: notification template tables already hold immutable versions, audit records and rendered deliveries; existing resolver used approved effective versions. PDF templates already retain immutable issued template IDs and content fingerprints, and explicit product mappings pin IDs. Reused their APIs and tables; admin-only direct-save mode with stale-edit checks, content validation and historical records, current record screens and history. Notification status is handled without reactivating older content; legal PDF template editing saves a separate record and does not silently rewrite mappings. No migration or external vendor changes.

Actual verification: backend pytest 426 passed, 8 subtests passed, 13 warnings; frontend Vitest 208 passed / 43 files; build passed with existing chunk-size warning; compileall and Ruff F821/F401 passed; full Ruff reports 632 findings (same baseline as previous increment). Initial Playwright run could not launch system Chromium (binary missing); recovered packaged Chromium, final suite 20 passed and 4 live MySQL tests skipped. New notification and PDF template editor browser bounds passed at 1366, 1536 and 1920. Tests use SQLite and mocked browser APIs, not a live customer case. Windows, actual MySQL, all master families and end-to-end frozen case snapshots remain unverified. Step 2 remains partial; Step 3 not started.

### 22 Dec 2026 — Step 2 policy and stamp continuation (partial)

Audit: deviation types already resolve from the Credit deviation matrix; company legal identity has no separate current master; stamp rules already have a documents table, API and runtime calculation, but no editor. Reused the policy and document APIs and immutable history. Admin current saves validate the authority/limits and non-secret company fields; stamp editor supports filters, CSV, current saves and History. Existing stamp certificates and case decision maker-checker are preserved. No vendor integration or schema change. Team metadata and independent mapping work remains outstanding; access grants and allocation routing remain protected. Step 3 has not started.

Verification: full backend pytest 429 passed, 8 subtests passed, 13 warnings; after a final defensive stamp calculation type check, the focused documents API suite passed 13 tests. Frontend Vitest 210 passed across 43 files; production build and compileall passed (existing bundle-size warning); focused Ruff F821/F401 passed, full Ruff still 632 baseline findings. Playwright fixture suite 21 passed, 4 live MySQL tests skipped, including the new stamping editor viewport bounds at 1366/1536/1920. Text source scan passed on 537 tracked text files in worktree, index and HEAD. Real MySQL concurrency, credentials/vendor execution, Windows and comprehensive live case flow remain unverified.

### 22 Dec 2026 — Step 2 team and customer mapping continuation

Audit: allocation team display name was bundled with access-change approval; independent customer mappings already had variant locking, mandatory/approved catalogue validation and immutable revision history. Added name-only administrator save with old/new audit, scoped History and stale-edit guard, preserving access/routing approval and preventing a queued routing-only change from reverting a rename. Reused the independent mapping endpoint for admin-only current publication, explicitly rejecting pending legacy revisions and invalid catalogue items. Retained legacy review paths, historic mappings and signed files. No schema changes or vendor activity; Step 3 not started.

Verification: focused pytest 11 passed; full pytest 431 passed, 8 subtests passed, 13 warnings; frontend Vitest 212 passed / 43 files; build, compileall and focused Ruff F821/F401 passed; full Ruff still 632 findings (unchanged baseline). Playwright 22 passed, 4 live MySQL tests skipped; new team editor and customer mapping width checks passed at 1366, 1536 and 1920. These are SQLite and fixture-driven browser tests, not a live MySQL LOS case. NUL/BOM source scan is run before and after commit. Real MySQL concurrency, complete frozen-case and all-screen checks, structured policy editor and Windows execution remain unverified/outstanding; document master consolidation is Step 3.

### 22 Dec 2026 — Step 3 Documents master

Audit: existing checklist version table and independent product mappings already provide
history and upload requirements; separate product checklist, PDF configuration and PDF
template screens duplicate administration. Reused checklist storage, master authorization,
API client and runtime resolver. Added additive migration 0051, current saves and master scope
resolution, party-aware upload and Sales/Pre-Ops readiness, and later-stage document catalogue
display. Removed legacy editor navigation, retained historic files and records. The category
choices include both pre- and post-sanction types; no mandatory post-sanction legal content
was invented. Existing global stamping master and signing execution remain until Step 6.
Verified on SQLite and mocked browser APIs: 435 pytest passed plus 8 subtests (13 warnings),
213 frontend tests passed in 43 files, build passed (chunk-size warning), compileall and
Ruff F821/F401 passed. Full Ruff remains non-green (630 existing findings, down from 632).
Playwright: 22 passed, 4 skipped requiring real MySQL; Documents master editor bounds and
no document-root overflow at 1366, 1536, 1920 px passed. Initial migration head assertion,
browser selector and transient Application E2E failure passed on rerun. Live MySQL, actual
Windows cases, vendor signing, all-stage end-to-end and legacy API removal remain unverified.
No UAT/production deployment.

### 22 Dec 2026 — Step 4 Numbers

Audit: lead conversion and legacy case creation used separate customer lookup rules; final Credit
approval committed before the LAN consumer; the LAN already had unique constraints and immutable
identity triggers, but no frozen customer ID. Reused the allocator and maker-checker chain, added
a customer guard, additive migrations and transactional final-approval issuance, customer/party
reuse, lapse protection, header/search identifiers and document/boarding context. No changes to
existing issued document files or configured approval roles.

Verification: full pytest 440 passed, 8 subtests passed, 13 warnings; frontend Vitest 214 passed
(43 files); build passed (large bundle warning); Playwright full fixture suite 22 passed, 4 live
MySQL tests skipped. Additional Credit browser check passed at 1366, 1536, 1920 with customer
number and unassigned LAN visible. The earlier backend fixture failure (boarding tried to access
a customer table unavailable in the mocked context) was corrected by reusing the document context.
Compileall and configured Ruff F821/F401 passed; full Ruff reported 632 findings, not green.
Actual MySQL migrations/locks, live final approval endpoint through the whole approval hierarchy,
Windows execution, vendor documents/insurance and LMS consumer remain unverified. No deployment.

### 23 Dec 2026 — Step 5 Edit rules and dependencies

| Existing | Change |
| --- | --- |
| Intake tabs / canonical sections | Shared case data navigation, permissions and reason for correction |
| Generic return and audit | Correction ledger, controlled routing and dependency invalidation |
| Credit approval evidence, generated and signed documents | Archive/supersede evidence, preserve files and historical LAN |
| Signing and insurance execution | Reject stale execution evidence after correction |

Additive LOS migration 0053; no historical record/file deletion. Regression suite includes
14 correction tests (including two HTTP route tests); full backend run: 454 passed,
8 subtests passed, 21 warnings. Playwright fixture suite: 22 passed, 4 live-MySQL tests skipped;
case shell including shared data navigation checked at 1366/1536/1920 px. Compileall and
configured Ruff F821/F401 passed; full Ruff 599 findings, not green. Frontend Vitest 215 passed
in 43 files and build passed (chunk-size warning), including final rerun.
No deployment. See DEFECTS for remaining gaps. Do not start Step 6 without confirmation.

### 23 Dec 2026 — Step 6 Agreement and Insurance (verified increment)

Audit: existing renderer and PDF form support, template approvals, Sanction document
manifest and manual acceptance, SignDesk adapter and owner allocation reused. Existing
Sanction and Post-Ops still execute legacy approved sets. The business supplied two
filled samples: agreement (72 pages, 3 populated signature fields) and insurance (4
pages, no AcroForm fields). No source file or customer information added to Git.

Implemented fixed section composition and readiness, conditional insurance, split KFS
option for readiness, per-guarantor rendering, page count validation, and hash-bound
uploader attestation which invokes the existing Sanction acceptance gate once all
required attested copies are saved. No destructive migration. Explicit verification
is retained as a fallback. Tests use synthetic data. Consolidated execution remains
disabled until approved reusable legal content and the downstream workflow are ready.
See DEFECTS. No deployment; do not start Step 7 without user confirmation.

Final verification: full pytest 468 passed, 8 subtests passed, 21 warnings; final
consolidated renderer tests reran after import/style cleanup (7 passed). Frontend
216 passed (43 files), production build passed (bundle-size warning). Playwright
fixture suite 23 passed, 4 live-MySQL cases skipped; new Sanction readiness and upload
attestation screen passed at 1366/1536/1920 px. Initial two-worker browser run had
one existing menu-navigation timeout; single-worker full rerun passed. Initial
architecture export failure fixed by declaring the public readiness interface.
Compileall and configured Ruff F821/F401 pass; full Ruff has 603 findings (not green).
NUL/BOM source scan before and after commit is required.

#### Step 6 increment: original Kotak insurance form (2026-12-23)
Inspected provided blank PDF (4 pages, 79 fields, 116 widgets). Reused existing
PDF renderer, added checked export-state support, blank signature constraints,
unique widget appearances and standalone preservation. Tested actual source using
artificial values only: 4 output pages, zero interactive fields, original layers
retained, no footer. Visually inspected all 4 pages; sample plan check appears
correctly; original gender widgets are misaligned, so automated gender and
consent/declaration mappings for this edition are blocked. Added non-secret
review-only mapping and local preview command; no insurer document bytes stored
in Git; no activation, database migration, stage change or vendor call.

Verification: full pytest 472 passed, 8 subtests passed, 20 warnings (after final
import/lint cleanup the focused 8 PDF/config tests and actual source preview passed).
Vitest 216 passed in 43 files, Vite build passed with chunk-size warning, final
Playwright 23 passed and 4 real-MySQL cases skipped; fixture viewport tests
passed at 1366, 1536 and 1920. An initial browser run failed because the Chromium
binary was absent; recovered packaged Chromium and reran separately. Focused Ruff
on the new renderer, tests and preview script passed; full backend Ruff still
reports 600 existing findings. Compileall passed. Windows, actual MySQL,
actual customer cases, final insurer approval, complete signed consolidated
Agreement handoff and SignDesk live status remain unverified. Step 6 is partial;
Step 7 not started.

#### Step 6 increment — consolidated review copies
Audit: existing fixed pack composition and readiness service were present;
rendering was only a service-level function, with no case review action.
Reused the same approved template/value loader for readiness and case-scoped
preview. Added read-only Agreement/Insurance/KFS view/download, hash and page
count; disabled latest templates and structurally invalid PDF forms block.
Preview does not write application documents, change sanction state or start
a vendor request. Existing manual/legacy stage transitions are unchanged.

Verification: full pytest 473 passed, 8 subtests passed, 20 warnings; final
focused API/service tests 18 passed after final guard change. Vitest 217 passed
in 43 files; final workspace tests 33 passed after preview lifecycle cleanup.
Vite build passed (existing bundle warning). Playwright 23 passed, 4 real-MySQL
tests skipped. New preview bounds passed at 1366/1536/1920 using fixture API.
Actual WeasyPrint render with synthetic approved sections produced 6-page
agreement and 1-page separate KFS, with guarantor text and hashes. Ruff
F401/F821 and compileall passed; full backend Ruff remains 600 findings.
No live customer PDF, provider calls, actual MySQL end-to-end, Windows runtime,
or fixed issuance/acceptance handoff verified. Step 6 remains partial; Step 7
not started. No deployment.

#### Step 6 increment — supplied editable PL sources

Verified development parent ad579b0a5b8b52f0657390db248b3f71cc1104f3.
Archive inspection: 13 numbered Word sources plus an unclassified second
declarations file. Main LD-14 absent. Reference PDF is 72 A4 pages with an AcroForm;
it is not used as a source of real customer values/signatures. No raw document
bytes, legal source text or customer data checked into this repository.

Added local source review HTML/JSON preparation, distinct reference/source digest
per occurrence, merged table handling and explicit source-bound binding files.
The actual source review found 762 markers/choices/blank lines across 45 tables;
41 candidate occurrences were tested with explicit sample binding files. Local
render of 13 review HTML files yielded 36 pages, with first pages visually
inspected; this is not an exact final layout. Approval/direct-save and PDF
readiness/render rejection regression ensures source drafts cannot be issued.

Windows PowerShell 5.1 (from repository root, extracted archive at the path shown;
choose a new output directory):
```powershell
python .\scripts\review_pl_word_sources.py "D:\Ayodhya\PL Documents" "D:\Ayodhya\PL-Review-01"
Get-Content "D:\Ayodhya\PL-Review-01\review-summary.json"
```
Inspect each *.review.html and *.fields.json outside Git. To test explicitly
confirmed mappings, use a separate directory containing LD-01.bindings.json etc.,
each with doc_code, source_sha256 and bindings keyed by the exact field ref:
each binding contains source_text and data_key. The command accepts
`--mapping-directory` and a new output path, never an existing one. It remains
review-only, not a template approval tool. Existing live cases and signing
execution remain unchanged. Step 6 remains partial; Step 7 not started.

Verification: full pytest 477 passed, 8 subtests passed, 20 warnings (full
run started before the last two review-tool tests were added); final focused
review-tool suite 4 passed, and approval/consolidated/source focused suite
26 passed before the final explicit-binding test. Frontend Vitest 217 passed
across 43 files, Vite build passed (existing chunk-size warning). Playwright
23 passed, 4 live MySQL skipped; fixture viewport checks passed at 1366,
1536 and 1920. Final source render: 13 PDFs/36 pages, each page checked for
REVIEW ONLY text. New script/test Ruff passed, backend F821/F401 and compileall
passed, full backend Ruff 600 existing findings; text source scan before/after
commit. No actual MySQL/Windows, final legal approval, actual customer signing,
or provider calls verified.

### Step 6 continuation: signer and stamp validation

| Existing path audited | Increment |
| --- | --- |
| Fixed approved-section preview | Same selection; explicit signer roster and separate signing blockers |
| Legacy stamp rule master and KFS lookup | Shared active approved rule lookup; consolidated agreement reads its own state/type rule |
| Existing manual signed-copy acceptance | Reject explicit source-ID mismatch without losing legacy evidence |
| Review-only PDF rendering and UI | Distinct watermark/hash for agreement/KFS; preserve insurance; ignore stale readiness responses |

No migrations, seed changes, existing signed-document mutation or new execution
routes. No live transport or stamp purchase. Final legal agreement LD-14 blank
source, confirmed mappings and insured-party/approved stamp details remain
necessary for a complete operational Step 6.

Manual check: log in with an Admin account and review the existing Stamp Duty
Rules master for the actual approved execution state and internal AGREEMENT
document type (no fabricated amount). Log in as the authorized Sanction officer,
open a Credit-approved case with an issued sanction, go to Sanction Order + KFS,
select language and Check consolidated pack. If content is absent, readiness must
identify missing approved sections. With fully approved fixture content, expect
the Agreement signer list including each saved co-applicant/guarantor and
company, and a separate KFS list if selected. Missing stamp or insured-party
details must appear in Before signing. Render and download the Agreement review
copy; every page is marked REVIEW ONLY, and no issued records or stage changes
occur. Existing manual acceptance still requires the reviewed original and
correct signed copy for each document. Step 7 has not started.

Verification: full backend pytest 487 passed, 8 subtests passed, 20 warnings
(run started before the final two service tests and stamp-lookup refactor);
focused backend API/service 33 passed, followed by final focused unit suite
25 passed including the last two tests. Frontend initial run 216 passed and
one existing unrelated template-editor test timed out with concurrent suites;
full rerun with two workers and 15-second timeout: 217 passed (43 files).
Vite build passed (existing large-chunk warning). Chromium Playwright 23
passed, 4 skipped (real MySQL), with the changed Sanction view checked at
1366, 1536 and 1920 px. Ruff F821/F401 and compileall passed; full backend
Ruff remains at 600 baseline findings. NUL/BOM source checks before and after
commit. No live MySQL or Windows execution here. Demo logins: SUPER01 for
master inspection, authorized assigned DEMO_WORKFLOW001 or SANCTION001 for
readiness; use the existing local DEMO_EMPLOYEE_PASSWORD.

### Step 6 continuation: consolidated originals and manual handoff

| Existing path audited | Increment |
| --- | --- |
| Approved section preview and original form renderer | Reuse same readiness/rendering for immutable unmarked original issuance |
| Existing Sanction review, upload and acceptance | Bind fixed signer roster, current election and case revision; physical stamp reference and uploader attestation |
| Existing Post-Ops progression and clearance | Carry signed consolidated evidence to mandate; disallow duplicate agreement; validate all evidence again |
| QC checklist and maker-checker | Actual signer labels; fail closed for agreement rework until correction workflow; approvals unchanged |

No migration or seed changes; no old PDF deletion. No digital consolidated
transport, no stamp purchase, and no new mandate integration (Step 7 not
started). Manual test: SUPER01 inspects actual approved legal sections and
Stamp Duty Rules master, using no fabricated template or amount. Assigned
DEMO_WORKFLOW001 or SANCTION001 opens a Credit-approved Personal/Employee case
with issued terms and selects Sanction Order + KFS, language, and Check
consolidated pack. Missing legal sections, values or stamp/signers must block
issue. With fully approved material in local development, issue originals,
review and download each one; physically sign all required parties and upload
PDFs with attestation and physical stamp reference if required. Last required
upload should show Post-Ops eNACH Mandate and previous signed documents; do not
regenerate an agreement. With explicit local MOCK mandate, clearance should
require all accepted signed evidence before QC. Existing authorized owner and
separate disbursement approver rules remain. Actual legal render, live signing,
real MySQL/Windows and consolidated QC document rework remain unverified.

Actual results: full backend 493 passed, 8 subtests passed, 20 warnings
(run started before final election-ID binding); targeted final architecture,
consolidated service and API selection 25 passed, 10 deselected, 1 warning;
frontend 218 passed in 43 files; Vite build passed (large-chunk warning);
Chromium Playwright 23 passed, 4 real-MySQL tests skipped, including Sanction
and Post-Ops fixture views at 1366/1536/1920 px. Full Ruff still has 600
baseline findings; targeted F821/F401 and compileall passed. This does not
establish live vendor signing, actual customer PDF approval, or complete QC
rework. Source and committed blob NUL/BOM scans required before publication.

### Step 7: eNACH MOCK status lifecycle

| Existing code audited | Increment |
| --- | --- |
| Post-Ops already has mandate step and MOCK adapter | Reuse registration; persist PENDING and reconcile same attempt |
| KYC saves verified bank and last four | Display/prefill masked digits, block mismatch; never send actual full account to adapter |
| Existing signed agreement, clearance, owner and fallback guards | Bind schedule and EMI; retain independent fallback checker and query gates |
| Existing frontend action alerts | Status-specific feedback, attempt timeline, refresh/retry controls |
| User's Autocollect collection and Enach - New command | Sanitized request-shaped fixture only; no captured provider response or current seamless-link hash contract |

Verified remote parent 64f3631279b79113318263f9d300ba5171e80cfd on development.
No migration or seed change, no real vendor transport. Local manual script:
set ENVIRONMENT=development and EASEBUZZ_MODE=MOCK before starting backend;
log in as the case's assigned DEMO_WORKFLOW001 or Post-Ops officer. Open a case
with signed agreement at eNACH Mandate. Check approved EMI and masked bank,
register the test mandate; expect PENDING and no retry button. Check test
status; with the existing default success mock outcome, expect clearance. In an
isolated test product configured with integration_mock.enach=failed, expect
FAILED, retry gets a new pending reference, and prior attempt remains. Request
PDC/SI with evidence only after a failure; maker cannot decide. Independent
branch-authorized Post-Ops officer can decide; no super-admin approval.
No real test link or UMRN is generated. Actual provider docs and live status
retrieval remain blocked. Step 8 has not started.

Actual verification (implementation run, 28 Dec 2026):
full backend pytest 493 passed, 8 subtests, 20 warnings (started before final
fixture test and account masking adjustment). Focused API/adapter 18 passed;
final focused retry/fallback 2 passed (11 deselected). Frontend 220 passed in
43 files (before final status notice), final component 36 passed; build passed.
Initial Playwright run had 28 browser launch failures (missing system Chromium);
standalone Chromium rerun 24 passed, 4 skipped requiring real MySQL, including
the mandate screen at 1366/1536/1920 px. Full Ruff 600 existing findings;
F821/F401 and compileall passed.

Publication verification (29 Dec 2026): same staged code, remote parent unchanged.
Fresh isolated Python dependencies installed; focused API/adapter suite 18 passed
(1 warning, 58.69s). Full frontend 220 passed in 43 files (241.54s), targeted
PostSanctionWorkspace 36 passed (16.09s), Vite build passed (existing lucide
and large-chunk warnings), compileall and F821/F401 passed; full Ruff remains
600 findings. Full backend and Playwright not rerun on publication day; earlier
implementation results above apply, not a fresh full-suite result. Windows,
existing MySQL and actual vendor/customer links remain unverified. No rollout
to UAT or production. Step 7 mock increment only; live provider contract still
pending. Text source check covers 553 tracked files in HEAD/index/worktree
before and after local commit, and publication requires matching Git tree.

## Step 8 — shared case screen design increment (29 Dec 2026)

Verified base: development `975345c3108c033d1134f107e90c09ddb1dc9d1c` (Step 7
MOCK delivery). The initial step is a shared presentation increment. Step 8
remains partial; Step 9 has not started.

| Existing path audited | Increment |
| --- | --- |
| Intake and canonical case shells, summary and section tabs | Added one reusable current workflow position indicator, with distinct inspected position; readable wrapping identifiers, amount and status; bounded tabs and focus styles. |
| Shared stage panels and verification checklist | Consistent card spacing and headings; responsive tables/fields; separated the checklist panel from legacy arrow styling after screenshot inspection. |
| Credit queue and Pre-Sanction Review | Explicit reasons for disabled assignment/reassignment and conditions review, using unchanged predicates. |
| CI binary download test | Assert Blob size, media type and contents instead of runtime-specific constructor identity. |
| Browser fixtures | Shared 1366×768, 1536×864 and 1920×1080 bounds checks on representative Application, Pre-Ops, Credit, Pre-Sanction, Sanction, Post-Ops, QC and Disbursal screens; added dedicated Pre-Sanction, QC, Disbursal cases. |

No changes to backend, database schemas, seeds, endpoints, ownership, financial
calculation or maker-checker. No provider calls. No UAT or production rollout.

Verification in isolated Linux workspace: Python 3.12, Node 24, SQLite-backed
pytest and fixture-driven Chromium. Full backend `PYTHONPATH=backend python -m
pytest -q`: 494 passed, 8 subtests, 20 warnings (80.49s; no backend changes
after this run). `npm test -- --maxWorkers=2 --testTimeout=15000`: 222 passed
in 43 files (48.06s, final run). `PLAYWRIGHT_CHROMIUM_PATH=/tmp/chromium npx
playwright test --workers=2`: 27 passed, 4 skipped requiring real MySQL (50.2s,
final run). Initially the system Chromium launcher lacked its binary (28 launch
failures); standalone Chromium recovered the baseline (24 passed, 4 skipped).
The final test set covers the new stage fixtures. Narrow desktop screenshots
were visually inspected; fixed the legacy checklist class collision and verified
the corrected bank verification screenshot and clip-path assertions.
F821/F401 and compileall passed. Full Ruff still has 600 baseline findings.
Production build passed (lucide module-directive and existing large-chunk warnings).
Tracked source NUL/BOM scans required before and after commit.

Manual Windows verification: from the existing development checkout, verify
`git status --short` is clean and `git remote -v` is the intended remote;
`git pull --ff-only origin development`, then `npm --prefix frontend ci`,
`scripts/test.ps1`. Start existing approved local DB/API and Vite with existing
credentials (no reset). At 1366×768, 1536×864 and 1920×1080, check:
- DEMO_BM_HYD / SM001: lead and Application, data tabs, save and disabled reasons.
- PREOPS001: document and KYC verification cards, result tabs and preview.
- CREDITANALYST001 / CREDITMGR001: allocation, CAM, historic inspection, and
  manual assignment reason; assigned PRESANCTION role checks conditions review.
- SANCTION001 and assigned POSTOPS001: existing manual document and MOCK mandate
  screens, current step display and approval restrictions.
- Assigned QC and Disbursal users: checklist and Bank Verification without
  clipped arrow styling; no real payout.
Use existing configured demo password and role/branch assignments. Remaining:
full dedicated screen/drawer design audit, exhaustive disabled-control and
accessibility checks, long real data/mobile layouts, actual Windows/MySQL and
provider flows, and final CI verification. Stop here; await next Step 8 increment
authorization. Do not treat any prior partial step as complete acceptance.

## Step 8 — action feedback and master drawer increment (29 Dec 2026)

Verified development base: `98dc85cab212c8a42583dcc7f78ff7f8229f773a`;
the preceding commit's Actions run 52461657211 completed successfully.
Continued Step 8 only; not Step 9.

- Added accessible inline reasons to 38 audited disabled action declarations
  across Application, Pre-Ops, CAM, Credit Approval, Sanction, Post-Ops, QC
  and Disbursal. The original disabled predicates, button types/submit
  behavior, existing role gates and API calls are unchanged.
- Shared master drawer and confirmation now provide initial focus, topmost
  modal keyboard containment, Escape and focus restoration; dirty generic
  master editor footer Close now uses the existing discard confirmation.
  Confirmation explains required remarks or an in-progress operation.
- Kept modal header/footer bounded and scrollable content readable.
  Added component tests and a browser test for the editable notification
  template drawer, including rejected Escape, accepted footer Close,
  restoring focus to its opener, and QC disabled accessible description.

Verification in isolated Linux workspace: full backend 494 passed, 8 subtests,
20 warnings (95.95s); full frontend 224 passed across 43 files (104.09s);
focused component tests 50 passed (19.85s). The initial frontend run
encountered an ambiguous text query due to the added explanation; the
updated assertion checks the button's accessible description and retained
fallback guidance. The initial Playwright run had 27 passed, 4 skipped and
one failure because the bank fixture offered no Add Bank button. Replaced
that test setup with an existing editable Notification Template fixture;
focused browser rerun passed. Final full Chromium fixture run: 28 passed,
4 skipped (requires isolated MySQL); representative desktop layout checks
at 1366×768, 1536×864 and 1920×1080. Build passed (existing lucide
module-directive and bundle-size warnings). F821/F401 passed for backend
and scripts/local_los.py; compileall passed; full backend Ruff still has
600 baseline findings. NUL/BOM check on all 555 tracked text files required
before and after commit. No backend, provider, database or deployment changes.

Windows manual checks: use an existing clean development checkout and
`git pull --ff-only origin development`, `npm --prefix frontend ci`,
`scripts/test.ps1`; use existing configured passwords and role assignments.
With DEMO_BM_HYD/SM001, PREOPS001, CREDITANALYST001/CREDITMGR001, SANCTION001,
assigned POSTOPS001, QC and Disbursal roles, visit existing matching cases
and check the reasons for missing inputs, denied ownership or incomplete
readiness; confirm a blocked action does not advance workflow. With an
authorized admin, edit a non-production notification template without saving,
test Shift+Tab/Tab, Escape (cancel discard), footer Close (confirm discard),
and focus restoration. At the three desktop sizes, confirm reasons wrap
and drawer controls remain reachable. Do not reset or mutate real records.

Remaining: audit other bespoke screens/dialogs and disabled controls,
mobile/long-data/accessibility verification, Windows/MySQL and actual
provider-contract checks. Step 8 remains partial, not complete acceptance.
No UAT or production deployment; stop and await next increment approval.

## Step 8 — bespoke master dialog increment (29 Dec 2026)

Verified development base `6e658cc6ccbeebceb426d4a7336265260ccf5d0c`.
Its GitHub Actions CI run 52514570586 completed successfully.
Continued the authorized Step 8 only.

- Reused the shared modal keyboard scope in Product and Charge details,
  Documents master, Policy details, Template editor/history and Branch
  lead-user preview. Close is the initial focus; Tab containment, Escape
  and focus restoration apply. Removed the separate Product window Escape
  listener. Native workflow alerts/confirmations retain priority over custom
  modal focus and Escape; native confirmation starts on Cancel.
- Added accessible disabled reasons to 30 audited master action button
  declarations, including document party, product mapping, policy reason,
  template maker/checker and import validation readiness. No changes to
  the existing predicates, approval gates, payloads or API routes.
- Bounded custom dialogs within padded desktop and mobile viewports;
  narrow header Close remains beside its wrapping title. Test verifies
  missing document party, keyboard containment, simulated failed save,
  Escape closes the native alert without closing the editor or losing
  entered document name, and opener restoration. The document editor
  screenshot was inspected at 390x844 after explicit toast dismissal.

Verification in isolated Linux: full backend (PYTHONPATH=backend python -m
pytest -q) 494 passed, 8 subtests, 20 warnings (100.14s); frontend
(npm test -- --maxWorkers=2 --testTimeout=15000) 226 passed in 43 files
(126.99s). Initial browser run 28 passed, 4 skipped, 1 failed because the
test POST matcher did not cover the direct=true query string. Corrected
fixture matcher, focused browser rerun passed (10.9s); following narrow
header CSS adjustment and explicit toast dismissal assertion, the final
full Chromium fixture run (PLAYWRIGHT_CHROMIUM_PATH=/tmp/chromium npx
playwright test --workers=2) passed 29, 4 skipped for real MySQL (1.9m).
Representative three-desktop checks and 390x844 document editor confirmed.
Final npm run build passed (14.80s), existing lucide/module and bundle
warnings. Ruff F821/F401 passed for backend and scripts/local_los.py;
compileall passed; full backend Ruff remains 600 baseline findings.
555 tracked text files require pre/post-commit NUL/BOM scans.

Windows manual checks: from existing clean development checkout,
`git pull --ff-only origin development`, `npm --prefix frontend ci`,
`scripts/test.ps1`. With SUPER01/authorized Admin on a disposable case
environment, inspect Product, Charge, Document, Policy, Template and Branch
Preview at 1366x768, 1536x864 and 1920x1080; test Close/Tab/Shift+Tab/Escape,
opener restoration, missing party/mapping/decision reason and long values.
Check read-only users do not gain edit/approval access. Simulated save
failure may be exercised using the fixture test; do not generate real
errors or mutate real legal or finance records. Assigned workflow users
repeat the prior increment's case-stage action checks. Use existing
configured demo credentials and correct local DB, without resetting it.

Remaining: bespoke editor dirty-discard warnings (existing Close behavior
preserved), remaining non-audited action/field controls, full mobile and
long-data screen review, live Windows/MySQL and actual provider contracts.
This is a verified Step 8 increment, not final business acceptance.
No backend, database, vendor transport, UAT or production changes. Stop;
await next authorization; Step 9 not started.

## Step 8 — master draft protection increment

Base: verified development commit 80aa46b015487acff89502a0d23d1134f107e90c09ddb1dc9d1c.
Previous GitHub CI run 52516455366 completed successfully.

- Audited Product and Charge settings, Documents, Policy, Document Template,
  Stamping rules, team-name and generic master record drawers. Reused the
  shared discard guard on supported close actions and retained focus scope.
  Compare loaded/current saved drafts (including change reasons) and product
  mapping selections; normalize numeric input representations and unordered
  document/mapping selections. Cancel retains the draft; confirmed discard
  does not save. An unchanged editor closes without confirmation.
- Disable audited close controls during pending actions; Escape and supported
  backdrop close also decline while busy. A browser beforeunload handler is
  scoped to open dirty/busy editors. Template asynchronous file imports use
  a generation guard to prevent late callbacks replacing a different draft.
- Preserve all existing save/approval predicates, payloads, permissions and
  API routes. This increment does not block every SPA navigation or change
  explicit approval actions. Other inline forms and screens remain open.
- Added tests for canceled/confirmed discard, numeric input reversion,
  product charge assignment preservation, busy close, beforeunload cleanup,
  template close and browser document editor error/discard behavior.

Verification: isolated Linux full backend (PYTHONPATH=backend python -m
pytest -q) 494 passed, 8 subtests, 20 warnings (93.54s). Initial frontend
test caught numeric reversion comparison issue; corrected normalization,
focused rerun 21 passed. Final full Vitest (npm test -- --maxWorkers=2
--testTimeout=15000) 230 passed in 43 files (89.13s). Final npm run build
passed (12.44s) with existing lucide directive and chunk size warnings.
Ruff F821/F401 passed for backend and scripts/local_los.py; compileall
passed. Full backend Ruff remains 600 existing findings.

Windows manual checks (existing clean development checkout): pull using
`git pull --ff-only origin development`, `npm --prefix frontend ci`,
then `scripts/test.ps1`. With SUPER01/authorized Admin on an isolated local
DB, open the audited master editors at 1366x768, 1536x864 and 1920x1080;
verify Cancel retains edits, confirmed discard writes nothing, clean/reverted
draft closes without a prompt, successful save retains history, and failed
save retains the form. Use disposable fixture records and existing demo
credentials, never real customer/legal records. Verify read-only roles do
not gain edit rights. Check the browser reload warning and repeat previous
workflow role checks. Real Windows/MySQL, full mobile and all non-audited
controls, actual Easebuzz contract/integration and other provider contracts
remain pending. No backend, database, UAT or production changes; no actual
provider calls. This is one Step 8 increment and not final acceptance;
stop before Step 9.

Browser verification: initial concurrent run had timing failures (blocking
alert, Products menu and case detail) and was stopped before completion.
Final isolated Chromium fixture run (PLAYWRIGHT_CHROMIUM_PATH=/tmp/chromium
npx playwright test --workers=2 --timeout=60000) 29 passed, 4 real-MySQL
skipped (1.8m). All initial failing scenarios passed in the final run.
Required desktop sizes exercised; inspected the narrow 390x844 document
editor screenshot and confirmed the failed-save name remained. The test
canceled then confirmed discard and restored focus. Text scan: 555 tracked
files including HEAD, index and worktree; repeat before/after commit.

## Step 8 — workspace navigation and inline master drafts

Base development commit da70a8ed4f62cf1220feadd3c838488deb1bc180;
local clean tree matched remote 45b29b3675d9ff30188703fdb18c0440a12028e4.
Previous GitHub CI 52518806487 completed successfully.

- Added workspace-local draft registration via a React provider. Existing
  guarded Product, Charge, Documents, Policy, Template, Stamp Rule, Team Name
  and generic master editors register when open. Shell navigation checks for
  pending actions first, then asks once about unsaved drafts. Cancel leaves
  the editor in place, including mobile navigation; confirm discards via
  existing close/reset handlers without submitting. Explicit sign-out,
  workspace search and branch selector use the same check.
- Loan Number Formats compares loaded product fields and change reason;
  product switch/refresh/review is guarded, switching resets reason and
  previous values, pending inputs/actions are disabled and failure retains the
  draft. Existing maker/checker payloads are unchanged.
- Workflow Master registers configuration changes and typed, unadded custom
  menu/submenu drafts. In-editor stage/product tabs keep the same draft;
  acknowledged save marks the submitted configuration clean. Pending
  save/review blocks editing and departure. Existing approval requests,
  role predicates, routes and business rules remain unchanged.
- No universal SPA/history guard, forced session expiry/authorization
  override or customer autosave changes. Other inline forms still require
  audit, including unmounted legacy routes. No backend, DB, UAT, production
  or vendor changes.

Verification: isolated Linux full backend (PYTHONPATH=backend python -m
pytest -q) 494 passed, 8 subtests, 20 warnings (97.70s).
Focused Vitest 20 passed in 4 files (8.66s); final full Vitest
(npm test -- --maxWorkers=2 --testTimeout=15000) 234 passed in 44 files
(80.29s). Focused Chromium navigation fixture passed (13.9s including startup).
Ruff F821/F401 passed for backend and scripts/local_los.py; compileall passed;
full backend Ruff remains 600 existing findings.

Windows manual: in an existing clean development checkout,
`git pull --ff-only origin development`, `npm --prefix frontend ci`,
then `scripts/test.ps1`. Use SUPER01/authorized Super Admin and an isolated
test DB, not actual customer records. Open Loan Number Formats and Workflow
Master at 1366x768, 1536x864, 1920x1080; verify edit → sidebar/Search/branch
switch/sign-out cancel retains the draft; accept discards without a request;
revert to loaded values then leave without a prompt. On Loan Number Formats
test product change and Refresh/Retry, failed save retention and pending
action blocking. On Workflow Master test product/stage tabs retain edits,
typed unadded custom menu, pending-action blocking and maker/checker gates.
Repeat existing master drawers and assigned workflow-user checks. Real
Windows/MySQL, full mobile, remaining unaudited inline controls and actual
Easebuzz/provider integration remain pending. Stop before Step 9.

Final npm run build passed (8.14s; existing lucide directive and bundle-size
warnings). Full isolated Chromium fixture suite
(PLAYWRIGHT_CHROMIUM_PATH=/tmp/chromium npx playwright test --workers=2
--timeout=60000) 30 passed, 4 real-MySQL skips (1.4m). Following this run,
expanded the navigation regression test only (no production source change)
to cover Workflow Master at 1366x768, 1536x864, 1920x1080, a fixture pending
write blocking shell departure and an acknowledged maker submission allowing
clean departure. Extended focused test passed (13.4s); inspected 1366x768
Workflow Master screenshot. Both inline masters checked at all three desktop
sizes. NUL/BOM scan: 557 tracked text files in HEAD/index/worktree; repeat
before/after commit.

## Step 8 — access and screening inline drafts

Base development commit 49dc2962fdd0bea7ab82c71e0fe2abdb2ce123f1;
local clean tree matched remote 0ee1b4a47233dce3c9755c344959b85cbb649c7a.
Previous GitHub CI 52520676102 completed successfully.

- Employee Access registers transfer destination/manager/reason and independent
  role grant selections with the shared navigation guard. Cancel/replace
  confirms only the transfer draft; Staff branch changes protect both forms.
  Acknowledged grant clears its selection; failed writes retain input.
  Busy grant/revoke/transfer prevents competing actions and changes; existing
  role restrictions, separate checker, route and payload are unchanged.
- Negative List registers authorized manual-entry match type/value/reason
  locally; confirmed discard clears it without mutation, failed add retains
  it, acknowledged add clears it. Independent CSV upload/remove retains a
  manual draft. Pending actions disable competing inputs and navigation.
  No persistent raw identifier storage or backend/vendor changes.
- Tests exercise cancellation/confirmation, independent form retention,
  failed submit, acknowledged save, unchanged request shape and pending
  workspace departure; synthetic fixture values only.

Verification (isolated Linux development environment):
- Full backend pytest: 494 passed, 20 warnings, 8 subtests, 118.95s.
  Ruff F821/F401 and compileall passed; full Ruff remains non-green with
  600 baseline findings. No backend source, migration or vendor change.
- Focused frontend: 6 passed (5.39s); full Vitest 240 passed in 46 files
  (97.09s).
- Focused Chromium regression: 1 passed (17.7s overall). Employee Access
  and Negative List at 1366x768, 1536x864 and 1920x1080; Negative List
  also checked at 390x844. Inspected two 1366x768 screenshots.
  Initial test locator for Employee was corrected to an accessible combobox.
  An earlier pointer activation of the low sidebar item did not navigate;
  keyboard Enter rerun passed. Pointer recheck remains UI8-22.
- No real identifiers, provider requests or actual MySQL used.

Windows acceptance (test database and existing authorized credentials only):
- From the existing repo root, on development, run:
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  `.\.venv\Scripts\Activate.ps1`, `.\scripts\test.ps1`.
  Pull only after this increment is published.
- SUPER01 or authorized Admin: Employee Access, choose a disposable staff
  branch and fixture employee; enter transfer destination/reason, select
  employee/role for grant, cancel navigation and branch/transfer changes.
  Verify input stays and accepted discard sends no write. Check grant
  acknowledgement, failure and busy protections in the isolated test setup.
  Existing separate checker must still approve any actual access change.
- SUPER01 or authorized Admin: Negative List, use only synthetic identifiers
  in isolated test data. Cancel shell departure, confirm discard, exercise
  fixture add failure/success and pending departure protection. Verify
  read-only roles cannot add/upload/remove; verify pointer and keyboard access
  to the sidebar item. Do not add real customer identifiers or use live data.
- Still pending: actual Windows/MySQL, full mobile, remaining unaudited
  controls, live Easebuzz contract, existing lint findings. No UAT/production.
- Final frontend build passed (10.06s); existing lucide module-directive
  and bundle-size warnings. Full isolated Chromium fixture run:
  31 passed, 4 real-MySQL skips (1.7m); new combined regression passed
  (10.2s). Fixture proxy logged refused requests to absent local API,
  but suite exited zero; no live API/provider verification inferred.
- Text integrity: 559 tracked source files, index and worktree checked.
  Remote publication paused by connector safety review of SPEC.md;
  explicit authorization requested for internal documentation publication.
  No development ref update, UAT or production deployment.

## Step 8 — shared accordion navigation

Previous increment explicitly authorized and published at
4019b33d82844729fc1168b862dab49dfaaa19d6; GitHub CI 52678355519 success.
Local starting tree c69d8d0d340821d38922daf27dbc06f85be9283e matched the
previous verified published tree. No new API, provider, permission or schema
changes; reuse the existing shared accordion.

- Previous Negative List pointer regression UI8-22: direct pointer click
  passed on the baseline rerun after standalone Chromium setup (the system
  Chromium wrapper could not launch because its executable was absent).
  Retain pointer coverage and add explicit scrolling at three screen sizes.
  Earlier intermittent failure root cause not established.
- Reproduced three failing keyboard/flyout unit tests against unchanged
  sidebar: disabled item traversal, collapsed child focus/escape and stale
  flyout reuse. All 10 sidebar tests passed after fixing shared focus
  behavior and clearing previous flyout on expanded mode.
- Full backend 494 passed, 20 warnings, 8 subtests (98.51s). Selected Ruff
  F821/F401 and compileall passed. Full backend Ruff 600 baseline findings;
  backend plus scripts/local_los.py 602 findings (two additional existing
  script findings). No backend source changed.
- Initial focused browser run: 2 passed (26.9s); screenshot audit revealed
  rail flyout extended below viewport and clipped focus outline (UI8-26).
  Bounded top/max-height with internal scroll and inset focus ring; final
  focused recheck 2 passed (26.7s), with pointer selection in expanded and
  collapsed Masters and keyboard Right/Down/Left/Escape at 1366x768,
  1536x864, 1920x1080. Inspected 1366 screenshot after fix. Earlier UI8-22
  intermittent pointer issue did not recur; Windows and real-browser
  acceptance remains open.
- Full frontend Vitest 243 passed in 46 files (64.31s; started before
  final viewport refinement); final focused sidebar unit rerun recorded
  separately. Build passed (9.57s) with existing lucide and chunk warnings.
- Windows manual: after publication, use existing repo root, clean
  development checkout, `git pull --ff-only origin development`,
  `npm --prefix frontend ci`, activate existing .venv, run
  `.\scripts\test.ps1`. SUPER01/authorized Admin: open Masters and
  scroll to Negative List at all three desktop sizes, collapse rail,
  use Right/Down/Left/Escape (focus should return), scroll flyout to
  Negative List and pointer-select. Verify no old flyout reappears after
  expand/re-collapse. Assigned workflow user: navigate enabled workflow
  steps and verify locked steps are not traversed or actionable.
  Use isolated test database and existing approved credentials; no
  real screening inputs or access changes needed.
- Final focused sidebar component rerun: 10 passed (3.33s).
- First full Chromium suite: 31 passed, 4 skips, 1 failed (1.3m):
  UI8-22 reproduced at expanded Negative List viewport assertion following
  scrollIntoViewIfNeeded. Removed grid-track transition (opacity only) so
  submenu height settles immediately. This is the working hypothesis for
  the intermittent scroll mismatch. Repeat targeted regression with two
  workers/repeat-each=3: 3 passed (39.5s). Final build 12.68s, existing
  warnings unchanged. Full Chromium rerun recorded below.
- Final full Playwright: 32 passed, 4 actual-MySQL skips, zero failures
  (1.5m). New long-menu test passed (12.5s). Fixture server logged refused
  requests to the absent local API; no actual DB/provider inference.
  Verified isolated desktop Chromium; Windows pointer verification, full
  mobile review, actual MySQL, Easebuzz contract and existing lint findings
  remain open. No UAT/production deployment or Step 9.
- Pre/post-commit text scan checks 559 tracked source files.

## Step 8 — modal mobile workspace navigation

Base development 21f0b0e573edf6a5693f497666a36e496db3ef64; previous CI
52685723541 success; local clean tree dd9d3516c1f0b4342df958619cf8f6739c9c6dd7.
Scope: shared global navigation only, not full mobile case-stage or login redesign.

- Baseline Chromium regression failed because closed mobile nav remained in
  accessibility tree. Mobile open uses existing modal focus with inert
  header/workspace, safe Escape/backdrop, and explicit focus return; existing
  selection discard guard remains authoritative. Remove duplicate sidebar
  Escape handler. Desktop rail preference independent from mobile state;
  desktop resize closes overlay and restores rail focus. Session loss resets
  mobile drawer state. No change to backend, route or auth privileges.
- First focused rerun reached pointer navigation but failed to scroll to
  lower Masters item. Measured 390x844: drawer 1046px tall with scroll
  region clientHeight=scrollHeight=1002px. Bounded fixed height to viewport
  minus ribbon, corrected mobile child width, retained independent scroll.
  Passive info/success notifications behind drawer (warnings/errors remain
  above it); no removal of notifications. First screenshot captured during
  transform; final test waits for drawer to settle before screenshot.
- Full backend 494 passed, 20 warnings, 8 subtests (88.98s), Ruff
  F821/F401 and compileall passed, full backend Ruff 600 existing findings.
  Full Vitest 243 passed in 46 files (75.58s; started before final CSS
  bounds refinement). Focused mobile test after height fix 1 passed (12.9s).
- Final repeated focused Chromium regression 2 passed (19.4s, two
  workers). Includes 390x844, 680x900, desktop 1366x768, 1536x864 and
  1920x1080, viewport-bound drawer, pointer navigation, modal Tab/Escape
  and backdrop, confirmed/cancelled draft departure and responsive rail
  preference. Reviewed settled 390px drawer screenshot. Final build
  passed (9.94s, existing lucide and large-chunk warnings).
- Windows manual once published: clean existing development checkout,
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  activate existing .venv and run `.\scripts\test.ps1`.
  SUPER01 / authorized Admin: collapse desktop sidebar, resize Chrome/Edge
  to 390x844 and 680x900; open drawer, navigate Masters > Negative List,
  type synthetic test reason, cancel navigation then close; verify draft
  retained, accepted discard sends no write. Test Tab/Shift+Tab/Escape,
  outside click and desktop resize, confirm desktop rail preference.
  Assigned workflow user: same drawer test at role-specific menu; do not
  alter genuine records or use production credentials.
- Final full Playwright 33 passed, 4 real-MySQL skips, zero failures
  (1.9m). Mobile regression passed (12.6s); prior long-menu regression
  also passed (10.4s). Isolated fixtures only, not actual devices/MySQL.
- Pre/post-commit integrity scan: 559 text sources. Remaining full mobile
  case-stage and ribbon control audit, actual Windows/MySQL, vendor/legal
  blockers and lint findings not closed. No Step 9 or UAT/production.

## Step 8 — mobile ribbon tools and scoped global search (increment)

- Audited the mobile ribbon and case route; the baseline Chromium regression
  failed because the Workspace tools button did not exist. Existing search
  left the case query parameter intact and prior register filters in place.
- Added labelled mobile search/branch modal, shared draft/pending guard,
  inert background, focus containment/restoration, responsive dismissal and
  accessible profile label. Accepted global search resets case/lead URL and
  register filters while preserving branch and existing role authorization.
  Branch selection uses existing session options only and is unavailable
  inside a case. No API, vendor, migration or permission changes.
- First focused mobile Chromium regression passed (1 test, 14.6s total);
  inspected the 390px screenshot with visible search and branch controls.
  Browser fixtures cover cancelled/confirmed draft navigation at 390x844
  and 680x900, then desktop widths. Final suite also checks keyboard
  containment, profile name, no write requests and case-to-register search.
- Full backend: 494 passed, 20 warnings, 8 subtests (123.43s).
  Ruff F821/F401 and compileall passed; full backend Ruff remains at 600
  existing findings. Frontend build passed (18.48s; existing lucide and
  large-chunk warnings).
- Full Vitest: 243 passed in 46 files (104.59s). Previous development
  commit 97af187d8106b36afbb59e1959549c029e47f83d CI completed successfully
  (run 52691507404).
- Windows follow-up after publication: clean development checkout,
  git pull --ff-only origin development, npm --prefix frontend ci,
  then .\scripts\test.ps1 with the existing virtual environment. On
  390x844 or 680x900 Chrome/Edge, confirm scoped search, authorized branch
  selection, keyboard focus, and cancellation using only synthetic drafts.
  Open a synthetic case, search for its exact application ID and confirm
  the register result and removal of the case query parameter. Actual
  mobile devices, Windows/MySQL, remaining mobile case layout, vendor
  integrations and UAT/production remain pending; no Step 9 started.
- Final full Playwright: 34 passed, 4 isolated real-MySQL skips, zero
  failures (2.3m). Final mobile tools regression passed (7.6s) and
  case-to-register result regression passed (15.4s), with no API mutation
  in the mobile tools test. All three required desktop widths checked.
- Pre/post-commit source integrity gate: 559 tracked text files in
  worktree, index and HEAD; publication requires identical remote tree.

## Step 8 — responsive case-stage navigation (increment)

- Previous development commit 1d4179f4646cfca7670358cf0d19bdb770761e88
  verified; CI run 52698132861 completed successfully.
- Baseline fixture at 390x844 reproduced an 8px usable tracker width and
  timed out activating a stage. Screenshot also showed hidden sourcing and
  product summary values. Corrected responsive CSS specificity: named stages
  now use a full-width grid, step lists are in flow and bounded, and the
  summary wraps without positional field removal.
- Narrow tracker exposes existing Application history, retains locked step
  explanations and restores focus on Escape/selection; viewport mode changes
  clear stale flyouts while retaining desktop panel preference. No backend,
  data, vendor, business rule or permission changes.
- Focused Playwright 2 passed (6.2s); checked 390x844, 680x900, 1024x768
  plus existing desktop 1366x768, 1536x864 and 1920x1080 coverage.
  Inspected the final 390px screenshot. Test uses synthetic case data.
- Full backend 494 passed, 20 warnings, 8 subtests (33.68s).
  Ruff F821/F401 and compileall passed; full backend Ruff 600 existing
  findings. Build passed (2.67s, existing large-chunk/lucide warnings).
- Final full Playwright 35 passed, 4 real-MySQL skips, zero failures (35.1s).
  Fixture run had a non-blocking proxy warning for a missing local API
  endpoint; it did not run the real backend or MySQL. Focused component
  regression 8 passed, including history, focus and resize.
- Remaining: individual mobile stage-form/document-preview audit,
  actual device/Windows/MySQL and vendor integration. No Step 9, UAT
  or production deployment.
- Final full Vitest 244 passed (46 files, 25.89s). Source integrity
  gate: 559 tracked text files before and after commit. Publication
  requires identical remote tree and a fast-forward development update.

## Step 8 — responsive evidence review and stage-form audit (increment)

- Previous development commit 11d861f64dc54d651194168f174d816ca3f6eb3d
  verified; CI run 52702548101 completed successfully.
- 390px baseline case Documents workspace measured 348px total, 180px
  checklist and 160px preview. Case preview regression failed on the
  side-by-side layout. After stacking, a 1920px resize reproduced the
  collapsed outer rail overlap and image clipping, including a pointer-test
  timeout. Fixed the rail width and preview track containment.
- Pre-Ops baseline using a long synthetic filename reproduced 430px
  document scroll width at a 390px viewport; filename/rejection/remarks
  exceeded the case content. Fixed wrapping and min-width behavior.
- Phone document checklist now has bounded scrolling, full-width preview,
  wrapping names, larger review actions and selected-button pressed state;
  fixed responsive split at 681–1024px (inapplicable splitter hidden),
  existing saved desktop splitter above 1024px. Image, PDF iframe and
  unsupported-file fallback use synthetic fixtures. Pre-Ops zoom/rotate and
  existing acceptance/query workflow exercised; no new API, migration,
  permission, business-rule or provider changes.
- Shared fixture layout checks now cover representative Application,
  Pre-Ops, Credit Allocation, Pre-Sanction Conditions, Sanction Decision/
  Customer Acceptance, Post-Ops Agreement Generation/eNACH, QC and
  Disbursal Bank Verification at 390x844, 680x900 and 1366x768,
  1536x864, 1920x1080. Document preview also checked at 1024x768.
  Focused final Playwright 4 passed (11.3s); inspected final 390px
  case/Pre-Ops image screenshots and 1920px document screenshot.
- Backend 494 passed, 20 warnings, 8 subtests (33.97s).
  Ruff F821/F401 and compileall passed; full backend Ruff 600 existing
  findings. Final build passed (2.45s, existing lucide/large-chunk warnings).
- After publishing, Windows follow-up: clean existing development checkout,
  git pull --ff-only origin development; npm --prefix frontend ci;
  activate the existing virtual environment and run .\scripts\test.ps1.
  Authorized SM/BM: synthetic Application Documents, select PNG and PDF,
  check unsupported-file fallback at 390/680 and desktop. Authorized Pre-Ops:
  long synthetic filename, rejection reason, zoom/rotate and review form.
  Other assigned stage users: open existing synthetic Credit, Pre-Sanction,
  Sanction, Post-Ops, QC and Disbursal workspaces, check responsive fields
  and disabled reasons without mutating genuine records.
- Remaining: full per-substep/role responsive and disabled-reason acceptance,
  native PDF viewer/browser/device and Windows/MySQL, vendor integration.
  No Step 9, UAT or production deployment.
- Final full Vitest 244 passed (46 files, 27.90s). Final full Playwright
  36 passed, 4 isolated MySQL skips, zero failures (38.4s).
  Native PDF rendering is not asserted in the headless browser; PDF
  selection/iframe and synthetic PNG rendering are verified.
- Source integrity gate: 559 tracked text files in worktree, index and
  HEAD before/after commit; publication requires identical remote tree.

### Step 8 increment — accessible Sanction customer acceptance (2026-12-30)

- Continued from the previously verified development tree
  `41b5c482eb209b86cf7b5b8b17e8e9dfcf8179d0` (remote `8d31178`);
  prior GitHub Actions run 52705506917 succeeded.
- Focused on Customer Acceptance rather than changing existing maker-checker
  decision controls (already guarded). Baseline three regression assertions
  failed because upload/final acceptance lacked linked accessible descriptions.
  Added per-document reasons for upload/attestation and shared guarded final
  acceptance, including missing physical stamp evidence and verification.
  Existing role/owner checks, hash binding, signing policy and all request
  predicates remain unchanged; explicit acceptance denial has a specific
  read-only message. No backend, schema, provider or release changes.
- Focused final Sanction tests: 41 passed. Backend full pytest: 494 passed,
  20 warnings, 8 subtests (35.73s). Ruff F821/F401 and compileall passed;
  full backend Ruff remains non-green (600 existing findings).
- Windows manual follow-up: with a clean development checkout,
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  activate the existing virtual environment and run `.\scripts\test.ps1`.
  Use test cases only. Assigned Sanction user: choose manual Customer
  Acceptance on reviewed originals, check per-document attestation, missing
  stamp reference where required, missing signed PDFs and per-copy verification;
  ensure each reason clears only with its existing prerequisite. Repeat with
  an expired/unreviewed case and then as a non-owner and a role without
  acceptance permission: read-only controls and accurate explanations.
  Check at 390/680 and all three desktop sizes. Do not upload real signed
  documents or call a real signing provider. Maker and independent checker
  behavior remains as previously tested.
- Remaining: other issuance/digital start controls and remaining individual
  substep/role acceptance; real Windows/MySQL, devices, vendor sign-off and
  integration. No Step 9, UAT or production.
- Full Vitest: 249 passed in 46 files (33.45s), started before the final
  explicit permission-message adjustment; final affected component rerun
  41 passed. Full Playwright: 36 passed, 4 isolated MySQL skips (44.5s),
  including scoped descriptions and independent upload attestation at
  390x844, 680x900, 1366x768, 1536x864 and 1920x1080.
  Final build passed (2.56s), existing lucide/large-chunk warnings.
  Fixture-only browser run; no real PDF evidence, provider or live MySQL.
- Source integrity verification: 559 tracked text files; publication
  requires clean local commit and matching remote tree (no force push).

### Step 8 increment — Sanction issuance and digital-start actions (2026-12-30)

- Remote base `8dbce21e618308728c5db5db4221764b784235ef` with
  matching local tree `3b5bdaf0196ed9b27ca8874fb0d5606f5d5c5af2`;
  prior CI run 52715763252 completed successfully.
- Sanction Order + KFS and Customer Acceptance audit: accessible descriptions
  for issuance/re-issue, consolidated readiness/review rendering/final issue,
  external approval import, identical-backup restore, UAT start/stamp refresh,
  state selector and configuration/invitation refresh. Initial focused
  regression run: 7 failed, 36 passed (missing descriptions).
- Found and reproduced additional UI/server mismatch: authorized branch role
  could see write actions as a non-owner, including legacy assignment. Final
  consolidated issue could be offered while a vendor request already existed.
  Additional baseline: 3 failed, 43 passed. Aligned frontend with existing
  backend guard and consolidated-issue rejection; Lapsed/Expired now
  read-only like the backend. No server changes, authority grants, new
  requests, provider calls, or signing evidence modifications.
- Backend: 494 passed, 20 warnings, 8 subtests (40.13s). Ruff F821/F401
  and compileall passed, full backend Ruff still 600 existing findings.
- First full Vitest: 251 passed in 46 files (31.60s); first full Playwright:
  36 passed, 4 isolated MySQL skips (43.8s). Followed by owner/provider/closed
  alignment and final full reruns. Synthetic UAT configuration fixture tests
  start button gates only; no provider start is sent. Desktop 1366x768,
  1536x864, 1920x1080 and narrow 390x844/680x900 exercised for review
  copy/issuance, UAT start and manual evidence.
- Manual Windows follow-up: clean development checkout, run
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  activate existing virtual environment and run `.\scripts\test.ps1`.
  Assigned Sanction user on synthetic cases: check issuance readiness,
  re-issue reason, review-only PDF, original import and backup restore inputs;
  verify stale/provider-existing issue is blocked. Test missing configuration,
  approved state selection and test confirmation without initiating real
  signing. Different owner (pinned or legacy assignment) and branch user
  without acceptance permission: view PDFs, no write actions. Lapsed/expired
  cases read-only. Repeat at all five viewport sizes. No real provider,
  genuine customer PDFs or live database changes.
- Remaining: other stage-specific role/substep and disabled control audit,
  genuine vendor integration, real Windows/MySQL and legal verification.
  No Step 9, UAT or production deployment.
- Final full Vitest: 256 passed in 46 files (32.35s), including 48
  Sanction workspace tests. Final full Playwright: 36 passed, 4 isolated
  MySQL skips (42.7s). Final build: passed (3.42s, existing lucide
  and large-chunk warnings). Source integrity scan: 559 tracked text files
  in worktree/index/HEAD; require matching remote Git tree at publication.

### Step 8 increment — Post-Ops agreement and clearance (2026-12-31)

- Verified remote base `f6b123cb86119b52ff0ecd2f25c4ab804600e254`,
  matching tree `e47aa930e6e2acdb5c7697ae18a0046ea8fdee77`;
  prior CI run 52727501361 completed successfully.
- Audited Agreement Generation, Agreement Verification, legacy/configured
  eSign, eNACH status refresh and Pre-disbursement Clearance. Initial
  focused regression: 6 failed, 45 passed (missing descriptions, retained
  manual/MOCK evidence, superseded-condition count and owner UI).
  Fixed scoped explanations, readiness refresh serialization and role gate,
  current document signing-method evidence reset, and condition clearance
  count/owner rules to match the existing server. Added tests for explicit
  readiness pending/non-owner and legacy method switching; existing
  agreement, hash, signers, mandate and fallback payloads are preserved.
  No backend, schema, vendor calls, authority grants or policy edits.
- Full backend pytest: 494 passed, 20 warnings, 8 subtests (35.11s).
  Ruff F821/F401 and compileall passed; full backend Ruff 600 existing
  findings. Full Vitest 262 passed (46 files, 28.41s); 54 Post-Sanction
  component tests. Build passed (3.24s, existing lucide/chunk warnings).
- Browser initial run 35 passed, 4 skips, 1 failed (new mobile test incorrectly
  expected desktop aria-current=page; mobile tracker uses step).
  Focused rerun 6 passed, 1 failed because the new file locator also matched
  signing-method option text; corrected the locator to exact label. New
  clearance fixture passed at all five widths. Final full rerun required.
- Manual Windows: clean development checkout, run
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  activate existing virtual environment and run `.\scripts\test.ps1`.
  Assigned Post-Ops officer: synthetic legacy/configured agreement
  readiness; verify blocked reason, refresh and review checklist. On
  unsigned test documents, switch manual/MOCK/manual; reselect file,
  verify signers/stamp and confirm test signing afresh. Do not send real
  vendor requests. Non-owner: read-only, no readiness request. Clearance:
  superseded condition is historical, open condition owned by another role
  remains blocked, assigned authorized condition owner records evidence.
  Check 390x844, 680x900, 1366x768, 1536x864, 1920x1080.
- Remaining: QC and disbursement screen/role audit, remaining individual
  workflow substep and physical-device Windows/MySQL verification,
  vendor/legal and genuine end-to-end acceptance. No Step 9, UAT or prod.
- Final full Playwright: 37 passed, 4 isolated MySQL skips (39.8s),
  zero failures, including the new signing and clearance five-width
  fixtures. Source integrity gate: 559 tracked text files; worktree,
  index and HEAD checks required along with matching remote Git tree.

### Step 8 increment — QC checklist/rework/approval (2026-12-31)

- Verified development base `a0e02ae959772efde881df1361d607fea57f33a3`,
  matching local tree `4135fa42c95868259b9200fe2fa1a13c7d123a02`;
  previous CI run 52904292809 succeeded.
- Compared QC checklist/approval UI against existing server guard,
  qc_requirements, qc_checklist, approve_qc and transition. Initial
  focused regression 11 failed, 56 passed; final focused 67 passed.
  Checklist gates for owner, completed clearance, queries, rework choices,
  active reason and remarks; confirmation count and Boolean for every
  configured check. Pass clears rework metadata. Filter supported rework
  steps, prevent consolidated signed-agreement rework and successful live
  mandate rework per existing backend. Show saved QC evidence/rework
  outcome in read-only views and apply approval prerequisites; backend
  checks hash equality and actual role/transition. No server/schema,
  policy/authority grant, vendor or release changes.
- Current server does not permit pinned owner to perform QC checklist.
  Retained this rule. Same-owner checklist policy remains a separate
  pending business/policy requirement, not silently implemented.
- Backend full pytest: 494 passed, 20 warnings, 8 subtests (34.59s).
  Ruff F821/F401 and compileall passed; full backend Ruff remains 600
  existing findings. Build passed (4.40s, existing lucide/large-chunk warnings).
- Manual Windows follow-up: clean development checkout, run
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  activate existing virtual environment and run `.\scripts\test.ps1`.
  On synthetic cases, assigned QC officer different from workflow owner:
  completed clearance, checkbox pass with remarks or unchecked items with
  permitted target/reason/remarks. Inspect stored rework outcome and use
  returned Post-Ops step. Verify consolidated/live mandate restrictions
  without real provider calls. Separate authorized checker: review saved
  passed checklist, enter remarks, check maker/owner cannot approve.
  No writes to genuine applications. Check 390x844, 680x900, 1366x768,
  1536x864 and 1920x1080.
- Remaining: disbursement request/approval/payout screen audit, other
  role/substep and actual Windows/MySQL, devices, provider and legal
  acceptance. No Step 9, UAT or production deployment.
- Final full Vitest: 275 passed in 46 files (34.38s), including 67
  Post-Sanction component tests. Final Playwright: 40 passed, 4 isolated
  MySQL skips (53.9s), zero failures; added checklist, independent approval
  and recorded rework fixture checks at all five widths. No actual provider
  or genuine customer data. Source integrity gate: 559 tracked text files,
  worktree/index/HEAD and matching remote tree required.

### Step 8 increment — Disbursal bank/request/checker/payout (2026-12-31)

- Verified base `ed391000f7db7023c70dacadd6866e28139ac6c1`,
  matching local tree `edb556588df74a439c610b28086650703b8450ff`;
  previous CI run 52906293941 initially in progress.
- Audited existing bank_verification, disbursement_request,
  disbursement_approval, check_payout_terms, payout and payout/outputs.
  Baseline focused 11 failed, 67 passed. Fixed bank prefill/payload mismatch
  by locking verified fields and using them directly; amount-specific first
  policy band with exact plain-decimal comparison, bank checklist domain
  validation, request/approval/payout guard reasons and explicit comments.
  Known configuration/query/QC/approved request/evidence prerequisites
  mirror server; server retains effective authority, bank mode/threshold,
  branch calendar, accepted fee/hash equality, schedule and idempotency.
  No backend, schema, provider calls or financial/policy changes.
- Focused first final: 85 passed across Post-Sanction and VerificationChecklist
  component files. Added exact large-decimal policy boundary and successful
  output-only retry regression. Read-only bank account reference masked.
- Backend full pytest: 494 passed, 20 warnings, 8 subtests (36.38s).
  Run full frontend/Playwright/build and Ruff, integrity checks.
- Windows manual follow-up: from clean development checkout, run
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  activate existing virtual environment and run `.\scripts\test.ps1`.
  Assigned Disbursal officer with independent QC approval: synthetic verified
  bank fields, choose amount-appropriate mode/date/remarks; correction
  only through authorized workflow. Separate active authorized checker:
  review maker/request/net evidence, comments and active rejection reason;
  maker cannot decide. In a controlled MOCK test case verify approved key
  binding and pending/timeout/success blocks without genuine payment.
  Success output retry never requests payment. Check 390x844, 680x900,
  1366x768, 1536x864 and 1920x1080.
- Remaining: exhaustive individual step/role audit and physical-device,
  real Windows/MySQL, vendor/legal and full end-to-end acceptance. No
  Step 9, UAT or production deployment.
- Final full Vitest: 288 passed (46 files, 29.49s), including 80
  Post-Sanction and 7 shared VerificationChecklist tests. Final full
  Playwright: 43 passed, 4 isolated MySQL skips (53.7s), zero failures;
  five-width bank/request/approval/payout fixtures. No actual execution of
  bank or payout transport. Final build passed (3.26s, existing lucide/
  large-chunk warnings). Ruff F821/F401 and compileall passed, full
  backend Ruff remains 600 existing findings. Prior CI run still in
  progress at final check. Source integrity gate: 559 tracked text files
  in worktree/index/HEAD; publication requires matching remote tree.

### Step 8 increment — Credit and Pre-Sanction screening (2026-12-31)

- Verified development base `b1e65f6d6cffa1f79325c5065d75888a241a1c90`
  and matching local base tree. Reviewed existing UI and Credit API contracts.
- Scope: case-specific draft isolation, Credit recommendation/rejection and
  deviation feedback, Pre-Sanction condition readiness and read-only review.
  No backend, schema, business policy, provider or deployment change.
- Principal screen coverage inventory (fixture browser and component tests,
  not live UAT):

  | Area | Existing automated evidence |
  | --- | --- |
  | Shared workspace, navigation, alerts and master drawers | case-detail-shell, action-alerts, admin-menu-groups and master component suites |
  | Lead / Application | application-stage, case-detail-shell, onboarding and application components |
  | Pre-Ops | preops-workflow and scrutiny/checklist components |
  | Credit / Pre-Sanction | credit-stage, credit-analyst-cases, CAM, CreditApprovalWorkspace and CreditWorkspace suites |
  | Sanction / Post-Ops / QC / Disbursal | post-sanction-workflow, PostSanctionWorkspace and VerificationChecklist suites |

  The shared viewport contract checks 390, 680, 1366, 1536 and 1920 widths
  for selected case screens; not every role, product, drawer or control.
- New focused CreditWorkspace run: 19 passed, including a case switch,
  active rejection reason, complete condition gate, template removal and
  read-only authority. Backend full pytest: 494 passed, 20 warnings,
  8 subtests in 36.18s. Full final verification below.
- Manual Windows follow-up: from the existing clean checkout use
  `git pull --ff-only origin development`, `npm --prefix frontend ci`,
  activate existing virtual environment and run `.\scripts\test.ps1`.
  Assigned Credit Analyst: inspect two synthetic cases, confirm remarks
  do not carry over; valid recommendation, selected reason for rejection.
  Routed checker: review deviation with comments and rejection reason.
  Assigned Pre-Sanction operator: add incomplete condition, verify linked
  blocker, complete and remove it; check fixed template and review remarks.
  Super Admin without assigned role: read-only. Check five viewport widths.
- Step 8 remains partial acceptance: exhaustive disabled-action and
  accessibility audit, all product and role permutations, Windows/MySQL,
  provider/legal and complete end-to-end scenarios are not established.
  No Step 9, UAT or production deployment.
- Final full Vitest: 293 passed in 46 files (29.50s). Full Playwright:
  43 passed, 4 live MySQL skips, 0 failures (56.9s), including the updated
  Pre-Sanction condition form at all five viewport widths in Chromium.
  Production frontend build passed (3.46s; existing warnings). Ruff
  F821/F401 and Python compileall passed; full backend Ruff remains 600
  findings, unchanged. Source integrity scan: 559 tracked text files,
  worktree/index/HEAD; publication requires matching remote tree.

### Step 8 increment — Credit Approval decision recovery (2026-12-31)

- Base remote `a4b66b43f861d1ebc2dac0aaa44a384a48d1792b` verified with
  matching local tree; base GitHub CI run 52912166514 succeeded.
- Audited Credit Approval and case-shell Sales Submission against the
  existing FastAPI actions and server readiness rules. Resolved UI8-66
  through UI8-70: removed generic mutation retry, separated delegation
  errors, refreshed case before another decision after failure, guarded
  successful submitted level, bounded decision/validation fields,
  effective role/current state, and accessible Sales Submission blocker.
- New focused CreditApprovalWorkspace tests include failed delegation,
  failed response refresh (no duplicate mutation), input bounds and
  active rejection reason, read-only role/terminal states and successful
  level submission. No business policy, provider, backend or schema change.
- Backend full pytest: 494 passed, 20 warnings, 8 subtests, 34.94s.
  First full frontend and browser tests: 298 and 43 passed respectively,
  four live MySQL skips. Final rerun below includes additional terminal
  statuses and Application case-shell Sales Submission browser fixture.
- Manual Windows follow-up: after `git pull --ff-only origin development`
  and `npm --prefix frontend ci`, run `.\scripts\test.ps1` from the
  existing configured checkout. Credit checker on synthetic case:
  review valid CAM, invalid remarks/validity/rejection reason, delegation
  failure, failed decision refresh, role denied, successful level movement,
  no duplicate decision. Assigned Sales role: verify missing readiness
  and complete requirements. Test 390, 680, 1366, 1536 and 1920.
- Principal all-stage screen implementation has automated fixture
  coverage; Step 8 acceptance is conditional, not exhaustive. User's
  Windows/MySQL and actual role/device testing are still required; defer
  vendor/legal and actual lead-to-payout acceptance to the authorized
  integration/end-to-end work. No Step 9, UAT or production deployment.
- Final full Vitest: 298 passed (46 files, 28.62s); final build passed
  (3.14s, existing build warnings). The new Sales Submission browser
  test initially targeted the default Borrower tab; corrected fixture
  navigation, focused test passed, then repeated the complete suite.
  Ruff F821/F401 and compileall passed; full Ruff baseline remains 600.
  Final complete Playwright: 44 passed (57.5s); 4 skipped. No failed tests.
  Text integrity: 559 tracked text files; scan worktree/index/HEAD.

## Step 9 — Premium Login Redesign (2026-12-31)

- User accepted Step 8 conditionally and gave explicit continuation for
  Step 9. Remaining Step 8 manual/role/device and Windows/MySQL checks
  carry forward to Step 10 without claiming completion of them.
- Confirmed development base `04565d3ab13fbcc638df1d4a7c91536dfa60b44b`
  with matching local tree; previous GitHub CI run 52923956509 succeeded.
- Dedicated LoginScreen and login-only CSS: existing logo, orange accent,
  navy panel, responsive form, subtle motion/reduced-motion support,
  password reveal, Caps Lock announcement, in-flight duplicate guard,
  safe inline error notice and restoration state. Existing endpoint,
  payload, cookie/session/branch authorization, required inputs and
  password autocomplete preserved. No backend, policy or schema change.
- Focused LoginScreen Vitest: 6 passed. Focused browser: 4 passed, 1 live
  MySQL skip (new login viewport/keyboard, failure/loading/retry and
  session restore, plus previous expired-session fixture). Inspected
  screenshots at 390, 680, 1366, 1536, 1920 widths: no visible clipping
  or horizontal overflow. New visual design is based on existing logo
  and brand colors, not copied from another product.
- Backend full pytest: 494 passed, 20 warnings, 8 subtests (36.10s).
  First full Vitest: 304 passed in 47 files. First full browser run
  exposed ambiguous old password locators (input and newly labelled
  reveal button); changed old locator to exact input label in all six
  affected test files without weakening assertions. Final full rerun below.
- Manual Windows follow-up: pull verified development via
  `git pull --ff-only origin development`, install existing dependencies
  with `npm --prefix frontend ci`, activate local venv and run
  `.\scripts\test.ps1`. Existing locally configured demo employees:
  SM/BM, Pre-Ops, Credit Analyst/Manager, Pre-Sanction, Sanction, Post-Ops,
  QC, Disbursal and authorized Admin. Check valid/invalid sign-in, keyboard
  navigation, revealed/masked password, Caps Lock, pending/duplicate
  submit, session restoration/expiry, authorized branch selection and
  unauthorized link handling. Use synthetic accounts only; never log
  passwords or actual customer data. Check five widths and OS reduced motion.
- Step 9 implementation and fixture testing only; real Windows/MySQL,
  actual device/assistive-technology checks, prior provider/legal blockers
  and complete workflow acceptance remain Step 10 work. No UAT or
  production deployment; stop and wait for explicit Step 10 authorization.
- Final full Vitest: 304 passed (47 files, 31.55s). Final Playwright:
  47 passed, 4 isolated MySQL skips, 0 failed (1.0m), including prior
  blocking alert/reference and application sign-in tests. Final production
  build passed (2.91s; existing bundle warnings), Ruff F821/F401 and
  compileall passed; full backend Ruff remains 600 findings. The final
  responsive browser screenshots were reviewed again at mobile and desktop
  widths. Text integrity gate covers 563 tracked text files after staging;
  publication must match the verified local tree.

## Step 10 — End-to-End Testing & Defect Resolution (2026-12-31)

- Authorized continuation; verified development base
  `4165f2b5fc1a4ac301ce7571aa2d8c68559c57c1`.
- Audited existing real MySQL runner, live browser coverage, document
  evidence and synthetic actual API workflow tests. The isolated live
  seed/login coverage is not a complete lead-to-payout workflow; the
  existing actual API sanction-to-payout tests start with seeded Sanction
  records and use SQLite and synthetic/mocked dependencies.
- Isolated E2E child environment, forced MOCK integrations, disabled
  child dotenv reloading and external document storage, disposable document
  paths and fresh secrets; live Playwright workers limited to one.
  Tests assert temporary schema URLs and isolated configuration for
  migrations, repeated seeds, fixture and browser processes without altering
  the parent process configuration.
- Expanded actual API regression scenarios from 12 to 14, with pending
  and timeout payout replay; no repeat transfer, no replacement request,
  no output/UTR or success events, reconciliation required. Existing
  failure/reapproval/success, QC rework and failed eNACH/retry retained.
  No new provider call or business decision logic.
- Removed two identical duplicate legacy functions (including duplicate
  case-list route), and one shadowed PAN metadata key; preserved existing
  branch access, data and effective field mappings; added regressions.
- Focused Python: 61 passed, 9 warnings (7.38s). Full backend Ruff reduced
  from 600 to 597 findings; no unrelated bulk formatting.
- This environment has no MySQL server/client or Docker; no real MySQL,
  Windows or actual provider passes claimed. Step 10 remains in progress.
  Obtain sanitized Windows local E2E results using the dedicated local test
  DB only, with ports 8000/5173 free, via `.\\scripts\\e2e.ps1` after
  fast-forward pull and `.\\scripts\\test.ps1`. Do not share passwords,
  customer data, private storage or raw secrets. Use the existing handoff
  login-wise test script for manual acceptance. Actual approved blank
  LD-14/Kotak forms and mappings, SignDesk/Easebuzz approved integration
  docs and authorized test environment remain prerequisites for respective
  real document/provider gates. No UAT/production deployment.
- Final verification (Linux, synthetic data): full pytest 500 passed,
  24 warnings, 8 subtests passed (54.07s); Vitest 304 passed in 47 files
  (33.10s); production Vite build passed (3.63s, existing bundle warning);
  Playwright Chromium fixture suite 47 passed, 4 real-MySQL skips,
  0 failed (1.1m). Live configuration lists 69 tests, not executed.
  Ruff F821/F401 and compileall passed. Previous Step 9 GitHub CI
  run 52925848699 succeeded. Text integrity scan before and after
  committing is required; publish only to development using matching tree.

### Step 10 — automated isolated MySQL CI increment (2026-12-31)

- Verified remote development still at
  `efd4378a51a4e0daa7f1f72255badc60f67ea510` with matching local tree;
  previous CI run 52927216426 completed successfully.
- Existing CI only ran Windows Python/component/build checks; it did not
  execute the existing isolated MySQL lifecycle. Added a separate
  Ubuntu job with disposable MySQL 8.4, dynamic mapped port, read-only
  token, synthetic service password and no repository secrets.
  Browser installation and existing runner handle real migration/seed
  (twice), fixture and Playwright; the existing Windows job is unchanged.
  No deployment or provider calls.
- Parsed workflow YAML and asserted trigger/Windows job equality,
  isolated service/loopback/dynamic port, runner invocation and absence
  of repository secrets. Live Playwright discovery: 69 tests in 13 files;
  this is inventory, not a successful live run.
- Local regression: full pytest 500 passed, 24 warnings, 8 subtests
  (43.80s); Vitest 304 passed in 47 files (28.00s); Vite build passed
  (3.72s, existing large-chunk warning). Ruff F821/F401 and compileall
  passed; full Ruff remains 597 findings. Local MySQL server unavailable.
  Chromium standalone recovered for fixture-browser verification.
- Hosted job must be checked after publication; no hosted MySQL pass,
  full workflow acceptance, Windows/MySQL pass, legal sign-off or actual
  integration verification claimed. Step 10 remains in progress.
- Final local Chromium fixture suite: 47 passed, 4 real-MySQL skips,
  0 failed (58.3s). Text source integrity gate run against HEAD/index/
  worktree before and after committing; remote publication must match
  verified local tree.

### Step 10 — first hosted MySQL regression and document-focus fix (2026-12-31)

- Verified development base `22cc6879c7be476ee011b6a8dbefdecda1848837`
  with matching local tree. CI run 52929794367: Windows checks succeeded;
  hosted Ubuntu/MySQL 8.4 job initialized its disposable service, upgraded
  all ten Alembic configurations, seeded twice (created 221 initially,
  created 0 on second run) and executed all 69 browser tests. Result:
  68 passed, 1 failed, no skips (2.4m); service stopped successfully.
- The failure is the live Hyderabad BM lead-to-Pre-Ops test at its
  document-selector viewport assertion after catalogue refresh/resize
  with expanded navigation. The remaining steps in that one case did
  not execute, so do not report full lead-to-Pre-Ops acceptance.
- Review found the selector may lie outside a previously scrolled
  viewport, and selecting a document writes an empty field-error entry;
  generic first-key focus restores the selector rather than preserving
  file focus. Scoped the upload form ref, center the form when the
  employee explicitly uses Select document, focus file input without
  further scrolling, and ignore empty field errors in generic focus.
  No document policy, storage, backend, migration or provider change.
- Tests now exercise the real checklist action at three desktop sizes:
  selected document type, at least 95% viewport visibility for selector
  and file input, file focus and trial selector click; existing live
  upload/mapping/submission/review assertions retained. The fixture
  Application test passed (7.6s). No test skip added. This tests genuine
  actionability rather than assuming fixed scroll position on resize.
- No real MySQL server in the agent environment. Hosted rerun is required
  to verify the existing full real-MySQL inventory after the fix.
  Step 10 remains in progress; full lead-to-payout and provider/legal
  acceptance remain pending. No UAT or production deployment.
- Full local regression: pytest 500 passed, 24 warnings, 8 subtests passed
  (45.48s); Vitest 304 passed in 47 files (28.78s); Vite build passed
  (3.29s, existing chunk warning); Chromium fixture Playwright 47 passed,
  4 real-MySQL skips, 0 failed (57.2s). Ruff F821/F401 and compileall pass,
  full Ruff remains 597. Verify 563 tracked text sources before and after
  commit (HEAD/index/worktree) and publish matching tree, development only.

### Step 10 — Documents master reachability and borrower autosave acceptance (2026-12-31)

- Verified remote development base `b4dc6e406f5c64d855e176d03fd95f74e3c72261`
  with matching local tree. CI run 52931472614: Windows checks passed,
  real MySQL browser suite 68 passed/1 failed (2.6m). The previous
  document-control viewport assertion passed; live Hyderabad BM
  case proceeded through documents and PSR, then was blocked on
  waiting for autosave of a prefilled borrower section without its required
  change reason. Test now enters the audit reason and verifies actual
  persisted borrower address via case GET. No policy bypass.
- User's local Post-Ops screenshot confirmed an actionable gap: the
  required approved product/sub-product/language configuration is absent,
  while the diagnostic led to a retired separate screen. ProductMasters
  retained customer DocumentsMaster but no longer mounted existing
  WorkflowDocumentConfiguration or DocumentTemplateStudio. Reuse both
  in a unified DocumentsWorkspace (Upload requirements, Generated PDF
  rules, Template library), with no new top-level master routes. Admin-only
  access matches backend role gate. Preserve visited panes and support
  refreshing template choices without discarding rule changes.
- Existing template studio supports direct admin save and independent
  draft approval; the restored legal-template section deliberately uses
  the existing independent draft/approval path. Existing APIs and direct
  save behavior elsewhere unchanged. Workflow rule approval retains a
  different Admin and exact approved template IDs. Clarify fixed Sanction
  pack vs earlier split-flow rules; update backend guidance to new path,
  including blocked legacy mapping writes. No seeded approvals, schema
  changes, actual legal content, real provider calls, case conversion,
  UAT or production deployment.
- Added integration component and browser assertions for single entry,
  admin role, missing configuration, template library, unsaved rule
  preservation, template refresh, independent approval, three desktop
  widths and actual-MySQL catalogue navigation. Backend regression checks
  missing configuration points to the reachable editor. Focused frontend
  24 passed in 3 files (5.66s before final wording changes). First focused
  browser run had one ambiguous test locator matching both Sanction and
  Pre-Sanction; corrected to exact accessible name and rerun.
- Full local verification: pytest 500 passed, 24 warnings, 8 subtests
  passed (65.06s); Vitest 305 passed across 47 files (43.49s); Vite build
  passed (4.61s, existing chunk warning); final focused Chromium 2 passed
  (6.1s); complete fixture suite 48 passed, 4 real-MySQL skips, no
  failures (1.2m). Live inventory 70 tests in 13 files, not executed here;
  new hosted CI needed. Ruff F821/F401 and compileall pass; full Ruff
  remains 597. Text integrity scan before/after commit. No actual
  approved source, provider acceptance or full workflow sign-off.

### Step 10 — hosted MySQL rerun and acceptance evidence audit (2026-12-31)

- Verified development `c04e582226a7e3c7edfe4c8bea2b0ac623c92535`
  tree `3ba09c6bb9d38718451f6256f16f19386ec36a7d`, matching
  the previously locally verified source. GitHub Actions run 52943578722,
  isolated-mysql-e2e job 163915531893 completed successfully on MySQL
  8.4.13. All ten module migration configurations ran; first synthetic
  seed created 221 records, second created 0 and updated 0. Browser
  suite: 70 passed in 2.0m, no failures/skips, one worker; service
  cleanup successful. Regressions E2E10-07 and E2E10-09 passed and the
  actual Documents master navigation test passed. Windows CI test job
  163915531433 also completed successfully: pytest 500 passed, 24
  warnings, 8 subtests passed (284.63s); Vitest 305 passed across 47
  files; build passed (3.83s); Ruff F821/F401 and pre/post 564-file
  text integrity checks passed. Windows CI does not connect to MySQL.
- Coverage audit: seed-login.spec.js uses the actual server/DB for a
  synthetic lead conversion, registered-customer persistence, application
  documents/mapping, audit reason autosave, query clearance, PSR,
  sales submission to Pre-Ops and a canonical document review.
  preops-workflow.spec.js and credit/post-sanction workspace scenarios
  use mocked HTTP responses; the parameterized
  test_manual_sanction_acceptance_api.py exercises actual API routes
  with SQLite, substituted dependencies and mock adapters. Do not
  represent 70 browser passes as all-real lead-to-payout.
- Remaining technical coverage: extend real-DB synthetic cases through
  Pre-Ops, Credit, Pre-Sanction, Sanction, Post-Ops, QC and Disbursal;
  include failure/retry and role separation, never real provider calls
  in automated CI. For actual legal/business acceptance, request the
  approved blank/editable LD-14 and field/conditional clause mappings,
  approved corrected Kotak form plus plan/consent mapping, current
  SignDesk and Easebuzz sandbox contracts (no credentials in repository).
  Existing signed historic cases are not converted; no fabricated
  approvals or legal documents. Windows local MySQL remains separate.
  No UAT/production deployment. Step 10 remains in progress.
- Documentation-only evidence update; application code, schema, test
  scripts and provider settings unchanged. The preceding local test
  evidence and hosted MySQL run apply to the unchanged executable tree;
  no new application test pass is claimed for this documentation edit.

### Step 10 — Pre-Ops KYC coverage and Credit referral handoff guard (2026-12-31)

- Verified development `1eecfaa07bf7d41691da2b5cc0958229a20c9c5d`
  matches local base tree `2c59b7cf671231310e232ecdd7aef7d34985fc57`.
  The preceding documentation-only CI run 52944820169 completed
  successfully. No actual legal document supplied in this continuation;
  continue independent technical testing only.
- Audit found migration 0036 renamed Credit Deviation Review to
  Deviations and sets CAM as entry. Pre-Ops REFER/FAIL completion still
  looked for the old label, writing Query Clearance completed before
  discovering the missing route. The modern deviation decision also
  needs a submitted CAM, so aliasing the old label is insufficient and
  could skip required controls. Move completion write after destination
  validation and give explicit conflict requiring Credit policy owner
  decision. Keep PASS, configured legacy routing and recorded screening
  evidence unchanged. No new business approval or routing rule; modern
  non-pass case remains blocked until confirmed. Separate transaction
  behavior on configured routes unchanged.
- Added actual API-route SQLite regression (PASS, REFER, FAIL and
  legacy REFER); four passed, verified no completion or transition for
  missing referral route. Added live isolated MySQL KYC practice test
  after existing queue inventory checks: actual consent, denied Sales
  actor, manual mismatch correction, four check readbacks, Screening
  handoff and old-step replay denial. Separate practice case, not a
  continuation of the branch-5 lead test. JS syntax check and live test
  collection passed (71 tests, 13 files), no local MySQL available.
- Full Ruff baseline comparison using a clean archive of current base
  and same Ruff version/environment: 599 findings before and after,
  no new findings (earlier run in a different environment reported 597).
  Restricted Ruff F821/F401 and compileall passed.
- Full local pytest 504 passed, 24 warnings, 8 subtests (71.79s);
  Vitest 305 passed in 47 files (16.64s); Vite build passed (4.17s,
  pre-existing warnings); Chromium 158 fixture Playwright 48 passed,
  4 actual-MySQL skips, 0 failures (1.3m). The new live KYC scenario
  is collected but not executed locally; the hosted job must verify it.
  Pre/post commit integrity scan and verified fast-forward publication
  to development only. No UAT/production deployment.
- Required business decision before modern non-pass handoff can be
  completed: confirm exact REFER and FAIL treatment (mandatory CAM,
  independent deviation authority and when a hard stop applies).
  Do not change existing screening decisions or invent an approval
  policy. Approved LD-14, Kotak and provider contracts remain open.

### Step 10 — modern Credit referral progression (2026-12-31)

- Development base `a6ff59104e4c82760368fe3a35383b1c50f35328`
  matched local tree `3bbeeeb4d2ecab219f58892bc305a0968a612417`.
  Hosted run 52950581177 Windows and isolated MySQL jobs both passed;
  MySQL: 221 first seed records, 0 second seed records, 71 browser tests
  passed (2.5m), including the previously added KYC practice test.
- User said continue in response to proposed PASS/CAM, REFER/CAM then
  independent deviation, FAIL/hold or reject under approved policy.
  Interpret as authorization for the technical modern referral route,
  not automatic rejection or invented business authority. Modern
  FAIL remains blocked at Pre-Ops without terminal status; legacy
  configured routes unchanged. No actual legal document supplied.
- Fix E2E10-11: modern REFER targets configured CAM with a server-owned
  CAM_REFERRAL marker in stored screening. Final clearance completion
  and stage transition use the existing move_case transaction callback;
  recheck current step, open queries, screening/completion state and
  roll back on failed movement. Missing decision/configuration blocks.
- CAM preview and recomputation attach mandatory PREOPS_BUREAU_REFERRAL
  failure from persisted evidence, even if other rules pass or the
  analyst uses a manual bureau assessment. Required type BUREAU is
  locked in UI and enforced on submission; existing approved matrix,
  active reasons, mitigant and independent checker retained. Current
  referral approval is also required by downstream deviation review,
  recommendation and final approval blockers. No approved authority
  inserted; missing matrix/type remains blocking. Existing historical
  unmarked cases and bureau score calculations unchanged.
- Focused actual-route SQLite 20 passed, 1 warning (3.69s), including
  PASS/REFER/FAIL/legacy/missing route and simulated transaction rollback,
  otherwise eligible referral, wrong type/missing matrix denial, maker
  denial, independent checker and recommendation step. CAM focused
  Vitest 18 passed (2.68s). Expanded previous actual MySQL KYC practice
  to mock retry->REFER, dedupe reason only if needed in disposable DB,
  open/responded query denial, clear, CAM handoff and replay denial.
  JS syntax and live test collection (71 in 13 files) pass. No local
  MySQL, expanded hosted execution pending; actual CAM approval in
  MySQL and lead-to-payout remain unverified.
- Full Ruff 598 findings, compared with same environment clean base 599;
  restricted F821/F401 and compileall passed. No broad lint rewrite.
- Full local verification: pytest 508 passed, 24 warnings, 8 subtests
  (79.61s); Vitest 306 passed / 47 files (17.02s); Vite build
  passed (4.07s, existing build warnings); Chromium 158 fixture
  Playwright 48 passed, 4 actual-MySQL skips, 0 failed (1.3m).
  The expanded hosted MySQL test is collected but not executed here.
  Source integrity before/after commit and verified development-only
  publication required. Approved LD-14, corrected Kotak form/mappings,
  provider contracts, actual full lead-to-payout and Windows local
  MySQL remain open. No UAT/production deployment, no actual credit
  decision or provider request.

### Step 10 — final Credit approval acceptance and Sanction allocation (2026-12-31)

- Verified remote development 99cb062ec5bcca924848e1a9bc80ee609b1bef49
  equals local base tree 4b8fb8c300a19232baea2be206563bed0e7a2216.
  Hosted run 52953503406 both Windows and isolated MySQL jobs succeeded.
  MySQL job 163948636713: 71 browser tests passed (2.4m), including
  expanded KYC practice mock retry/REFER, query gates and CAM handoff.
  Not continuous lead-to-payout or external provider acceptance.
- Fix E2E10-15/E2E10-16: Conditions Review used history_row to change
  stage but retained the preceding stage owner and failed to request
  Sanction allocation. It also lacked transactional query/route guards.
  Take existing Credit state and case locks; compare live stage, step,
  status, entry timestamp and assignment; block open/responded/reopened
  queries and absent configured edge. Condition revisions, completion,
  stage/history, resetting assignee and one allocation outbox event
  are committed together. Reuse existing middleware allocation worker.
  No change to configured authority, conditions policy or historic cases.
- Actual SQLite route tests: 14 passed (3.44s), including the new test
  which checks role denial, OPEN/RESPONDED/missing edge rollback,
  condition revision, one pending allocation event and replay denial.
  Final focused test rerun after lint cleanup: 1 passed (1.08s).
- Added isolated MySQL E2E on the separate existing CM approval practice
  case (not a continuation of the KYC or branch-5 lead). Only in the
  isolated test DB, approve existing synthetic matrix via policy
  checker if necessary. Verify no LAN before final approval, Super Admin
  denial, one active LAN on replay, frozen terms, query denial at
  Pre-Sanction, clearance and handoff to configured Sanction owner.
  Stops at Sanction Decision; no synthetic or real legal document
  issuance or sanction approval in this scenario. JS syntax and
  live collection: 72 tests in 13 files; new live test is not executed
  locally and requires the next hosted MySQL run.
- Full local pytest 509 passed, 24 warnings, 8 subtests (75.68s);
  Vitest 306 passed / 47 files (19.34s); build passed (4.14s,
  existing bundle warning); Chromium 158 fixture Playwright 48 passed,
  4 actual-MySQL skips (1.3m). Restricted Ruff F821/F401 and compileall
  pass, full Ruff 598 findings (unchanged from previous base).
  Pre/post NUL/BOM integrity scan and verified development-only push.
- Open: latest hosted acceptance for this increment; actual full CAM
  approval and Sanction through payout across all scenarios; approved
  LD-14 blank editable legal source/mappings, corrected Kotak form and
  mapping, SignDesk and Easebuzz contracts; Windows local MySQL.
  No business documents requested for this technical scope; no real
  loan approval, provider request or UAT/production deployment.

### Step 10 — Credit Approval read-only role regression (2026-12-31)

- Verified development d4050f35d7a2a354678c94446be006f745a70dae,
  exact local base tree b4e8fa52879924b3a3110bbed4bdfdacb9f9d4c5.
  Hosted run 52954758786: Windows job 163952832573 succeeded;
  isolated MySQL job 163952832321 failed (71 passed, 1 failed).
  The new final Credit acceptance stopped at the SUPER01 negative
  assertion (409 instead of 403): that seed also grants CREDIT_MANAGER
  in branch 1. Correct test to use CREDITANALYST002, the seeded CAM maker,
  including direct inbox denial. Subsequent final approval/conditions
  assertions not yet verified on hosted MySQL; backend policy unchanged.
- E2E10-17: fix user-reported analyst read-only Credit Approval screen
  showing repeated access denied errors after Recommendation. Only roles
  permitted by existing inbox API request/render it; authorized errors
  remain visible, prior request results invalidated on context change.
  Case authority/terms and server authorization remain unchanged.
- Focused Vitest 12 passed; full backend pytest 509 passed, 24 warnings,
  8 subtests (44.89s); full Vitest 308 passed / 47 files (11.22s);
  Vite build passed (3.08s, existing large-chunk warning). Full fixture
  run 48 passed, 4 isolated-MySQL skips (1m) before adding new analyst
  browser scenario. Final focused Credit-stage file: 3 passed (7.6s)
  including analyst read-only, no approval action or inbox fetch, and
  layout checks at 390/680/1366/1536/1920 widths. Initial new test
  asserted disabled instead of absent action; corrected and reran.
  Restricted Ruff F821/F401 and compileall passed; full Ruff 598
  unchanged. No local MySQL execution.
- Manual local evidence (user screenshots, not automated acceptance):
  Hyderabad case 000002 progressed through Recommendation, Credit
  Approval and Sanction Decision. Switching from LMS to development
  and restarting the local UI exposed the Template library. LD-01 EN v2
  and LD-03 EN v3 shown Active; consolidated readiness still requests
  approved LD-02, LD-04, LD-05 and LD-14 English source sections. No
  legal content invented or auto-approved; request authorized editable
  sources. No new case required solely because of missing master content.
- Admin all-branch scope proposal remains pending explicit approval;
  no role/access assignment or expansion performed. Full lead-to-payout
  actual MySQL/business acceptance, actual provider contracts and Windows
  local MySQL remain pending. No UAT/production or real provider calls.

### Step 10 — Personal Loan final approval and Sanction allocation (2026-12-31)

- Verified remote development 3d460ca29008dc9da60304fd78bfd4e65684c3f4
  equals local base tree 44052f30452d72e1b58432471d42ca9dfcb78d75.
  Hosted CI run 52961033166: Windows job 163973648345 passed;
  isolated MySQL job 163973648047 failed (72 passed, 1 failed, 2.6m).
  The corrected analyst-only negative role checks passed. The next
  assertion observed actual APPROVED/decision_locked true/Sanction
  Decision rather than expected Pre-Sanction Conditions Review.
  Original SPEC defaults explicitly skip Pre-Sanction for Personal Loan;
  loan_number_service already implements this. Correct live fixture,
  assert Skipped step and stale conditions denial rather than change
  the business routing. Subsequent LAN readback/replay/assignment
  assertions were not reached in that hosted run.
- E2E10-19: final approval previously relied on best-effort post-commit
  allocation, so old assignee could remain if a team was missing or an
  exception occurred before event insertion. The LAN transaction now
  clears former owner and writes one PENDING allocation event for the
  actual configured target, source Credit. Existing API middleware
  drains the durable event; same-key replay leaves successor owner
  intact. Existing valuation/legal route, approval matrix, allocation
  eligibility and Conditions Review endpoint remain unchanged.
  SQLite service tests cover direct Sanction, retained valuation route,
  duplicate replay/new owner preservation, and rollback of LAN,
  assignee change and event. Focused 7 passed (0.90s).
- Full local verification: backend pytest 511 passed, 24 warnings,
  8 subtests (53.35s); Vitest 308 passed / 47 files (13.29s);
  Vite build passed (3.30s, existing bundle warning); Chromium fixture
  Playwright 49 passed, 4 actual-MySQL skips (1.1m). JS syntax and live
  collection 73 tests / 13 files pass. Restricted Ruff F821/F401
  and compileall pass; full Ruff 597 findings (previous 598).
  No local MySQL; new hosted actual-DB execution pending.
- User explicitly deferred Agreement & Insurance to another session.
  This increment stops at Sanction entry and does not alter legal
  template, document generation, insurance or signing code. Further
  independent Post-Ops/eNACH/QC/Disbursal fixture and actual-DB testing
  remains possible without claiming continuous lead-to-payout.
  Global Admin scope expansion not authorized; unchanged.
  Vendor contracts, actual legal content and Windows local acceptance
  remain open. No production or UAT deployment, real provider requests
  or actual credit decisions. Development-only publication required.

### Step 10 — MOCK eNACH and fallback evidence (2026-12-31)

- Verified development base 2d42a614d9c5e4014463971690ba807018748bca
  and matching local tree 6b264cdc6e92cdfa16a185f63b0144d506752b0f.
  Hosted run 52963901789 for that base: Windows test job 163983172774
  succeeded; isolated MySQL job 163983173030 succeeded (73 passed, 2.1m).
  This resolves the previous final Credit fixture failure and validates
  the new LAN and actual Sanction routing/assignment assertions.
- E2E10-20: require current assigned owner for MOCK eNACH registration,
  status refresh and fallback creation, including legacy cases without
  pinned owner. Reject unassigned and wrong officer writes; recheck
  ownership after locks. Frontend controls match server assignment gates.
- E2E10-21: bind fallback to the failed MOCK attempt's reference, signed
  EMI, schedule digest and masked account suffix. Reject mismatched
  request reference and stale evidence before approval. An independent
  checker can reject unbound legacy pending requests, and assigned owner
  can submit a new bound request. Rejection also locks and rechecks case
  workflow state. No retroactive modification to approved historical
  records. Existing independent approval role/branch gates remain.
- Focused actual-route SQLite test file 15 passed (6.68s); focused
  PostSanctionWorkspace Vitest 83 passed. Full backend 511 passed,
  24 warnings, 8 subtests (49.90s); full Vitest 311 passed / 47 files
  (10.89s); Vite build passed (3.06s, existing chunk-size warning);
  fixture Chromium Playwright 49 passed, 4 actual-MySQL skips (1.1m).
  Live collection 73 tests / 13 files. Restricted Ruff F821/F401 and
  compileall pass; full Ruff 597 existing findings. Text source integrity
  565 tracked text files pass. New hosted MySQL run pending.
- Agreement & Insurance module explicitly deferred by user; no changes to
  its legal wording, generation, signing or insurance logic. No global
  Admin expansion, actual Easebuzz provider integration, UAT/production
  deployment or live requests. Actual-DB coverage of new eNACH guards,
  continuous lead-to-payout and Windows local user acceptance remain open.

### Active Customer Acceptance correction (31 Dec 2026)

Historical implementation notes and test counts below are from the earlier
branch; see the development integration verification at the end of this file.
- Audit: fixed-pack generation was exposed only on the document review tab;
  Customer Acceptance still had the old layout. The renderer still read
  approved section content from the template master.
- Both views now show compact generation, review and manual signing in one
  screen; the existing upload/acceptance API is reused. Existing legacy
  signing in progress is preserved. A release-owned, digest-checked format
  loader is available without template-master lookup when the approved
  sources are installed. No source legal text was invented or shipped.
- Tests: full pytest 583 passed, 8 subtests passed, 136 warnings (117.73s);
  subsequent focused consolidated tests 22 passed (including the additional
  release-only lookup regression). Final Vitest 271 passed in 48 files;
  build passed with existing chunk warning. Ruff F401/F821 passed; full
  Ruff still reports existing broad findings (627). Seven targeted
  Playwright cases failed at Chromium launch, not at assertions. Actual
  viewport checks, Windows/MySQL, final legal format generation and vendor
  signing remain unverified. No migration or UAT/production deployment.

### Final two-row Sanction screen (1 Jan 2027)
Audit: code already had fixed consolidated issuance, preserved issue history,
and manual upload acceptance; UI still exposed a separate re-issue toggle and
optional standalone KFS. The active screen now has one Generate Sanction Order
action and a compact table, with one inline original-review attestation, per-PDF
physical signing/stamp evidence and previous issue links. Case revision changes
block review/upload until regeneration. API regression covers a fresh issue after
a data change, old signed copy rejection even after history reset, and automatic
Post-Ops transition only after current signed outputs exist.
User confirmed they will supply the blank approved Loan Agreement PDF/Word and
corrected insurer-approved blank form; do not release sample customer data or
unconfirmed legal text. Digital signing of this pack remains not enabled.

Verification: full backend pytest 584 passed, 8 subtests passed, 136 warnings
(98.35s); focused manual Sanction API 13 passed. Frontend 272 passed in 48 files,
focused Sanction suite 53 passed, final build passed with existing chunk warning.
Ruff F401/F821 passed; full Ruff retains 627 pre-existing findings.
Playwright targeted 7 cases failed at browser launch; retry using the OS
Chromium wrapper failed because its executable was absent, and browser download
also failed. Actual three-width visual checks, Windows/MySQL and real provider
transactions remain unverified. No migration, UAT or production deployment.

### LAP / insurance prefill source inventory (2027-01-01)

Extracted the supplied LAP RAR privately, processed all 18 Word files and
inventoried 61 insurance input groups without copying sample values. Reused
source-bound Word converter, added LAP-specific reviewed row mappings and a
development/test local case reader using existing LOS context. Synthetic source
run filled 40 Word occurrences and 18 insurance fields; remaining Word
occurrences 1,143, insurance unmapped 27/manual 16. No sample or customer
document bytes committed. See docs/LAP_DOCUMENT_FIELD_MAPPING.md for user action
list. Main LAP agreement, blank approved PL agreement and corrected insurance
form are pending; source review does not enable Sanction issuance.

Verification of final review changes: full backend pytest 588 passed, 8 subtests
passed (136 warnings); focused review tests 8 passed. Frontend 272 passed,
production build passed (existing chunk-size warning). Changed Python files pass
Ruff; full repository Ruff still reports 675 existing findings. Playwright
post-sanction suite 7 failures at browser launch because Chromium is unavailable;
desktop widths, real Windows/MySQL case review and final document layout
remain unverified. No UAT/production deployment.

### Personal Loan release gate and local field review (2027-01-01)

Extended the existing private review CLI to PL sources without duplicating the
LAP path. Inventory-only run against 14 Word documents and the insurance source
counted all sections LD-01 through LD-13 plus declarations, 770 Word occurrences
(66 mapped occurrences, 704 require review), and 61 insurer input groups. Reference
PDF page count is 72; user confirmed that structure with case-dependent
pagination and will provide the approved blank main agreement. Actual blank
main agreement still required. No source
customer data or signed reference bytes committed. The compact Sanction table
shows actual page counts and refuses to use older template-master fallback for
fresh consolidated issuance when the approved release is not installed. The
existing manual upload and transition gates are unchanged.

Local Windows PowerShell 5.1 inventory/real-case review (run from the repository
root; put source files in a private-documents folder; use an authorized local
administrator and the internal application ID, not an application number):

    $env:ENVIRONMENT = "development"
    $env:PYTHONPATH = "$PWD\backend;$PWD"
    python -m scripts.review_lap_prefill .\private-documents\pl-source .\private-documents\insurance.html .\private-documents\pl-review --product PL --reference-pdf .\private-documents\reference.pdf
    # For a real case, choose a new output folder and append:
    # --application-id <internal-id> --employee-id <admin-id>

The local report is review-only; do not send it to SignDesk. No migration or
deployment required for these changes.

Verification: full frontend 272 passed (48 files); production build passed
(existing chunk warning). Focused PL/LAP source and consolidated document tests
32 passed. Changed Python files pass F821/F401; full Ruff has 675 pre-existing
findings. Playwright post-sanction 7 failed before navigation because the
Chromium executable is absent. Desktop visual checks, local Windows/MySQL
real-case prefill and final live signing remain unverified.
Final backend suite after the source-mapping changes: 590 passed, 8 subtests
passed, 136 warnings. No UAT or production deployment.

### Development-only LOS integration (2027-01-01)

- Ported the reviewed fixed Sanction generation, manual-signing and source
  prefill changes onto development head c82710ec, preserving its dashboard
  modernization, eNACH, QC and disbursal controls. No LMS-specific code is
  included, no LMS history rewritten and no database migration required.
- Verified full backend: 519 passed, 8 subtests passed, 24 warnings.
  Full frontend on the final development base: 323 passed (50 files);
  Vite build passed (existing chunk-size warning). Changed Python files
  passed Ruff F821/F401; broad Ruff check reports 640 findings.
- Targeted Playwright: 14 failed before navigation because Chromium's
  executable was missing; installation was attempted and failed. Actual
  visual checks at 1366, 1536 and 1920 pixels, Windows/MySQL, real-case
  prefill and final signing remain unverified.
- No filled customer sample or unapproved legal format is included.
  Pending final blank agreement, corrected insurer form and vendor contract.

### UI modernization — initial shared design-system increment (2027-01-01)

- Approved reference is the user-supplied Ayodhya navy-header loan case
  design. Development baseline a6a52fc0d4264f5b8c480ffd0e18432e6fe9cb74.
- Audit: 44 existing non-test JSX source files and 15 registered dynamic
  case-screen keys (not an exhaustive screen count); no TypeScript source
  or compiler setup. LOS and administrative workspaces exist; LMS is on
  separate branch. Existing Reports shortcut opens the application register.
- Added centralized theme and locally bundled OFL Inter, role-filtered
  module navbar, horizontal case tracker with saved expanded preference,
  compact light workspace and existing form/table/dashboard presentation
  updates. Added server-item-based intake readiness component. Changed no
  backend, integration, database or permission code.
- Individual module acceptance, dashboard count reconciliation, complete
  lead-to-disbursement live journey and Windows/MySQL verification remain
  open. No claim of complete UI migration or approved production readiness.
- Scope remaining: finish route/role/screen inventory and consistent
  component migration; align every sub-stage and readiness view with
  reference; confirm LMS/Collections/Accounts/MIS scope and integration;
  verify all dashboards/reports, keyboard accessibility and all viewports.
- Verification: backend pytest 511 passed / 24 warnings / 8 subtests
  (no backend changes); Vitest 314 passed across 49 files; Vite build
  passed with existing chunk-size warning. Full final fixture Playwright:
  49 passed, 4 live-MySQL skips, 0 failed (1.4 minutes). Checked 1366,
  1536, 1920, 2560 desktop case widths plus narrow/mobile fixture widths;
  captured 120 final fixture screenshots. Earlier browser launch failure
  recovered with isolated Chromium; earlier layout test expectations
  updated to check horizontal position, no overlap and saved preference.
  Restricted Ruff F821/F401/compileall pass, full Ruff retains 597
  existing findings. No TypeScript validation (not configured), no live
  MySQL suite, provider calls or production deployment.

#### Reference refinement — second increment

- Refined header layout for both intake and existing case shells, preserved
  secondary case metadata within More application details, reused horizontal
  stage navigation in intake and compacted workflow/history controls.
- Application Borrower now displays supporting document summary and
  existing Sales readiness in two-column desktop composition; Pre-Ops
  current-step readiness is shown alongside existing verification controls,
  with correct loading/error and scope context. Readiness falls below the
  content on smaller screens. No changes to workflow/data APIs or backend.
- Added explicit responsive fixture regression for a horizontal desktop
  stage row, right-aligned readiness, mobile stacking and real-rule-based
  completion. Mock fixture values are test-only. No LMS branch integration,
  production deployment or all-screen visual acceptance claimed.
- Final stable fixture browser run: 50 passed, 4 real-MySQL skips, zero
  failures. Earlier Credit tests caught hidden customer/loan identifiers;
  restored both to the visible identity row, and reran the full suite.
  Reference case screenshot assertions passed at 1366, 1920, 2560 and
  390 widths. Vitest 314 passed /49 files; final Vite build passed with
  existing chunk-size warning. Backend unchanged; prior 511-test run not
  repeated in this presentation-only increment. Windows/MySQL and full
  screen acceptance remain pending.

#### Login reference alignment — third increment

- Adapted Employee sign in and session restoration to the same navy header,
  existing original logo asset, gold wordmark, shared Inter and light
  section/card surfaces as the authenticated workspace. Compact inputs
  and contrast-safe orange submit action; narrow screens stack the panels.
  No fake module links or data in the unauthenticated view.
- Changed presentation only; authentication, form names and API contracts,
  existing sessions and role enforcement remain unchanged. The supplied
  approved image is a loan-detail reference, not a separate login mockup.
- Focused unit tests 6/6 and browser tests 3/3 passed. Browser captures at
  390, 680, 1366, 1536, 1920 and 2560 widths with no horizontal overflow
  or vertically clipped sign-in card at tested heights. Checked keyboard
  focus, reduced motion, password masking and reveal, failure and retry,
  duplicate-submit prevention and session restoration. Before/after login
  screenshots provided separately using synthetic fixture environment.
- Full Vitest: 314 passed / 49 files; Vite build and UI contract checks
  passed with existing chunk-size warning. Backend unchanged; no new live
  provider calls or actual Windows/MySQL verification. Complete screen-by-
  screen visual acceptance and cross-module branch scope remain open.
- Final full fixture Playwright run: 50 passed, 4 real-MySQL skips, no
  failed tests (1.3 minutes). Fixture-only Vite proxy warnings occurred
  for unmocked endpoints with no running backend; not a live integration run.

#### LOS dashboard refinement — fourth increment

- Reusable dashboard workspace and metric cards with shared navy/light/
  orange design tokens, compact controls, functional drill-down, graph/data
  switching, proportional stage chart, branch totals and recent applications.
  Improved mobile filter layout and contrast of hamburger and search tools.
- Existing authorized list/lead API only; show unavailable values instead
  of fabricated zeroes, direct count/drill-down reconciliation, exclude
  pending payout from Disbursed, deduplicate leads before product filtering.
  Loading/error/retry state and request sequence prevent old list responses
  overwriting a newer list. Credit Analyst remains scoped to assigned work.
- Verified 1366, 1536, 1920, 2560, 768 and 390 widths using synthetic
  fixture data; before/after dashboard screenshots and analytics capture.
  No live customer data, API/database changes or new permissions.
- Final full Vitest 319 passed / 50 files; production build and contract
  checks passed with existing bundle-size warning. Full fixture Playwright
  run 52 passed, 4 live-MySQL skips, 0 failures (1.5 minutes);
  final focused browser rerun 3 passed on final source, including assigned
  Credit case navigation, count/filter reconciliation and loading/retry.
  Unmocked calls emitted fixture-only local proxy warnings in full run.
  Backend not rerun (unchanged). Historical stage-event counts, real
  bureau/RTD/insurance/partner/approval/query rollups, region/cluster
  filters, Excel export and actual-DB reporting remain pending.
  No production or UAT deployment; all-module visual acceptance pending.

### 2027-01-01 — LOS stage-specific navigation refinement

- User confirmed replacing overlapping stage dropdowns with inline configured
  substep tabs and limiting common case data navigation to authorized
  Application/Pre-Ops/Pre-Sanction views, including Credit and Post-Ops.
- Added shared CaseStepTabs and branch-aware presentation access helpers.
  Horizontal tracker no longer expands or opens flyouts. Future and
  unauthorized stage buttons cannot mount restricted workspaces; preserve
  Query, history, authorized return action and existing server gates.
  Both canonical intake and legacy case detail routes use the new navigation.
- Verified browser screenshots for Credit and Sanction at 1366, 1536 and
  1920 and narrow viewports; Application readiness/form navigation retained.
  Tests assert Sanction keyboard navigation cannot trigger a Credit request,
  Post-Ops can inspect earlier data-only pages, and Pre-Ops handoff shows
  Credit position rather than mounting its inaccessible workspace.
- Build and UI contract checks passed (existing bundle-size warning).
  Full Vitest: 325 passed / 52 files. Full fixture Playwright on Chromium
  141: 52 passed, 4 real-MySQL skips, zero failures. Initial ambiguous
  legacy test selectors and changed Pre-Ops role expectation corrected;
  re-ran the full suite. Fixture-only unmocked API proxy warnings remain.
- Backend, Windows/MySQL, real role assignment and full live loan journey
  not rerun (frontend-only scope). No UAT or production deployment.
- Publication integration: preserved the newer development commit
  `b40b910` (Sanction fixed-document workflow and prefill) and combined
  its documentation and test coverage with this navigation increment.
  Revalidated the combined tree: 329 frontend unit tests, 53 fixture
  Playwright tests passed, 4 live-MySQL tests skipped; build, UI workflow
  map and 583 tracked text files passed. No backend or actual provider
  execution rerun during this frontend integration.

### 2027-01-01 — reference alignment follow-up (UI-10)
- Compared the user's current Super Admin LOS screenshot against the approved
  reference. Reduced chrome density; compacted breadcrumbs, permission notice,
  actual case summary, workflow history/return controls, position and both
  stage-specific and common-data tabs. Fixed legacy white stage-label contrast.
  Navbar active LOS uses brand-orange and large white text; retained dark
  accessible orange for smaller action text. No backend or schema edits.
- Browser regression extends the reference fixture to 1270 × 555 (approximate
  zoomed desktop logical viewport) and verifies exact navbar/active-module
  colors, stage-label visibility, responsive tracker, form and readiness layout.
- Production build and UI contract/source-integrity checks passed; existing
  bundle-size warning. Full Vitest: 329 passed (52 files). Full fixture
  Playwright: 53 passed, 4 real-MySQL skips. Reviewed case screenshots;
  actual company transparent reference logo, Windows/MySQL manual review,
  full live workflow and remaining screen-by-screen acceptance are pending.
- No UAT/production deployment. Local development change awaits publication
  approval.

### Sanction-to-Disbursal workflow completion increment (2027-01-01)

| Audit | Existing implementation | Change |
| --- | --- | --- |
| Consolidated manual signing | Actual route tested through clearance/QC | Reuse the same full route test through approved net payout |
| Post-Ops mandate | MOCK and retry, owner and independent fallback checks | Test failed/refreshed/retried mandate in consolidated path |
| QC and Disbursal | Independent checker, rework, payout idempotency | Exercise both insured and uninsured consolidated cases, guarantor in insured fixture |
| Integrity | Original/signed validation at acceptance and clearance | Repeat consolidated evidence check immediately before a new payout |
| UI | Existing separate sub-stage screens | One compact current-step guide and role-restricted shortcut |

- Full backend 519 passed, 8 subtests, 24 warnings; final expanded
  actual-route SQLite file 15 passed (including the consolidated
  failure/retry and rejected/missing signed evidence tests).
  PDF rendering, allocation outcomes and vendor adapters use isolated
  synthetic fixtures; no actual customer signing or payment.
- Latest combined navigation base 50613efe: full frontend 332 passed
  (52 files), build passed. Targeted Playwright 14 failed before navigation
  because Chromium executable was unavailable; three-width visual checks
  unverified. Changed Python files Ruff F821/F401 passed; full Ruff
  640 findings. No LMS changes or UAT/production deployment.
- User confirmed final blank approved main agreement and corrected
  insurer form are not presently available. Do not enable new legal
  issuance using unapproved sample formats. Actual Windows/MySQL,
  final real-case document prefill, SignDesk, Easebuzz, bank and payout
  integrations remain unverified.

#### Reference UI publication integration (2027-01-01)

- User approved publication of the reference UI refinement (663261e).
- Preserved intervening development commit 14da08b (guided Sanction-to-
  Disbursal handoff and payout evidence revalidation); merged both sets of
  documentation without replacing either implementation.
- Combined tree verified: production build, workflow UI contracts and 583
  tracked text files passed; Vitest 332 passed (52 files), Playwright 53
  passed / 4 live-MySQL skips, focused consolidated Sanction acceptance API
  tests 15 passed (SQLite, one deprecation warning). Browser fixtures can
  log unmocked API proxy warnings; actual Windows/MySQL and live vendor
  execution remain unverified. No production deployment or UAT.

### 2027-01-01 — return dialog clipping follow-up (UI-11)

- Reviewed the user's screenshot after publication 2348594. The return form
  was positioned fixed under the nested stage-navigation rail and clipped by
  the surrounding workspace. Replaced it with a native modal (viewport
  centered, scrollable, keyboard-focus managed). Return trigger now has a
  visible text label on desktop; stage labels/permissions, earlier-step
  selection, reason validation and API submission are unchanged.
- Added an actual-length synthetic Sanction case identifier and historical
  Pre-Sanction inspection regression at 1366, 1270, 1015, 820, 390 and 1920px.
  Verified no page-width overflow, workflow/metric/data-tab bounds, native
  modal bounds, required target/reason, Escape and focus restoration.
  Reviewed the screenshot at 1015 × 830; no clipped dialog.
- Build, UI contracts and 583 tracked-text integrity checks passed; existing
  bundle warning. Vitest 332 passed / 52 files. Full fixture Playwright 54
  passed, 4 live-MySQL skips. No live customer case return, backend changes,
  UAT or production deployment. Actual Windows/browser acceptance remains
  pending; localized UI correction awaits publication approval.
- User authorized publication and standing approval to push verified
  AyodhyaFinance code changes to development without repeated confirmation.
  Production deployment still requires explicit approval.
### Credit data tabs and pre-approval corrections (2027-01-01)

- Common case tabs now remain in one horizontally scrollable row; authorized Credit roles
  can open them directly, without switching to a previous workflow stage.
- Credit corrections before first final approval require a reason and invalidate dependent
  CAM, approvals, fees, mandate and document evidence as appropriate. Where identity or
  customer evidence changes, return to Pre-Ops. Credit branch permissions and maker-checker
  remain in force; individual allocation is not required for Credit data correction.
- The same case section endpoint is reused; Credit evidence uploads are audited, pending
  review, and reopen document scrutiny. Previous files and decision rows are preserved.
- Verification: full backend 539 passed, 8 subtests (before the additional combined HTTP
  regression was appended); focused correction suite 35 passed including the additional
  API regression; final frontend 333 passed (52 files), build passed after integrating
  development 2348594, 12c8835 and the readiness fix. Targeted Playwright 22 failed before
  navigation (Chromium executable unavailable); viewport checks unverified.
  Targeted Ruff F401/F821 passed; full Ruff scan reported 637 findings.
- Consolidated agreement workflow remains tested with synthetic data and mock providers.
  Approved blank main Agreement and corrected Kotak form remain unavailable; actual
  legal PDF release, real provider flows, Windows/MySQL and visual verification remain
  open. No deployment or LMS change.


- Follow-up from the user's HTTP 422 screenshot: automatically check fixed Sanction
  readiness, disable Generate when the current language/release or other requirements
  are not ready, and offer Refresh readiness. The existing two-document signing flow
  and final server validation remain intact. The 90 focused Sanction frontend tests
  passed, including no issuance POST while the legal source is missing.

### 2027-01-01 — compact operational workspaces (UI-12 / UI-13)

- Employee directory is list-first with icon Create/Edit actions opening a
  responsive native dialog. Preserved inputs, validation, API payloads and
  edit role/branch restrictions; cleared stale case header on organization
  masters. Added create/edit payload, focus, cancellation and viewport tests.
- Replaced duplicate post-sanction heading/guidance cards with a compact
  status and next-action strip. Loan documents toolbar and table have priority.
  Kept all authorization, query, TAT and document readiness messages.
- Integrated the concurrent development change 04d5f4d without weakening
  its document readiness guard or Credit correction access. Verified final
  build and UI contracts; 333 Vitest tests (52 files) and 55 fixture
  Playwright tests passed, 4 live MySQL tests skipped. Compact Sanction
  status strip verified at 1366, 1536 and 1920px; employee dialog verified
  at desktop and mobile widths. Windows/MySQL and actual approved document
  generation still pending. No production deployment.

### 2027-01-01 — compact fee and Credit / Pre-Sanction information (UI-14)

- Generic fee breakdown is an icon action in the existing workflow bar,
  not another full-width card. Popup preserves actual gross/net, charge
  details, total, GST and APR with locked/estimate distinction. Existing
  fee-change approval controls stay unchanged.
- Credit / Conditions Review headers show owner, TAT, priority and applicable
  state in a compact row. Step details uses a shared read-only native dialog
  for case, assignment and due-date details.
- Browser fixture verified both dialogs, Escape/close, focus restoration,
  fee amounts, existing form drafts and viewport bounds at 1366, 1920,
  1015 and 390px. Reviewed desktop and narrow screenshots. Case-switch
  unit regression now checks popup identity and draft isolation.
- Build and text/UI checks passed; Vitest 333 passed / 52 files.
  Full fixture Playwright 55 passed, 4 live MySQL skips; final focused
  Credit/Pre-Sanction browser regression repeated after preserving case
  deadline detail. Actual Windows/MySQL acceptance and live document
  generation remain pending. No backend changes or production deployment.

### 2027-01-01 — compact internal query dialogs (UI-15)

- Case Query tab is list-first, with live pending/total count, query text,
  status badges and an empty state. Raise query and Respond open native
  dialogs; Application and Pre-Ops raise actions reuse the same component.
  Existing payloads, authorization, clear/reopen actions and workflow rules
  are unchanged.
- Dialogs preserve drafts on failure, prevent duplicate submissions, close
  on success and restore focus. Verified Escape, required fields, exact
  request payload, status/count updates and bounds at 1366, 1920, 1015 and
  390px using browser fixtures; reviewed desktop dialog screenshot.
- Production build passed (existing bundle size warning). Vitest 334 passed
  / 53 files; full fixture Playwright 56 passed, 4 live MySQL tests skipped.
  Actual Windows/MySQL acceptance remains pending. No backend changes or
  production deployment.

### Insurance HTML source review

Added a private, inert insurance layout alongside the existing field inventory.
Focused review and consolidated-document tests: 29 passed. Local mirror regression:
541 pytest passed (8 subtests), 333 frontend tests passed, frontend build passed.
Changed Python files pass Ruff. Browser execution was blocked by the missing
Chromium binary; no browser success is claimed. No customer source files were
included in the changes.

### 2027-01-02 — Query overlay instead of a full-page query block (UI-16)

- Main LOS and intake Query actions now open an accessible dialog with the
  query list, count and permitted actions; no permanent query list replaces
  the current step. Raise/Respond retain their compact forms. Close and
  Escape preserve the selected screen and focus; nested Escape closes only
  the topmost dialog. Existing intake read-only restrictions remain intact.
- Pre-Ops and Post-Ops refresh server readiness after a query mutation
  without requiring a stage change. No backend or schema changes.
- Fixture browser verified overlay and create form at 1366, 1920, 1015
  and 390px; checked desktop and mobile screenshots. Intake journey test
  preserves entered address; Pre-Ops and Post-Ops query-clear regressions
  passed. Production build and UI contracts passed (existing bundle size
  warning); Vitest 335 passed / 53 files; Playwright 56 passed, 4 live
  MySQL tests skipped. Actual Windows/live MySQL acceptance remains
  pending. No production deployment.

### Database-backed sanction prefill continuation (2027-01-02)

Added borrower contact aliases, saved purpose and company legal identity, elected
insurance plan identifiers, and a server-rendered repayment schedule table.
The 14 supplied Word files and insurance HTML were exercised privately using
synthetic values; no customer source or signing evidence was published. The
repayment annexure generated successfully (one page for 24 instalments).
Focused tests: 27 passed. Frontend regression: 333 passed in 52 files; build
passed. Ruff F821/F401 on changed Python files passed; full Ruff reports 622
findings. Focused Playwright attempt: 1 infrastructure failure (missing Chromium),
1 interrupted, 13 not run; no viewport pass claimed. Real Windows/MySQL,
final source approval and live signing remain unverified.
Final backend regression after formatting: 546 passed, 8 subtests passed
(28 warnings). Regression was run on the available local mirror; changed
code-base blobs were verified against the development branch before publishing.

### 2027-01-02 — Direct query creation action (UI-17)

- Replaced the two-click empty Query modal with a compact right-aligned
  Raise query button opening the form directly. Query history appears only
  when records exist; existing query actions and blocker-driven history
  remain accessible. No workflow, API, authorization or database changes.
- Verified one-click creation, history visibility, focus, payload and
  responsive bounds at 1366, 1920, 1015 and 390px. Intake, Pre-Ops and
  Post-Ops regressions passed. Vitest 336 passed / 53 files; fixture
  Playwright 56 passed, 4 live MySQL tests skipped. Actual Windows/MySQL
  acceptance remains pending. No production deployment.

### Sanction-to-Disbursal regression (2027-01-02)

- Replaced the consolidated issuance test's renderer stub with the actual
  release loader and PDF renderer, using temporary synthetic approved test
  formats (not deployable lending documents). Four API scenarios reached mock
  payout: opted insurance and guarantor, no insurance and multiple
  co-applicants, separate KFS, and fresh maker/checker Sanction Decision.
  Exercised missing release/data blockers, changed schedule, unresolved query,
  signed upload validation, preserved superseded evidence, mandate failure and
  retry, QC rework, independent disbursement approval, payout idempotency and
  retryable unsigned output generation. Actual Welcome Letter and Repayment
  Schedule test PDFs were rendered, including UTR and repayment data.
  Allocation outbox and case document context are test fixtures.
- Actual verification on the local mirror: backend 548 passed and 8 subtests
  passed; frontend snapshot with concurrent development UI changes 335 tests
  passed in 52 files and build passed (bundle-size warning). Focused Ruff
  F401/F821 passed; full Ruff still reported 617 findings. Playwright stopped
  at browser launch (1 failed, 13 not run); Chromium installation was blocked
  by HTTP 403. Viewport verification and Windows/MySQL remain unverified.
- Release blockers remain: approved reusable final Agreement and applicable
  Insurance source and mappings, approved unsigned post-disbursement formats,
  consolidated digital signing and actual vendor mandate/payout verification.
  Synthetic formats and provider mocks must never substitute for real approval.
  No UAT or production deployment performed.

### 2027-01-02 — Floating workflow status and guidance (UI-18)

- Removed the status strips from Credit/Pre-Sanction and Sanction through
  Disbursal. The shared 44px bottom-right control expands on hover or
  keyboard focus, opens a small native details dialog on click, and
  preserves server-reported status, assignment, priority, TAT, next action
  and authorized navigation. Actual blockers and workflow forms remain.
- Checked expanded, collapsed and dialog screenshots; browser tests cover
  390, 680, 1015, 1366, 1536 and 1920px, focus restoration, accessible
  descriptions, no extra status row and unchanged workflow guards. Added
  bottom scroll clearance so final actions can move above the indicator.
- Vitest: 337 passed / 54 files. Fixture Playwright: 56 passed, 4 live
  MySQL skips. Production build passed (existing bundle-size warning).
  Windows/live MySQL acceptance pending. Frontend-only change, no
  production deployment.

### 2027-01-02 — Sanction format release diagnostics

- Added read-only source preflight and grouped missing/invalid section and
  case-data messages. Added guards for review-only and unmapped Word
  placeholders; no legal source files or customer samples installed.
- Actual preflight against this workspace: exit 2, every required English
  agreement section plus conditional guarantor/insurance source absent.
  The previously supplied filled reference has 72 pages, but the reviewed
  blank LD-14 source corresponding to pages 38–72 remains outstanding.
- Actual local regression: 553 backend tests and 8 subtests passed, including
  28 focused consolidated format tests. Frontend snapshot incorporating
  concurrent UI changes: 336 tests / 53 files passed, build passed (existing
  bundle-size warning). Focused Ruff F401/F821 passed; full Ruff 619 findings.
  Playwright: 1 stopped at browser launch, 13 not run. Windows/MySQL, actual
  provider execution and real approved lending document generation remain
  unverified. No UAT/prod deployment.

### 2027-01-02 — Application history popup (UI-19)

- Tracker opens a read-only, searchable history dialog without replacing
  the current workflow form or triggering a stage transition. Configured
  intake Timeline and read-only configuration fallback use the same
  overlay; existing server access controls are unchanged.
- Movement timestamps display IST, including UTC timestamps returned
  without offsets. Desktop tables wrap columns; narrower screens scroll
  within the dialog. Compact empty state, keyboard dismissal, restored
  focus and unchanged drafts verified.
- Vitest: 337 passed / 54 files. Fixture Playwright: 57 passed, 4 live
  MySQL skips; final focused case/intake regression: 9 passed, including
  history at 390, 680, 1015, 1366 and 1920px. Production build passed
  (existing bundle-size warning). Windows/live MySQL acceptance pending.
  No production deployment.

### 2027-01-02 — Compact case access and optional correction test OTP (UI-20)

- Removed the read-only banner in favor of a top-right floating eye
  button with hover/focus detail and a popup; notification toast has
  clearance. Removed common application tabs from Credit and retained
  authorized inspection in Application, Pre-Ops and Pre-Sanction.
  Raise query now has a stable outlined background and small hover scale.
- Confirmed with user: OTP only for edits to saved customer data, not first
  entry. Added opt-in `CUSTOMER_EDIT_TEST_OTP` for explicit synthetic-data
  development/test environments; backend gate runs before writes, not
  instead of RBAC/assignment/term locks. Intake manual drafts stay in
  memory while switching tabs in test mode. No real SMS integration;
  production verification remains pending, unset configuration preserves
  existing authorization and saves.
- Final frontend verification: 342 Vitest tests / 55 files, build passed
  (existing bundle-size warning), 59 Playwright fixture tests passed,
  4 live MySQL tests skipped. Backend: 561 tests and 8 subtests passed
  with repository-root PYTHONPATH. Verified cancel/wrong/correct OTP,
  absence of OTP from saved section payload, eye indicator and query hover.
  Windows/live MySQL and real customer OTP provider acceptance pending.
  No production deployment.

### 2027-01-02 — Compact customer reference canvas (UI-21)

- Corrected historical Pre-Ops customer inspection: the existing server
  application readiness now appears in a right-side panel, explicitly
  labeled as application requirements rather than the live stage decision.
  Responsive layout stacks the panel on small screens without fabricated counts.
- Primary read-only customer fields sit in a compact three-column form;
  address and identity fields remain accessible through a disclosure.
  Access reasons and authorized correction requests use dialogs rather than
  disabled controls and full-width blocks. Editable fields and business
  permissions, including customer-edit test OTP, are unchanged.
- Supporting Documents shows every returned file, its recorded status, IST
  upload date/time and a per-file action using the existing document preview.
  Compact sticky table header and bounded scrolling avoid long page growth.
  Brand-orange editable customer primary action uses navy text for contrast.
- Verified 343 frontend unit tests (55 files), production build (existing
  bundle-size warning), and 60 Playwright fixture tests; 4 live-MySQL tests
  skipped. Historical customer view and screenshots verified at 1366,
  1920 and 390 px, alongside the existing multi-viewport reference test.
  No backend/API/schema changes or production deployments. Existing Windows
  database and exact visual acceptance remain to be checked by the user.

### 02 January 2027 — Compact case header and step access guidance

- Moved the current/inspected workflow position into the stage tracker utility
  row, preserving history, return and fee details. Removed the redundant
  content strip and moved the exact read-only step reason into Step details.
- No backend flow, role, assignment, maker-checker or document changes.
- Frontend unit suite: 344 passed; production build passed. Focused Playwright
  case detail and post-sanction suites: 25 passed (includes 1366, 1536, 1920 px
  and smaller widths). Browser tests use synthetic API fixtures, not a live
  MySQL database or provider credentials.
- The LD-14 review extracted privately from the supplied filled agreement
  is not an approved released format. No sample customer information or
  review source is committed. Source-field mapping and reviewed release
  installation remain separate work; readiness checks must not be bypassed.
- Full regression: backend 561 passed (8 subtests); full Playwright 60 passed,
  4 skipped (live MySQL fixtures). Ruff full baseline reports 614 findings;
  undefined-name check passes. No new Python code in this UI-only change.

### 02 January 2027 — LD-14 case-context prefill

- Existing LD-14 draft references 38 fields: 13 already exposed, nine
  additional mappings now supported (some conditional on valid saved data),
  and 16 legal/operational mapping decisions still open. Added source
  diagnostics and kept blank/unverified values blocked. No schema change,
  approval bypass, case write, signed-document replacement or release asset.
- Backend 586 passed, 8 subtests passed (28 warnings); focused case-context
  and prefill tests 30 passed. Frontend 344 passed, build passed (existing
  bundle-size warning). Playwright 60 passed, 4 live-MySQL tests skipped;
  1366/1536/1920 and narrower viewport fixture checks included. First browser
  attempt could not launch the installed system wrapper; successful rerun
  used a working Chromium binary.
- Ruff new modules pass; changed existing modules have only the same two
  pre-existing findings, and full undefined-name check passes. Full repository
  Ruff 0.17.7 reports 619 existing findings. Windows/MySQL, final reviewed
  fixed-format release installation and live vendor signing/payout remain
  unverified. No UAT or production deployment.

### 02 January 2027 — Customer-reference LOS screens and overlays

- Updated shared case fields and operational stage presentation (Pre-Ops, Credit,
  CAM, Pre-Sanction, Sanction, Post-Ops, QC and Disbursal) to use the Customer
  reference font, palette, controls and bounded scrolling.
- Case identity drawer retains actual returned identifiers; absent IDs are
  shown as not recorded. Supporting documents and evidence use same-page
  native dialogs; document upload and configuration/request controls remain
  available in the upload overlay. The read-only workflow reason stays in the
  existing floating step indicator.
- Co-applicants/guarantors and bank-account records use compact repeated
  forms; bank selection pairs both flags in the existing account JSON and
  sorts the selected account first. This does not change actual payout routing
  or introduce server-side bank-account policy enforcement.
- Personal/Employee Loan shows Residential Data in the legacy PSR tab.
  Business product PSR fields and existing workflow rules are preserved.
- Leads listing, status information and loan details are compact overlays;
  Pre-Ops completed verification panels are visible without an extra click.
- Local production build and frontend unit tests passed. Browser regression
  could not launch in this executor because the installed Chromium launcher
  has no executable at /usr/lib/chromium/chromium. Visual acceptance on the
  Windows/local MySQL installation remains pending.

### Sanction source mapping continuation

- Six additional document keys from existing approved case/fee/schedule data
  and an optional absolute private release directory. CLI and runtime use the
  same setting, with no fallback to bundled files when configured. No SQL
  migration and no generation/signature gate change.
- Six blank Word sections mapped privately for 96 explicit placeholder
  occurrences. Remaining marks include signature space, future-use forms,
  conditional clauses and policy-dependent values. LD-14 and insurer release
  are still not approved/installed. Private review artifacts are not committed.
- Backend 604 passed (8 subtests, 28 warnings); focused mapping and release
  tests 76 passed. Frontend 344 passed on rerun with 2 workers (first run had
  one timeout); build passed with existing chunk warning. Playwright 60 passed,
  4 skipped (live MySQL), covering the three desktop widths and smaller
  viewports using synthetic fixtures. Ruff full 619 pre-existing findings;
  changed/new helper checks and entire undefined-name check pass.
- Actual company format generation, live MySQL, digital signing, real
  disbursement and compliance/legal release remain unverified. Preflight
  reports the missing required company release and exits 2 as expected.
  No UAT/production or LMS deployment.
- Concurrent development UI update was retained. Integrated frontend rerun:
  348 unit tests passed, build passed. Focused browser regression on the
  integrated checkout: 21 passed, 4 failed (document category selection,
  preview close, supporting-document heading and fixed-signing visibility).
  These failures need follow-up; the earlier 60/4 browser result is for
  the previous UI baseline. No browser-complete claim on the new baseline.
