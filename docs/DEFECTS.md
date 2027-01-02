# Defect register

Reported means the scenario is recorded but has not been reproduced on a seeded browser. A passing helper test does not close a screen issue.

| ID | Severity | Reproduction | Status |
|---|---|---|---|
| T01 | High | Run the mock PDF stamp test on pypdf 7.4.0. A reader page cannot replace contents. | Reproduced, fixed. Documents 18/18. |
| T02 | High | Inspect the previous E2E launchers. Linux starts Docker, Windows setup rewrites local settings and neither removes its schemas. | Replaced with a local MySQL lifecycle. Tested migration, seed twice, launch and failure cleanup path. Windows unverified. |
| T03 | High | Run the architecture check. Insurance imports private LOS services and policy reconciliation was missing from public exports. | Reproduced and corrected. |
| T04 | High | Run required_field registry test with employer_name and no section list. Missing employer is omitted. | Reproduced and corrected for fields-only configs. |
| T05 | Medium | Start API, open OpenAPI schema. Duplicate list_cases operation ID warning. | Open, check duplicate route registration. |
| U01 | High | Run admin-menu-groups with fixtures. Main navigation, Masters, Governance or Settings unavailable or detached. | Admin fixture checks passed after normalising case lists and restoring headings. |
| U02 | High | DEMO_BM_HYD, open Leads, expand and collapse the menu and scroll case header at 1366, 1536, 1920. | Hyderabad BM login, lead and menu checked at all three widths. The collapsed return action now fits in the rail. |
| U03 | High | Run case-detail-shell and credit-analyst-cases. Case tabs and Credit Appraisal Memo not visible. | Fixture checks passed. Workflow screens now stay selected when they have no corresponding submenu. |
| U04 | High | Run application-stage, credit-stage, preops-workflow and post-sanction-workflow. Leads, Credit Allocation, Document Scrutiny and Sanction Decision clicks time out. | Fixture scenarios passed together in the final run. Sales and Pre-Ops tests now follow actual tabs and wait for consent and query state. Real handoffs remain unverified. |
| U05 | Medium | Trigger loading, network failure, disabled input and destructive action. Check retry, accessible stacking toasts, confirmation and inline reason. | Shared components tested for messages, retry, disabled reasons and confirmation. Full screen coverage unverified. |
| U06 | High | Open LD-BM-HYD-DEMO-001 after fresh migrations and seed. No effective PERSONAL_EMPLOYEE / STANDARD version caused a server error. | Guard preserved; live conversion passed with isolated, synthetic approved product/checklist. Manual business approval still required. |
| A01 | High | Upload twice on Documents, simulate server failure and retry. Check progress, reset and preserved input on error. | Fixed captured form and multipart body before await/busy; live checklist uploads and PSR upload/reset passed. Unit failure/retry tests passed; all legacy form failure paths unverified. |
| A02 | High | Save invalid borrower fields and a non-field error. Verify field focus, counts and no page jump. | Field mapping and toast implemented; helper tests passed. Every invalid field across all Application forms and server error paths not exercised in live browser. |
| A03 | High | Complete mandatory tabs with Bank Summary and Bureau pending. Compare sidebar, tabs and next step. | Live BM completed tabs, registry reported ready, Entry completed, Sales Submission moved to Pre-Ops and locked. Future-owner registry test passed. |
| A04 | High | PSR upload with missing rules, invalid type, >5 MB, incomplete set and three valid photos. | Live three-image upload with required types, GPS and timestamp passed after fixing two transport/validation defects. Negative format/size helper tests passed; every live negative variant unverified. |
| A05 | High | Choose a guarantor, edit that party, reopen nominee then choose Other. | Live linked co-applicant nominee autofill and save passed. Server sync implementation retained; live edit/remove/Other and agreement/insurance consumer integration unverified. |
| A06 | High | Raise linked query from each tab, respond, reopen and clear. Verify inbox, blocking and TAT. | Live clarification raise/respond and admin API clear/reopen/respond/clear passed; pending registry tests passed. All tab/assignee/linked document combinations and simultaneous operations unverified. |
| A07 | Medium | Compare active, paused, holiday and overdue cases with configured working time. | Live active/paused/completed stage clock checked; unit calendar and overlapping pause tests passed. Existing demo clocks and every approved policy/holiday combination unverified. |
| A08 | Medium | Navigate all Application tabs, edit, reload after autosave and compare persisted values, timestamp and clicks. | Live tab navigation persisted an autosaved borrower draft without explicit Save draft. One draft action removed (3 to 2 navigation/save clicks, based on prior form controls); full before/after timed benchmark unverified. |
| A09 | High | Return a Sanction case for Pre-Ops rework. Compare banner, Aadhaar acceptance, readiness and KYC access. | Reported contradictory status. Live transition unverified. |
| A10 | High | Create Hyderabad lead as admin, assign BM, open as BM and convert. | Live seeded Hyderabad BM lead conversion and Sales Submission passed. New admin-created lead assignment/reassignment and every cross-branch denial unverified. |

## Phase 2 Application workspace follow-up

| ID | Severity | Reproduction | Status |
|---|---|---|---|
| A11 | High | Convert an assigned Hyderabad BM lead, then reopen the same Application-stage case using its Application Register case URL. The legacy case shell only showed workflow steps, not the configured Application section tabs. | Fixed by routing linked Application-stage cases to the intake workspace using the server-confirmed intake ID. Unlinked legacy cases and later-stage routes remain unchanged. Isolated MySQL BM conversion, reopen, tab access and Sales Submission passed; existing Windows case data is unverified. |
| A12 | Medium | Open a product version with legacy string-only Application tab configuration. Informational and later-stage sections incorrectly report "Not configured". | Legacy known labels now receive their Phase 2 display metadata; explicit product tab objects and server readiness gates remain authoritative. Unit regression passed. |

## Phase 2 document checklist and stage rail follow-up

| ID | Severity | Reproduction | Status |
|---|---|---|---|
| A13 | High | Upload the same Aadhaar category repeatedly; the Documents tab remains pending without identifying which mandatory document is missing. | The checklist projects the exact Sales readiness rules and the approved product catalogue, deduplicates document categories with the shared normalizer, and displays missing labels, upload count and separate review state. Missing catalogue entries or limits explain the product admin action; no policy is bypassed. Canonical review decisions are read for linked intake documents. |
| A14 | High | Reopen an Application draft as BM, select Documents; the stage list is clipped and Application sections are duplicated in the global and case sidebars. | Dedicated coloured case workflow rail and one sticky Application section strip. No future-step write access is introduced. Real BM browser regression validates all eight stages at 1366, 1536 and 1920px widths. |
| A15 | High | An old Branch 1 URL or cached login selects a branch outside the employee's effective scope; the cases request returns 403 even though the Hyderabad Branch 5 requests work. | Branch choices use the same active/effective-date check as branch authorization and actual active-role assignments. Stale URLs are cleared and the workspace refreshes the authenticated branch list after a denial; it falls back only to an authorized active branch. No branch activation, date modification or role grant is performed. |

## Phase 2 document catalogue availability and upload layout

| ID | Severity | Reproduction | Resolution |
|---|---|---|---|
| A16 | High | Personal / Employee Loan requires seven categories but only Aadhaar is available in the upload dropdown. | Case detail exposes the mapped catalogue with a reason when a version is pending approval, inactive, not effective, missing upload limits, or not mapped. The dropdown lists missing mandatory types but disables unavailable entries; backend upload uses the same effective approved catalogue. The existing maker-checker workflow remains required. |
| A17 | Medium | The long document checklist pushes the upload form below the fold and checkbox inputs occupy oversized cells. | Upload form precedes checklist, compact section strip and checkbox layout, optional file preview and separate upload history. File type and size follow the selected approved document. |

| A18 | High | A manager opens Allocation on separate MySQL Identity and LOS databases: `/api/los/allocation/queue` returns 503 with MySQL 1146 (`identity_allocation_teams` looked up in LOS). | The LOS queue query selects only LOS-owned tables and aliases the correlated latest assignment. Team and effective stage/TAT configuration are obtained from Identity independently; team authorization stays in place. Regression opens the live Allocation screen for seeded managers and checks API access, filters, unique case IDs, and denial for non-managers. |

## Phase 2 organisation and allocation follow-up

| ID | Severity | Reproduction | Resolution |
|---|---|---|---|
| A19 | High | Employee directory does not show which branch a staff member belongs to or why a branch assignment is unavailable. | Branch and employee filters; explicit access status with branch/role/effective-date reasons; branch-scoped active BM reporting selector. |
| A20 | High | Editing an employee profile deletes additional branch assignments; branch transfers lack independent approval. | Profile changes retain existing mappings and reject direct role/branch substitution. Sales-role transfers require a reason and distinct administrator approval; original branch cases and team memberships must be resolved first. Other role transfers and future-dated scheduling are not implemented. |
| A21 | Medium | Employee Access and Allocation show numeric branch/user identifiers and unclear queue status. | Named selectors, permission labels, assignment and transfer audit, distinct queue tabs and counts, names and responsive filters. Global stage-to-team mapping behavior remains unchanged. |

## Phase 2 customer registration

| ID | Severity | Reproduction | Resolution |
|---|---|---|---|
| A22 | High | Convert an unconverted lead with incomplete personal/address information. It immediately creates a customer ID using mobile alone. | Conversion validates the submitted profile; drafts cannot create customer IDs. Customer identity matches require PAN, mobile, DOB and name; conflicting matches are blocked. A unique lead and PAN constraint protects retries and concurrent creation. |
| A23 | Medium | Lead data and borrower address are shown as flat fields, with no distinct onboarding completion or retained personal profile. | Grouped lead fields; personal and address sections with conditional spouse/sub-occupation, age and income derivation, PIN lookup and same-address copy. Customer ID and registered profile are displayed after submission; existing borrower readiness is retained. |

| A24 | High | Legacy `APP-DEMO-005` references `LAP/STANDARD`, for which no active, effective approved product exists; case detail and history returned 500. | The case GET exposes a read-only summary and actionable configuration message, history is independent of live product resolution, and policy-dependent legacy actions return 409. No automatic product migration or approval. |

| A25 | High | A document is approved globally but cannot be selected for a Personal / Employee Loan case. The master does not identify mapped products, and an approved product cannot be revised from the UI. | Product/version filter, effective assignment and upload status, edit via new product draft, mandatory-category mapping checks, duplicate rejection, maker-checker approval and refresh of the existing application. |

| A26 | High | Adding or replacing a document assignment unnecessarily creates a new product terms version and requires republishing charges. | Independent variant-level mapping revisions with maker-checker, mandatory and effective document validation, and active/pending/history views; approved legacy mappings are preserved until first independent approval. |

## Allocation pending-change JSON serialization

| ID | Severity | Reproduction | Status |
|---|---|---|---|
| AL-JSON | High | Edit an existing allocation team member with an effective_from SQL date; submit change to maker-checker. Audit pending-change insertion raises TypeError (date is not JSON serializable). | Fixed at the audit repository JSON boundary. Full pytest passed; real MySQL organisation-access regression passed including maker/checker separation. Existing Windows data and Hyderabad case assignment remain unverified. |

## Branch-aware allocation follow-up

| ID | Severity | Reproduction | Status |
|---|---|---|---|
| AL-SCOPE | High | Create two branch-specific teams for the same stage and filter the allocation queue by a branch. Previously the latest mapping won regardless of branch and the workload list was unfiltered. | Branch/region/global precedence, branch-scoped team/workload visibility and stage/branch-role candidate checks implemented. Unit tests and isolated MySQL branch filter passed. Live end-to-end case reassignment on existing data remains unverified. |
| AL-MULTI | High | Add one team employee covering two branches in different regions. | Exact branch multi-select, grouped by region, sends one maker-checker approval with atomic branch membership creation. Duplicate overlap rejects approval. UI unit and isolated MySQL approval regression passed. Branch roles still require their own approved grants. |

## Reference master optional dates

| ID | Severity | Reproduction | Resolution |
|---|---|---|---|
| MASTER-DATE | High | Save Cities, Pincodes or Reason Codes with blank effective dates. MySQL strict mode rejects empty string (1292). | Shared reference-master create/update validation converts optional blanks to NULL, rejects invalid or required missing dates and validates merged date ranges before SQL. The form sends null for blank dates. Live MySQL/API and browser regression passed. |
| MASTER-GET | Unverified | Reported cases and workflow-master GET 500 in browser console without a corresponding traceback. | Both endpoints returned 200 for all seeded branches in the isolated MySQL regression. Existing Windows data not accessed; a separate server traceback is required if reproduced. |

| AUTH-RESTORE | Medium | Reload with cached employee profile after cookie expiry; protected branch cases and workflow endpoints return 401 concurrently. | Validate cached session using the server session endpoint before mounting protected workspaces; clear stale cache and show sign-in notice on 401. Existing authorization and expiry remain unchanged. |

## Document workflow Part A — open acceptance gaps

| ID | Severity | Status / reproduction |
|---|---|---|
| DOC-A-01 | High | Open: new policy is not consumed by the existing execution workflow; approved policy is visible but current generation remains legacy until B/C. |
| DOC-A-02 | High | Open: actual Kotak form not tested. Implemented static text-field AcroForms only; checkboxes, radio fields, XFA, scripts, non-text controls rejected rather than silently misfilled. Telugu font appearance not verified against the real form. |
| DOC-A-03 | High | Open: per-party file metadata/filter, generated/signed status by policy document version, universal query inbox and cross-stage query/TAT gating are not implemented. Existing query responder/clear permissions are unchanged. |
| DOC-A-04 | Medium | Open: dictionary covers the standard UI keys, not all dynamically collected keys; real-case preview reports owner step but no direct Go to link from master. |
| DOC-A-05 | Medium | Open: live MySQL migration, real Windows browser and 1366/1536/1920 widths unverified; Playwright browser binary unavailable in execution environment. Global field-specific errors/toast and all legacy disabled controls not audited. |
| DOC-A-06 | Medium | Open: suggested Personal/Employee rules are idempotent read-time defaults, deliberately unapproved/unbound to legal templates; users select approved versions and save a draft before checker approval. |

## Document workflow Part B — remaining acceptance gaps

| ID | Severity | Status / reproduction |
|---|---|---|
| DOC-B-01 | High | Open: authenticated SignDesk status, per-signer resend, callback verification and executed PDF retrieval require vendor endpoint/payload documentation. UAT creation is not signing evidence; completion stays blocked. |
| DOC-B-02 | High | Open: insurance election data does not capture joint-life selection. Opt-in with a co-applicant fails closed until insured party data is captured. The resolver's explicit true/false cases were tested with synthetic data, not real insurance records. |
| DOC-B-03 | High | Open: no separate configurable KFS acceptance switch, mixed per-document signing methods or optional-document case selection. Current gate requires all applicable signing documents; incompatible manual/digital methods block execution. |
| DOC-B-04 | Medium | Open: owner ID retained for configured Sanction transition; real branch-role authority, allocation queue and notification delivery, full one-owner routing and party changes after issue are unverified. Part D covers full routing. |
| DOC-B-05 | Medium | Open: browser widths, field-level errors/toast and all legacy disabled controls not fully audited; real MySQL and SignDesk UAT not exercised. Part A remaining gaps persist; DOC-A-01 is addressed for new Sanction only, not Post-Ops or post-disbursement. |

## Document workflow Part C — open acceptance gaps

| ID | Severity | Status / reproduction |
|---|---|---|
| DOC-C-01 | High | Easebuzz module, live link/create, status retrieval, verified UMRN and authorization/signing details are absent from the current branch. Test adapter only; pending attempts cannot be reconciled or retried automatically. No new guessed endpoints or hashes. |
| DOC-C-02 | High | Post-Ops digital signing only MOCK. SignDesk live authenticated completion, resend and artifact retrieval remain DOC-B-01; no actual eStamp category or stamp provider assumed. Stamp/sign is sequenced in one test action, not an independent vendor screen. |
| DOC-C-03 | High | Case context has one co-applicant and guarantor section, not a multi-party list. Separate deed implemented for that supported guarantor; multiple guarantors and joint-life data remain open. Actual approved consolidated legal wording and Telugu PDF not tested. |
| DOC-C-04 | High | Configured regeneration/rework with already issued agreements deliberately blocks instead of overwriting signed history. Rework invalidation and one-owner QC return are Part D work. Legacy fallback without recorded independent approval cannot clear; needs supervised recovery, not automatic approval. |
| DOC-C-05 | Medium | Current master already has eNACH under Post-Ops. No live pre-approval mandate flag exists; no speculative migration added. Test mandate account reference is officer-entered, not verified bank-account selection. Fallback only in explicitly enabled test mode. |
| DOC-C-06 | Medium | Real Windows/MySQL, browser widths, universal field-level/toast and disabled-control audit remain unverified. Browser E2E could not launch. Part A/B remaining gaps persist. |

## Document workflow Part D — remaining acceptance gaps

| ID | Severity | Status / reproduction |
|---|---|---|
| DOC-D-01 | High | One-owner routing uses approved target team/branch access and capacity; an unavailable pinned owner is left unassigned. Manager resolution, full one-inbox navigation, actual MySQL allocation/outbox and concurrent requests remain unverified. |
| DOC-D-02 | High | Penny-drop and payout are test adapters only. Uncertain payouts stay blocked; real reconciliation, provider idempotency and independent checker policy configuration with real identities remain unverified. Existing cases with pre-Part-D QC evidence must repeat authorized QC; do not bypass. |
| DOC-D-03 | High | Post-disbursement output retries use approved mapping and stable event IDs. Event publication is at least once; external Accounts/LMS deduplication, actual boarding and UMRN are unverified. No live provider or legal document transport. |
| DOC-D-04 | High | Isolated API coverage starts at Sanction using synthetic data and simulated allocation. Full Credit-to-payout browser path across insurance, multiple guarantors, manual/digital and mandate failure variants is not verified. Existing Part A/B/C gaps persist. |
| DOC-D-05 | Medium | Browser executable unavailable; 1366/1536/1920 widths, universal field-level errors/toasts, all disabled reasons and real Windows data not verified. Rework preserves history but replacement agreement policy/approved document recovery still requires review. |

## A–D follow-up audit

| ID | Severity | Result |
|---|---|---|
| DOC-AUDIT-01 | High | Agreement readiness can surface a generic server failure on missing schema or product configuration. Recognized schema/configuration errors now block readiness/generation with safe instructions; the reported Windows error itself remains unverified without its traceback. |
| DOC-AUDIT-02 | High | Agreement Verification previously requested signature verification before the signing step. New verification confirms actual recorded Sanction acceptance, retaining configured checks and party/schedule checks. Historical evidence untouched. |
| DOC-AUDIT-03 | Medium | Opening another substep could highlight both it and the actual step; scoped checklist spacing was excessive. Active navigation and compact checklist corrected. |
| DOC-AUDIT-04 | Medium | Read-only document context invoked a schedule calculation that persisted policy decisions. Preview/readiness uses non-recording calculation; normal schedule decision recording remains unchanged. |
| DOC-AUDIT-05 | High | A–D are not complete: see the requirement-by-requirement audit. Prior descriptions of browser unavailability are historical; current runs are recorded in PROGRESS. Real Credit-to-payout, insurance/guarantor variants and live vendor execution remain open. |

## Consolidated configuration follow-up

| ID | Severity | Resolution / remaining limitation |
|---|---|---|
| DOC-CONFIG-01 | High | Removed the duplicate legacy execution editor from Product Masters; the compatibility component now delegates to the all-stage editor. Personal/Employee legacy mapping creation/approval and generic pack generation are blocked. Other products' legacy API compatibility remains; prior rows are readable. |
| DOC-CONFIG-02 | High | New Personal/Employee Post-Ops generation previously fell back to the old mapping for accepted legacy cases. Readiness and generation now use the approved product/sub-product/language workflow configuration. No rewrite of historic acceptance or signed artifacts. |
| DOC-CONFIG-03 | High | Incomplete or unsupported-stage configurations could be approved and later fail in execution. Approval now checks template phase and supported stage/verification and runs all required Personal/Employee stage resolvers in validation-only mode. A saved draft can expose the first approval blocker. Legal wording and actual multi-party evidence remain subject to review. |
| DOC-CONFIG-04 | Medium | All nine stages rendered in one editor with responsive signer checkboxes, explicit missing template counts, template code/version inventory and read-only legacy mapping references; stale Part B wording removed. |
| DOC-CONFIG-05 | High | Still open: generation for earlier stages, optional document selection, multiple guarantors/joint-life data, complete per-party document/Query/TAT UI, vendor signing and mandate status, real payout and end-to-end Credit-to-payout. The single-screen generated-document editor does not replace the upload checklist. Local uploaded legal formats and existing Windows case remain unverified. |

## A–D query and migration follow-up

| ID | Severity | Resolution / remaining limitation |
|---|---|---|
| DOC-QUERY-01 | High | Previously Sanction through Disbursal transitions did not check application queries. Transactional workflow gate and Post-Ops readiness now block until cleared. API regression covers an open query before agreement generation and a responded query before payout; browser fixture covers the follow-up link. Full query inbox, downstream TAT and MySQL concurrency remain unverified. |
| LOS-MIG-0042 | High | SQLite on Windows CI rejected direct ALTER COLUMN nullability before tests could reach the browser. SQLite batch alter preserves existing rows, index and foreign key, and retains the null-actor downgrade guard. Fourteen focused migration cases passed on SQLite 3.46.1; remote Windows CI is separate. |

## Same-owner and checker follow-up

| ID | Severity | Resolution / remaining limitation |
|---|---|---|
| DOC-OWNER-01 | High | The allocation queue could manually substitute a different employee on an already pinned case. Manual and bulk choices now honor the recorded operator, with a transactional recheck. Existing stage maps are not rewritten. |
| DOC-OWNER-02 | High | The old Branch 1 demo mapping made the Sanction officer ineligible for Post-Ops and Disbursal. New isolated Branch 1 demo mappings use a shared Workflow Officer level; the existing approved team/access configuration must be reviewed separately. |
| DOC-CHECKER-01 | High | Branch role and amount authority alone were insufficient: payout checker review now also requires an active member of the case's currently approved Disbursal team. Separate maker and checker and Super Admin restrictions are retained. |

## Party evidence and clarification follow-up

| ID | Severity | Resolution / remaining limitation |
|---|---|---|
| DOC-PARTY-01 | High | New uploads can be tagged to a saved borrower, co-applicant or guarantor and filtered in subsequent case views. Cross-case or ambiguous references are rejected and related-party evidence does not satisfy the primary checklist. Existing untagged evidence and signed artifacts are not relabelled. |
| DOC-QUERY-02 | High | Application Query now reads and writes real case queries; downstream actions use branch-scoped assignee and reviewer authority. The shared cross-case query inbox and dual-signer vendor verification remain open. |
| DOC-TAT-01 | High | Downstream case and task views account for open, responded and reopened clarification pauses and use working hours on resume. Exact historical windows unavailable before migration are not backfilled. Other allocation and Credit TAT clocks were not changed. |

## Confirmed ten-step workflow — Step 1 Alerts

| ID | Severity | Status |
|---|---|---|
| ALERT-01 | High | Shared API client bypasses for uploads and bulk downloads removed; action and HTTP outcome regression tests pass. Native browser links/embedded previews remain unverified/non-central. |
| ALERT-02 | High | Bottom-right auto-expiring errors and redundant admin toast renderers replaced with top-right existing provider and persistent errors. Blocking mutation dialog and safe request reference tested in jsdom. |
| ALERT-03 | High | Raw development exception message/traceback/path removed from error boundary and detail component. Sanitized metadata and production envelope tested. |
| ALERT-04 | Medium | Reused field mapping with fallback for matching named fields. Exhaustive per-field and per-screen checks (especially unnamed controls) remain open. |
| ALERT-05 | High | Browser launch failed because chromium executable is absent; installer ECONNRESET. MySQL cannot create Unix socket. Playwright 0 executed/21 launch failures; widths, actual login flows and every disabled-control explanation unverified. Run scripts/test.ps1 and scripts/e2e.ps1 locally; do not treat as complete release sign-off. |

## Latest specification — Step 2 outstanding defects

| ID | Status | Defect |
|---|---|---|
| S2-01 | Partial | Reference master editor/list no longer exposes version and technical effective dates; legacy columns/API preserved and calendar dates still govern TAT. |
| S2-02 | Open | Products, charges, policies, document/checklist/notification templates still have legacy approval/version flows. Need atomic direct writes, immutable historical revisions, migration and case snapshot regression before removing those controls. |
| S2-03 | Open | Teams, deviations, company profile, stamping rules need individual audit, migration, direct-edit and history tests. |
| S2-04 | Partial | Products landing list is names/search; the existing product editor is not yet converted to tabs. |
| S2-05 | Partial | Reference history has old/new values for new events only. Older missing snapshots cannot be reconstructed reliably. Full-list loading may need server-side filters/export for very large catalogs. |
| S2-06 | Unverified | Live MySQL, current master changes against existing frozen loan cases, Windows and all-screen visual layout. New history drawer and product list passed focused browser bounds checks at 1366/1536/1920 using a recovered Chromium executable. |
| S2-07 | Open | Full ruff check remains nonzero (632 findings versus 633 baseline); required F821/F401 subset passes. No blanket lint cleanup attempted. |

Step 3 remains untouched.

### Step 2 continuation

- S2-02 (partial): direct writes now exist for product terms and selected legacy mappings, charges, customer checklist, and supported policies. Current records are shown preferentially; histories and prior mapped IDs remain. Direct charge/checklist edits require explicit product remapping. Product policy keys without explicit validation and independent document mapping still use legacy review. Document/notification templates remain outstanding.
- S2-04 (partial): administrator product Terms/Charges/Documents/History tabs implemented. Focused browser checks detected overflowing sticky header/footer margins; corrected and rerun at 1366, 1536 and 1920 px.
- S2-03 remains open for teams, deviations, company profile and stamping rules. S2-06 remains open for live MySQL, frozen-case end-to-end, all-screen visual and Windows verification. S2-07 still has baseline full Ruff findings; the required undefined-name/import subset passes.
- Step 3 has not been started.

### Step 2 continuation — template masters

- S2-02 (partial): notification and PDF templates now have role-gated current saves and retained History. Notification deactivation is non-destructive; PDF template changes do not cascade into pinned product configurations or historical packs. Explicit remapping is still required, and legacy approval endpoints remain for compatibility. Independent document mapping and other outstanding master families are not removed.
- S2-03 remains open: team/allocation access-control semantics, deviation authority configuration, company profile and stamp-duty rule master. No fabricated company data or stamp duty categories/rates.
- S2-06 remains open: live MySQL, full frozen-case financial and signed-document regression, Windows, and every screen at all viewports. No UAT/production deployment. Step 3 not started.

### Step 2 continuation — deviation, company and stamp rules

- S2-03 (partial): deviation authority and global company profile are now supported by the existing current policy API. Stamping rules now have a current administrator editor and retained history; completed stamp requests are blocked from re-issue through the existing pack endpoint. No production rate or legal identity is assumed. Team metadata/routing master changes and independent mapping consolidation remain open.
- S2-06 remains open: live MySQL row-lock/concurrent initial stamp-rule creation, in-flight vendor stamping, all actual case snapshot and document combinations, Windows and all master screen viewport coverage. Company profile is not yet a document data source. Existing full Ruff baseline is not resolved.

### Step 2 continuation — team and customer mapping

- S2-02: current customer checklist can now be saved directly by authorized admins without changing terms; pending legacy mapping must still be decided independently. Separate PDF and customer checklist configuration screens remain until Step 3. Existing historical IDs are retained.
- S2-03: team name-only direct editor and audit History implemented; manager, scope, membership, team creation and stage routing continue to require maker-checker to protect access. Existing version/effective-date data is intentionally retained and current views select live records; no bulk conversion has been executed.
- S2-06 remains open for live MySQL/concurrency, Windows and complete frozen-case verification and all screens. Structured policy editing and blanket field-level/disabled-control UX across every legacy master are not complete. Full Ruff baseline remains 632 findings. No UAT/production deployment.

### Step 3 Documents master

Resolved in this increment: duplicate checklist/template/configuration menu entries, administrator
current document metadata and product scope, inactive state, category choices, party tagging
and per-party mandatory upload/verification checks. Existing checklist data is reused rather than
destructively consolidated. Legacy records with different product-specific settings retain their
existing runtime behavior until an administrator explicitly saves a current master record;
legacy APIs and execution rules are retained for historical cases. Post-Sanction master catalogue
is display-only pending Step 6 execution redesign, not evidence of signing completion.
Unverified: live MySQL migration and browser tests, historical production-like datasets, actual
vendor signing and payout. Full Ruff reports 630 existing style findings; configured F821/F401
gate passed. Step 4 has not started.

### Step 4 Numbers

- Fixed separate customer-creation paths, post-commit LAN issuance, missing customer link,
  unsafe expiry of already-paid cases, and final-approval button wording; SQLite tests cover
  concurrent allocation, identity conflict, rollback, immutable backfill and lapse versus payout.
- Open: live MySQL migration/concurrency and end-to-end approval/party save, legacy split customer
  records requiring authorized reconciliation, customer contact alias/history and historic
  unnumbered parties (assigned when subsequently completed); no bulk automatic merge/backfill.
  Customer creation and LOS conversion are separate service databases; if LOS creation fails,
  the reserved customer identity remains for safe reuse rather than deleting it. No distributed
  transaction or durable post-commit event outbox is added in Step 4.
- Lapse is assessed on post-sanction access, not a background sweep. Actual insurance rendering,
  LMS ingestion, Windows runs and exhaustive field-level UI/API and all-screen tests are unverified.
  Full Ruff remains non-green (632 findings); configured gate passes.

### Step 5 — Correction workflow

- Fixed direct edits through the canonical section API outside authorized stages, missing
  correction reasons in the canonical/linked-intake paths, reuse of stale current execution
  evidence, missing correction routing and the missing shared data navigation.
- Open: dedicated historic fee-change maker-checker workflow is retained; it is not yet
  unified with Step 5's Credit reappraisal gate. Do not use it as an alternative to Credit
  reapproval for locked terms. Standalone unlinked intake and other specialized write paths
  are not exhaustively audited; full per-field and per-endpoint UI/API coverage is incomplete.
- Open: later-stage party editing supports existing rows; add/remove and all intake-specific
  controls need further UI coverage. Configuration key is enforced in code, not exposed in
  a dedicated master editor. Changes to a case borrower snapshot do not silently rewrite the
  shared customer identity master. Unknown/custom field groups require classification.
- Unverified: MySQL migration/locking on existing Windows data, full Credit reapproval to
  payout after correction, actual provider mandate/signing cancellation and reconciliation,
  historical cases outside tested fixtures, all-screen layout and disabled-control checks.
  Full Ruff remains non-green (599 findings); configured gate passes. No UAT/production deploy.

### Step 6 — Agreement and insurance

- Fixed missing page count/attestation on Sanction manual uploads and manual completion
  after all required attested copies. Existing permission, manifest, maker-checker,
  fee and query gates are retained.
- Added fixed agreement/insurance composition and read-only readiness checks; not yet
  wired as executable issuance. The supplied filled/signed agreement and static insurance
  examples cannot be reused as blank templates. Need approved editable/blank legal content
  (and original fillable Kotak form or insurer approval of the HTML replica); no sample
  customer values or signed assets committed.
- Unverified/pending: faithful conversion of all 72/4 pages, complete dynamic schedule,
  company and party field mapping, full per-party signing and stamp-rule execution for
  the consolidated pack, optional separate KFS persisted setting, downstream Post-Ops
  removal of duplicate signing and same-owner QC/disbursal setting, insurer/vendor
  reconciliation, actual MySQL and Windows end-to-end. Legacy execution remains active
  until its safe replacement is ready. No production transport or deployment.

### Step 6: Kotak original form
- Fixed: text-only form validator rejected this blank original (checkboxes, radios,
  blank signatures); repeated widget appearances could collide and ZapfDingbats
  checkmarks could be invisible in rendered PDFs. Standalone PDF retains source
  catalog and uses unique appearance resources and portable tick ink.
- Open: original edition gender radio widget positions do not match printed boxes.
  Block automatic mapping for those fields and consent/declaration fields on the
  verified source. Request corrected insurer PDF; do not change the legal layout.
- Open: policyholder/policy number, product/plan/payment/cover selection, units,
  member/nominee dates and bank details, joint-life coverage and intermediary
  fields require business-approved mapping. No issue-ready template is registered.
  Final consolidated Agreement generation/execution, insurer acceptance, live
  SignDesk and full handoff remain unverified. No Step 7 change.

### Step 6: consolidated review rendering
- Closed: fixed pack readiness could report inactive approved content ready or
  skip form-structure validation; review copy could not be rendered at all.
- Closed: authorized owner can now preview each applicable PDF from the same
  readiness path; no document/signing/status mutations from preview.
- Open: legal section source and actual case preview are not approved/verified;
  fixed pack issuance, signers, stamp policy and Post-Ops handoff are not yet
  switched to the consolidated flow. Existing legacy paths are unchanged.

### Step 6 — PL Word source intake

- Closed: editable source conversion lacked source-hash-bound occurrence references
  and treated repeated blank marks as ambiguous. Local review tool now inventories
  each occurrence and allows explicit per-occurrence data-key binding. Merged Word
  table cells are preserved for review; invalid vertical merges fail rather than
  silently discarding text. Source review markers are rejected by official approval,
  direct-save, readiness and PDF rendering gates.
- Open: actual blank LD-14, choice between the two declarations, final legal
  approval, full dynamic mapping, conditional clauses, full-tenor KFS rows, exact
  72-page pagination, original headers/footers, signature placement and Telugu
  remain unverified. Current local conversion is an approximate review output,
  not a customer-facing template or approved replica. Real case execution, live
  SignDesk and automatic consolidated handoff remain pending; no deployment.

### Step 6: consolidated signing readiness increment

- Fixed: preview readiness previously did not list actual individual signers,
  or distinguish missing authorized company name, legacy party references,
  joint-life insurance selection and missing approved agreement stamp rule.
- Fixed: agreement/KFS review PDF bytes now explicitly say review-only on each
  page, not just in the filename. Original insurer forms are not modified.
- Fixed: explicit wrong source-document ID on a signed copy is rejected by the
  existing manual acceptance gate (old data without this ID retains hash binding).
- Fixed: discard a pending consolidated readiness result after switching the
  case/language/settings.
- Open: final approved LD-14 blank source, business confirmation of unresolved
  fields and insurance insured-party selection; actual consolidated issue,
  signing and transfer into Post-Ops remain disabled; do not bypass approvals
  or use review PDFs as evidence.
- Open: full live MySQL/Windows and live SignDesk test; no UAT/prod deployment.

### Step 6: consolidated manual execution increment

- Fixed in code and synthetic API tests: approved consolidated source can be
  issued separately from a review-only preview, reviewed and manually signed;
  the final upload advances to Post-Ops mandate without producing a second
  agreement. Source hashes, case revision, insurance election, review history,
  signer attestations and applicable physical stamp references remain binding.
- Fixed: earlier issue requires a reason for replacement; exact unchanged
  issue requests are idempotent. Existing originals and copies are retained.
- Fixed: consolidated acceptance and clearance cannot use legacy alternate
  signing/generation routes or omit required uploaded evidence.
- Open: actual legal LD-14 and confirmed field mappings, exact layout,
  Telugu, joint-life insured party, insurer consent/submission and live SignDesk
  operations are unverified. Digital consolidated signing intentionally blocked.
- Open: end-to-end consolidated QC document rework needs a safe correction and
  new-signature lifecycle. Current QC rejection explains the required correction
  instead of replacing already signed documents. Actual MySQL and Windows
  workflow, real physical signatures/stamp evidence and final compliance signoff
  are unverified. No UAT or production deployment.

### Step 7: eNACH status lifecycle

- Fixed: registering a MOCK mandate previously returned the configured terminal
  state immediately. Registration now persists PENDING; reconciliation on the
  same reference records status and advances only on SUCCESS. Pending attempts
  cannot be retried, while failed attempts retain their history.
- Fixed: KYC verified bank name and masked last four are reused; mismatch blocks
  registration. Term/schedule changes block refresh and clearance rather than
  silently accepting old evidence. UI explains disabled actions and shows a
  timeline. The independently approved fallback route is retained.
- Open: the live vendor contract is unverified. The official Easebuzz home page
  linked to a retired eNACH URL (404); Autocollect overview loaded but its Mandate
  APIs page timed out. Earlier user-supplied Postman scripts include legacy
  access-key/retrieve hash order but no newer seamless authorization link script
  or sample response. Need the exact newer contract, including bank codes,
  status/UMRN and callback verification. No real customer link, provider call
  or debit is enabled. Actual full bank data collection remains unverified;
  current KYC stores only bank name and last four. No UAT/production deployment.

## Step 8 — shared workspace design increment

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-01 | Medium | Open a case at 1366 px with customer number, product, loan amount and current stage: fixed summary cells may ellipsize important values, and inspecting previous steps makes the actual current step less obvious. | Shared summary wraps values; distinct current/inspected workflow indicator in both intake and canonical case shells. Fixture desktop checks added; live existing cases unverified. |
| UI8-02 | High | Open a verification checklist, including Disbursal Bank Verification; the legacy navigation `workflow-step` CSS also styles the checklist panel, giving it a clipped arrow and incorrect flex layout. | Reproduced in fixture screenshot; separated panel class from legacy navigation styling. Browser checks require grid and no clip-path. |
| UI8-03 | Medium | Open Credit Allocation without choosing an analyst, or Pre-Sanction without a condition and remarks; disabled controls lack a clear inline explanation. | Current predicates unchanged; explanatory notices added and fixture tests cover missing selection/conditions. Other disabled actions remain to be audited. |
| UI8-04 | Medium | Run CI binary-download test in an environment where Response and global Blob use different constructors. | Existing GitHub CI failure observed before Step 8; updated test to verify bytes/size/media type rather than constructor identity, without altering production API client. Windows CI rerun pending. |
| UI8-05 | Medium | Audit every screen/drawer, action reason, focus order, mobile layout and seeded live workflow at all required desktop widths. | Open: representative fixture case screens covered; exhaustive live screen and accessibility review not complete. |

### Step 8 — action feedback and master drawer increment

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-06 | Medium | Inspect gated CAM, Credit Approval, Application, Pre-Ops, Sanction, Post-Ops, QC and Disbursal actions without the required inputs/permission. The disabled button alone does not tell the operator what to do. | Added accessible inline reasons to audited controls without changing existing predicates. Tests exercise a blocked QC action and pinned eNACH owner. Other controls remain to be audited. |
| UI8-07 | High | Edit a generic master record and close it using the footer rather than the header; unsaved changes can be discarded without the existing warning. | Footer now delegates to the drawer's existing dirty-confirmation handler. |
| UI8-08 | Medium | Open a shared master drawer or confirmation and navigate by keyboard. Focus may leave the modal; Escape and returning focus to the opener are inconsistent. | Added modal focus management, initial safe control, keyboard containment and restoration. Shared component tests and browser coverage added. Bespoke dialogs remain open for review. |

### Step 8 — bespoke master dialog increment

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-09 | Medium | Open Product, Charge, Document, Policy, Template editor/history or Branch preview and navigate by keyboard; focus can move into the workspace behind the dialog. | Reused shared modal focus scope and initial Close control, Escape and opener restoration. Removed Product's separate window Escape handler. |
| UI8-10 | High | An API blocking alert opens over a custom modal: custom focus enforcement or Escape may interfere with the native alert and underlying editor. | Custom scope yields while a native dialog is open; native confirmation explicitly starts on Cancel and restores prior focus. Added regression tests for alert Escape and editor retention. |
| UI8-11 | Medium | Missing document party, mapping readiness, template permission/approval or policy change reason leaves disabled master action without a readable explanation. | Added accessible descriptions to audited controls without changing predicates; other controls remain under review. |
| UI8-12 | Medium | Open a custom dialog on a narrow or short viewport, especially with long policy/template values. | Bounded dialog height/width within backdrop padding and allowed wrapping. Representative narrow document editor fixture coverage added; broader device and live data review remains open. |

### Step 8 — master draft protection increment

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-13 | High | Edit a bespoke master, product mapping, stamping rule or team name and close the editor with Close/Escape or its supported backdrop. | Shared draft comparison and discard confirmation for audited editors; generic drawer retains its existing dirty guard. Product variant/local master switches guarded. |
| UI8-14 | Medium | Attempt to close an audited master while its save/action is pending, or leave/reload the browser with a dirty editor. | Busy close blocked and browser beforeunload registered only for open dirty/busy editors; native browser behavior applies. |
| UI8-15 | Medium | Revert a numeric field or a document party/product selection to its original value. | Normalize product/charge numeric field values and compare document/mapping sets in stable order. Other un-audited field representations and global SPA navigation remain open. |

### Step 8 — workspace navigation and inline master drafts

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-16 | High | Edit an audited master then use shell navigation/search, branch selection or explicit sign-out to leave without saving. | Workspace-scoped registration checks dirty and pending editors; one confirmation, cancellation keeps the editor and mobile navigation, busy departure is blocked. Browser history, forced session/branch changes and unaudited inline forms are outside this guard. |
| UI8-17 | High | Edit Loan number formats, switch product or refresh; the value can be overwritten and the change reason can carry to another product. | Compare the loaded product values and reason, guard product switching/refresh/review and reset from the chosen product only after confirmation or an acknowledged save. Pending load/write disables competing controls. |
| UI8-18 | High | Edit the Workflow master or type an unadded custom menu and leave through the shell or review a pending revision. | Track configuration and unadded menu text; protect departure/review, retain across in-editor tabs, mark acknowledged draft clean and prevent editing while save/review is pending. |

### Step 8 — access and screening inline drafts

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-19 | High | Fill the transfer reason and destination; cancel, choose a different employee transfer, change Staff branch or leave via the shell. | Protect transfer replacement/cancel and both inline drafts on branch/shell departure; separate grant selections remain on transfer-only discard; pending access changes block departure. |
| UI8-20 | Medium | Submit role grant or transfer; inputs remain editable while the request is pending and a sent grant selection persists. | Disable competing inputs/actions with readable busy reason, retain failed values and clear the acknowledged grant selection. Maker-checker behavior unchanged. |
| UI8-21 | High | Type a Negative List manual entry, navigate away, or edit the fields while add/upload/removal is pending. | Register authorized draft locally, guard departure and pending actions, clear acknowledged add, retain failure and independent upload/removal draft; no raw identifier persistence. |
| UI8-22 | Medium | In a focused Chromium run, pointer activation of the low-in-sidebar Negative List item did not navigate after expanding Masters; keyboard Enter activation succeeded on the rerun. | Open: confirm pointer scrolling/activation on Windows and actual browser; this increment uses accessible keyboard navigation rather than claiming pointer fix. Root cause unconfirmed. |

### Step 8 — shared accordion navigation

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-23 | Medium | Use Up/Down with a disabled or locked navigation button between enabled controls. Focus cannot move past the disabled button. | Arrow traversal skips disabled/locked controls while preserving existing disabled explanation and permission checks. |
| UI8-24 | Medium | In collapsed rail use Right Arrow, then Down/Left/Escape from the flyout. Child focus is omitted and Left does not dismiss the flyout. | Focus first enabled child after render, traverse visible enabled children, close and restore parent focus on Left/Escape; pointer outside still closes without focus theft. |
| UI8-25 | Medium | Open a collapsed flyout, expand the rail and collapse it again. Earlier flyout reappears. | Clear stale flyout on expanded layout transition. |
| UI8-26 | Medium | Open the long Masters flyout at 1366x768; its outer panel extends beyond the viewport and the right focus outline is clipped. | Bound the flyout top and max height to the available viewport, keep independent scrolling, and inset focus ring inside the child button. |
| UI8-22 (recheck) | Medium | Full parallel fixture run reproduced low Masters item failing viewport check after expansion/scroll; standalone runs passed. | Removed animated grid-track height change so scroll geometry settles immediately; retain opacity transition and repeat pointer regression. Real Windows verification pending. |

### Step 8 — mobile workspace navigation

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-27 | High | At mobile width, inspect or Tab through the closed offscreen navigation; opening does not contain keyboard focus or isolate the workspace. | Closed drawer inert/hidden; open drawer is a labelled modal using shared modal focus, inert header/workspace, safe Escape/backdrop and opener restoration. |
| UI8-28 | Medium | Save desktop collapsed rail preference, resize to mobile and open menu, then resize back while open. Desktop grid/rail rules can affect mobile; drawer state can remain stale. | Separate viewport-aware drawer state from persisted desktop preference; full-width workspace, labelled mobile rows, close on desktop resize. |
| UI8-29 | High | Expand long Masters list in 390x844 mobile drawer and scroll to Negative List. Observed drawer/scroll area extends beyond viewport (1046px total drawer height), so lower item cannot be clicked. | Bound drawer height to viewport minus ribbon and its flex scroll list, ensure full-width child buttons. |

### Step 8 — mobile ribbon and workspace search

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-30 | High | At 390/680px, the ribbon search input is hidden and its icon is not actionable; the branch selector is also hidden outside case context. | Replace icon with labelled modal trigger; provide existing scoped search and permitted branch choices, with draft guards and focus isolation. |
| UI8-31 | High | Submit global search from an open case; the case query parameter remains, so case rendering takes precedence over register. Prior dashboard filters can also hide global matches. | Clear case/lead URL context and register filters on accepted search; preserve branch and authorization, reload register when case context changes. |
| UI8-32 | Medium | Mobile employee profile hides its visible name while avatar is aria-hidden. | Add accessible employee profile name to the summary control. |

Full mobile case-stage layout and real device/Windows verification remain open.

### Step 8 — responsive case workflow navigation

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-33 | High | Open a case at 390px; the desktop 44px tracker rule overrides the narrow layout. The tracker measured 8px usable width, clipping nodes and preventing pointer activation. | Full-width named stage grid at up to 1024px; contained in-flow step list, retained disabled reasons and keyboard focus. |
| UI8-34 | Medium | At narrow widths the expanded panel is unavailable and the tracker omits Application history; Escape from a step can lose focus. | Provide existing history action in narrow tracker, restore focus on close/selection and dismiss stale step lists on viewport mode changes. |
| UI8-35 | Medium | At 390px, positional summary hiding removes sourcing and product values, or different fields when customer number is present. | Responsive two-column summary with all existing fields and wrapping stage/status values. |

Individual mobile stage-form and document-preview audit, physical-device and
Windows/MySQL verification remain open.

### Step 8 — responsive document review and stage forms

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-36 | High | Open case documents at 390px: 348px workspace uses 180px checklist and only 160px preview; long names truncate and the visible resize control cannot resize at the narrow breakpoint. | Phone layout stacks the scrollable checklist and full-width preview, wraps names, exposes pressed selection, and hides the inapplicable splitter through 1024px. |
| UI8-37 | High | Pre-Ops scrutiny with a long synthetic filename at 390px: page scroll width 430px, filename/rejection/remarks overflow. | Constrain verification grid and allow mobile filename, rejection controls and toolbar wrapping; checked zoom and rotation. |
| UI8-38 | High | Resize a narrow case to 1920px while reviewing documents: collapsed outer case rail extends outside its grid column, overlapping the checklist; preview grid can also clip the image. | Constrain the outer rail to its existing 44px column and preview grid tracks to the pane. Repeated document selections after resizing pass. |

Native PDF display and actual device/Windows/MySQL acceptance remain open.

### Step 8 — Sanction acceptance disabled controls and role explanations

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-39 | Medium | As an authorized Sanction user, open manual Customer Acceptance before attesting each original, or after expiry/before review. Disabled upload lacks a linked accessible explanation; prior generic text cannot identify stamp-reference or expiry blockers. | Fixed with per-document accessible visible reason, removed when enabled; original hash, attestation, expiry, review, policy and stamp gates unchanged. |
| UI8-40 | Medium | Open acceptance without signed copies or without verifying uploaded copies; the final disabled action does not specify the next required evidence. | Shared guarded action reports applicable prerequisite; positive hash-bound submission remains covered. |
| UI8-41 | Medium | Assigned Sanction employee without acceptance permission sees a generic branch-role reason. | Explicit permission denial distinguished from owner mismatch; acceptance controls remain absent in both. |

Other Sanction issuance/digital start actions and remaining substep/role
combinations, real device and Windows/MySQL checks remain open.

### Step 8 — Sanction issuance, provider start, owner and terminal state

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-42 | Medium | Open Sanction Order + KFS with missing external PDFs, approval reference/confirmation, backup or re-issue reason, or a ready review pack with signing blockers. Disabled issue/import/restore actions lack linked accessible explanations. | Shared guarded actions with prerequisite-specific reasons, retaining request and evidence checks. |
| UI8-43 | Medium | Open the digital acceptance screen with missing UAT configuration, unselected stamp state, unconfirmed test data or existing provider activity. Start and state selector lack linked accessible reasons. | Current blocker is linked; state lock, ready state and confirmation remain governed by existing provider-start predicates. |
| UI8-44 | High | A Sanction user with acceptance permission but a different pinned or legacy assigned owner can see Order + KFS write actions that the backend will reject. | UI mirrors existing owner guard (including assignee fallback); read-only PDF preview remains available. |
| UI8-45 | High | Consolidated readiness returns ready although a provider execution already exists; final issue is enabled but the server rejects it. | Disable final issuance with provider-execution reason; review-only preview unchanged. |
| UI8-46 | Medium | Lapsed/Expired case may still show post-sanction write controls despite the backend terminal-state guard. | Add both terminal statuses to the UI read-only condition. |

Real vendor authentication, legal content, provider reconciliation, Windows/
MySQL and remaining stage/role/substep acceptance remain open.

### Step 8 — Post-Ops signing and clearance

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-47 | Medium | Refresh agreement document readiness repeatedly while the check is pending or open the generation step read-only. Generation reason does not reference the server's specific readiness blocker. | Refresh blocked while pending, stale results ignored by effect cleanup, non-actionable/consolidated views do not request readiness; server blocker linked to generate control. |
| UI8-48 | High | Select a file and confirm signers/stamp in manual configured agreement signing; switch to MOCK and return to manual. Old confirmations/file remain in UI state. | Clear current document's file and signer/stamp/MOCK confirmations on signing-method change; legacy signing also clears file and confirmations. Saved signed evidence remains unchanged. |
| UI8-49 | Medium | Before selecting a legacy signed PDF, or before confirming configured signers/stamp/MOCK evidence, control is disabled without a linked specific reason. | Accessible per-control prerequisite messages, retaining signing-method and evidence predicates. |
| UI8-50 | High | A superseded pre-disbursal condition is listed as pending and prevents clearance despite the server excluding it. | Active clearance count/list and readiness exclude superseded as well as satisfied, matching server. History retained. |
| UI8-51 | Medium | Assigned Post-Ops user sees completion action for a condition owned by another role, which the server would reject. | Non-owner or non-open condition completion disabled with explicit reason; server authority unchanged. |

Actual provider integration, real Windows/MySQL and full end-to-end acceptance
remain open.

### Step 8 — QC checklist and approval

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-52 | High | In QC Checklist, leave required checks unchecked and submit without an explicit rework target/reason, or submit as the pinned workflow owner, before clearance or with blocking queries. Control is enabled although the backend rejects the request. | Clear prerequisites and accessible reasons; explicit selection and remarks; all-confirmed pass omits rework target/reason. Existing server policy unchanged. |
| UI8-53 | High | Select agreement rework for a consolidated Sanction-signed pack, or pre-mandate/eNACH rework after a successful live mandate. UI offers a target the backend rejects. | Disabled unsupported targets, visible existing restrictions; permitted clearance target remains selectable. No integration calls or evidence deletion. |
| UI8-54 | Medium | Inspect QC Rework or a completed/read-only checklist. Screen has no recorded outcome/checklist/return reason. | Read-only saved QC result panel; correction remains in returned workflow step. |
| UI8-55 | High | QC Approval control can be offered on non-passed or legacy missing-hash checklist, or with open queries; remarks gate previously accepted one character. | Show saved evidence and applicable prerequisite; require passed/hash, query clearance, independent checker and two-character remarks. Backend still validates hash equality and access. |

Current same-owner checklist prohibition is retained; any future audited
same-owner configuration change requires a separately authorized policy
decision. Real Windows/MySQL, genuine QC rework with provider evidence and
full end-to-end acceptance remain open.

### Step 8 — Disbursal screen validation

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-56 | High | Verified beneficiary/account/IFSC appear prefilled at request, but button and payload depend only on empty form values; changing values would be rejected by server. | Locked verified values used consistently for UI and payload, read-only account references masked outside actionable views. |
| UI8-57 | High | Payment mode list flattens all policy bands, including modes not allowed for net amount; missing matching band, independent QC, blocked queries or uncertain payout lack request-specific gate. | Exact first-band comparison and appropriate accessible prerequisite, backend authority and calendar unchanged. |
| UI8-58 | Medium | Bank Verification Save enabled with Verified choice but incomplete fields, or invalid override selection. | Optional domain validation in shared checklist, known configuration/QC/query and input/override gates; real bank result and bank mode still checked server-side. |
| UI8-59 | High | Disbursement approval allows empty comment/default text or mismatched verified evidence; rejection reason not checked against active list. | Explicit comment and active reason, existing independent authority and net/bank/QC/query gates. |
| UI8-60 | High | Payout action can be offered without approved request/binding or with missing remarks. | Mirror visible approval, request key, QC, net/bank and query prerequisites; no additional payout on successful/uncertain state, separate output retry retained. |

Actual repayment calendar, amount authority, server hash matching, provider/
bank outcome, Windows/MySQL and genuine end-to-end payout remain server/live
acceptance work; no policy changes.

### Step 8 — Credit and Pre-Sanction screen audit

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-61 | High | Rerender Credit workspace for another application while the second case is loading. The old case's details and editable remarks can remain visible. | Case-keyed workspace; old draft/evidence is not rendered into the replacement application. Regression verifies loading and fresh remarks. |
| UI8-62 | Medium | Credit Recommendation allows one-character or whitespace remarks and rejection uses an unvalidated native prompt. | Linked reasons, trimmed valid remarks, configured active rejection reason selector; existing server routing and authority unchanged. |
| UI8-63 | Medium | A Credit deviation decision/reopen is disabled without a linked reason; a non-approved status outside the enumerated statuses could appear complete. | Linked reasons, comment length/active reason checks, non-approved current deviation status remains a blocker. |
| UI8-64 | High | In Pre-Sanction, add a blank condition and enter review remarks; submission is enabled despite missing description/owner/due stage. Template inputs appear editable even though the server uses Masters values. | Validate condition fields and remarks before submission; fixed template fields read-only, remove unsaved condition, linked blocker. |
| UI8-65 | Medium | Super Admin without matching Pre-Sanction role sees write controls or a non-current Conditions Review has no informative read-only body. | Use server-reported case roles; matching role gate and read-only recorded conditions. |

Remaining acceptance: every disabled control and role/product permutation,
real devices, Windows/MySQL, genuine provider evidence and actual lead-to-
payout chain. Current full Ruff baseline is not clean.

### Step 8 — Credit Approval error recovery and Sales Submission

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| UI8-66 | High | Approval remarks entered; delegate options or delegation save fails. Generic Retry invokes the last final-approval decision even though the failure concerned delegation. | Distinguish error types; no write retry from delegation; a failed decision can only refresh case state before a deliberate new action. |
| UI8-67 | High | After a successful approval response, delayed refreshed case data still exposes the same pending-level decision. | Mark the submitted level blocked until the active level changes; reset drafts on level change. Server transaction and LAN idempotency unchanged. |
| UI8-68 | Medium | One-character remarks, fractional/zero validity or missing active rejection reason can reach approval endpoint; invalid delegation dates/options can reach delegation endpoint. | Existing input bounds and active-option checks with linked reasons; original policy and server authorization retained. |
| UI8-69 | Medium | Global Credit role is present but effective case role is absent, or a stale current approval exists on a terminal/non-current step. | Use case role when provided, require active pending step and read-only state; do not show editable decision fields to denied roles. |
| UI8-70 | Medium | Legacy Application case-shell Sales Submission disabled by incomplete/unavailable readiness without a linked reason. | Shared accessible guard describes server readiness blocker; no change to submission rules. |

Remaining: exhaustive controls and role/product combinations (including
configured live delegated authority), Windows/MySQL and real devices,
vendor/legal evidence, and actual end-to-end acceptance. No blanket claim
of all screen accessibility or production readiness.

### Step 9 — login presentation, accessibility and feedback

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| LOGIN9-01 | Medium | Login has a minimal inherited layout and lacks a dedicated responsive brand treatment. | Dedicated responsive login view and stylesheet; original company logo retained; five-width Chromium layout and visual review. |
| LOGIN9-02 | Medium | Employee cannot toggle password visibility or detect Caps Lock from the login screen. | Keyboard-operable password reveal, mask on submit, linked Caps Lock status; password autocomplete preserved. |
| LOGIN9-03 | Medium | Repeated submissions during a sign-in request can start another action before the busy UI settles. | Synchronous form-side in-flight guard plus existing busy state; regression verifies one request. |
| LOGIN9-04 | Medium | Failed sign-in uses shared feedback but leaves no persistent inline explanation after toast/modal closure. | Safe inline error notice alongside existing shared feedback and named field errors; session restore/expiry unchanged. |
| LOGIN9-05 | Medium | Session restoration and sign-in loading have limited presentation; animated additions must respect reduced motion. | Dedicated restoration and submit state; no credential controls during restoration, CSS reduced-motion rule, static textual feedback. |

Live Windows/MySQL login across configured roles and physical devices,
actual assistive-technology testing, full workflow acceptance, prior
provider/legal issues and 600 existing Ruff findings remain open.

### Step 10 — E2E isolation and payout regression increment

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-01 | High | Local E2E inherits provider mode/credentials, remote storage configuration and legacy document root from the existing environment; subprocess dotenv imports can restore stripped keys. | Isolated child environment, explicit MOCK, fresh secrets, temporary document roots and disabled child dotenv/AWS metadata; automated configuration and child propagation tests passed. Actual MySQL execution pending. |
| E2E10-02 | Medium | Live Playwright tests share mutable seeded master data with parallel workers. | Serial live suite; fixture-only parallelism retained. MySQL execution pending. |
| E2E10-03 | High | Existing API workflow regression did not demonstrate uncertain payout replay (PENDING/TIMEOUT). | Added actual-route SQLite/MOCK regression: no second adapter call, no replacement request, no outputs/UTR, no success event, original key and reconciliation status retained. No payout behavior change. |
| E2E10-04 | Medium | Duplicate identical legacy case-list route/helper definitions register the same endpoint twice. | Removed redundant definitions; test asserts exactly one route registration. |
| E2E10-05 | Low | Duplicate PAN-number registry key silently overwrites the earlier mapping. | Removed shadowed key; tested unchanged effective metadata for both PAN field names. |

Open: actual MySQL migration/seed and browser workflow from lead through
payout, full insurance/guarantor and document/signing variant matrix,
Windows/manual role and device accessibility checks, approved LD-14 and
Kotak forms/mappings, actual SignDesk/Easebuzz provider documentation and
authorized test verification. Full backend Ruff has 597 findings
(previously 600); no broad automatic lint rewrite.

### Step 10 — automated real-MySQL coverage gate

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-06 | High | Existing GitHub Actions checks pass without executing the isolated MySQL migration/seed/browser lifecycle; actual MySQL tests require a separate local run. | Added a separate ephemeral MySQL 8.4 CI service and Chromium job invoking the existing isolated runner, with no repository secrets. YAML/configuration validation passed; actual hosted MySQL job result pending at commit time. |

Full lead-to-payout coverage, Windows/MySQL, legal/provider approval and
actual provider sandbox evidence remain open independently of CI.

### Step 10 — first hosted MySQL run and document control visibility

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-06 | High | Hosted CI did not previously execute real MySQL migrations, seed and browser tests. | First hosted run 52929794367 used MySQL 8.4 successfully for all ten migration configurations; first seed created 221 records, second created 0. Browser suite 68 passed / 1 failed, no skipped tests. Windows checks passed. Full hosted job not green. |
| E2E10-07 | Medium | Hyderabad BM live case after catalogue refresh and resizing with expanded navigation: document selector viewport ratio 0; test assumed a fixed scroll position. In addition, the checklist selection handler writes an empty field-error entry that the general error-focus effect treats as an error, taking focus away from the file input. | Scoped upload form ref, centered explicit checklist-action scroll, file focus without additional scroll, and focus only on nonempty validation errors. Both fixture and live tests exercise the real checklist action and assert viewport visibility, keyboard focus and actionability at three desktop widths. Hosted rerun pending at commit time. |

The actual MySQL schema/seed evidence is genuine; remaining live
lead-to-payout workflow, legal/provider and Windows/MySQL acceptance
remain open. No actual customer document or external provider call.

### Step 10 — unified Documents configuration access and borrower edit test

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-08 | High | Existing Post-Ops case reports missing approved configuration for PERSONAL_EMPLOYEE / STANDARD / EN and directs employees to a PDF configuration screen hidden during Step 3 unification. Template and rule components remain present but were unreachable in the application. | Reconnected existing generated PDF rule and template editors as admin-only sections inside the one Documents master; diagnostics now refer to that reachable path. Existing draft/separate-checker API route used for legal content and rules, no automatic approval/mapping or change to stored evidence. |
| E2E10-09 | Medium | Hosted CI run 52931472614 passed changed document-control checks and continued through document upload/PSR, then failed waiting for borrower autosave because the prefilled section requires a change reason. | Live acceptance test supplies the required audit reason and verifies persistence using an actual case GET. No weakening of change rules; hosted rerun pending. |

Existing customer screenshots showed earlier split-flow Sanction evidence,
not a completed consolidated signed pack. New UI restores configuration
access but does not transform an earlier case or replace approved legal
source material. Windows/manual checks and full lead-to-payout remain pending.

### Step 10 — hosted acceptance evidence follow-up

| ID | Severity | Verification | Status |
| --- | --- | --- | --- |
| E2E10-06 | High | CI run 52943578722 isolated MySQL 8.4.13 migration, duplicate-safe seed, Chromium lifecycle. | Verified: 70 passed, 0 failed, 0 skipped, 2.0m. |
| E2E10-07 | Medium | Same hosted run includes three-width document selector and keyboard focus regression. | Verified in hosted browser. |
| E2E10-08 | High | Same hosted run includes real Documents catalogue and reachable PDF rules/template library navigation. | Reachability verified; approved legal content and real mapping/issuance acceptance remain open. |
| E2E10-09 | Medium | Same hosted run includes borrower audit reason, autosave readback and Application submission. | Verified in hosted browser. |
| E2E10-10 | High | Existing live synthetic lead test stops at Pre-Ops entry/partial document review; later stage browser fixtures mock API and post-sanction API regression uses SQLite. | Open: continuous real-MySQL lead-to-payout and scenario matrix, without real customer data or provider calls in CI. |

Windows local MySQL, actual legal documents, provider contracts and full
business acceptance remain open; no production-readiness claim.

### Step 10 — Pre-Ops screening handoff audit

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-11 | High | Non-pass screening at Query Clearance searches for legacy Deviation Review, removed by migration 0036, after already writing the completed state. Merely renaming the route to Deviations would skip CAM, which must exist for deviation decisions. | Fail closed before writing completion, actionable 409, decision retained. PASS and explicitly configured legacy routes unchanged. Four actual-route SQLite regression cases verify. Modern non-pass routing remains blocked pending Credit policy owner decision; not a complete business routing fix. |
| E2E10-12 | Medium | Hosted actual-DB stage test stops at Application submission, with no actual-DB KYC consent/check progression. | Added isolated seeded practice-case HTTP test, covers unauthorized consent, missing consent/checks, mismatch, readback, handoff and replay denial. Hosted execution pending; no real KYC provider call. |

The existing separate state and stage-transition transactions for
configured destinations are unchanged; this is not a concurrency or
general atomicity certification.

### Step 10 — modern CAM-first referral routing

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-11 | High | Modern REFER previously remained blocked at Query Clearance or would skip CAM if routed directly to the renamed Deviations step. | Implemented CAM-first handoff with atomic persisted referral, independent BUREAU deviation required by CAM preview/submit and existing downstream gates. Modern FAIL held without automatic reject; legacy explicit routes retained. Configured authority and real business acceptance still required. |
| E2E10-12 | Medium | Prior live KYC acceptance ended at Screening. | CI run 52950581177 verified the previously added KYC test (71 browser tests passed). Expanded actual-DB test to mock screening referral, query gates and Credit CAM handoff; expanded test awaits new hosted execution. |
| E2E10-13 | High | Query Clearance state was committed before stage transition; a failed transition could leave a false completion/referral. | Final clearance writes and stage move now share the transaction, with step/evidence/query rechecks; rollback regression passed using SQLite real route. |
| E2E10-14 | High | CAM manual bureau/eligibility values could otherwise erase a stored Pre-Ops referral or a different deviation type could select another approval authority. | Server-owned referral rule in preview/submit and downstream blockers, fixed BUREAU type in CAM UI, real-route wrong-type/missing-authority/maker approval denials and independent checker regression. No general risk-policy change or historical case conversion. |

### Step 10 — Pre-Sanction → Sanction allocation and query gates

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-12 | Medium | Expanded KYC screening/referral practice case previously awaiting hosted execution. | Hosted run 52953503406, MySQL job 163948636713: 71 passed, including expanded mock REFER and query-gated CAM handoff. No real provider call. |
| E2E10-15 | High | Completing Pre-Sanction Conditions Review changed the stage using history_row but retained the old Credit/Pre-Sanction assignee and did not schedule Sanction allocation. The Sanction submission endpoint requires the assigned owner. | Clear prior assignee and create the existing allocation outbox entry atomically with completion, condition revisions and stage history. SQLite actual-route regression verifies persisted event and replay rejection; new actual MySQL scenario pending. |
| E2E10-16 | High | Conditions Review could progress with an open/responded query, a missing configured stage edge, or a stale concurrent request. | Lock case and recheck stage/step/status/assignment and outstanding queries, require the configured edge, then write. SQLite regression checks denied requests leave conditions/state/outbox unchanged. Actual MySQL acceptance pending. |

Full lead-to-payout, approved legal templates and live providers remain
open. No historical case restaging, automatic business approval or
change to production settings in this increment.

### Step 10 — Credit Approval workspace access

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-17 | Medium | Analyst submits Recommendation, opens Credit Approval; unconditional personal inbox fetch returns 403 and surfaces misleading data-refresh errors despite legitimate case visibility. | Gate inbox fetch and panel by existing endpoint role set; retain read-only current authority, chain and terms; invalidate stale fetch results on case/employee/eligibility change. Component regressions pass. No authorization expansion. |
| E2E10-18 | High | Hosted isolated MySQL run 52954758786, job 163952832321, final Credit scenario expected SUPER01 final approval to return 403 but got 409; SUPER01 also has CREDIT_MANAGER in branch 1. | Correct negative fixture to the existing analyst CAM maker; assert no CM role and 403 on inbox and final approval. Hosted rerun required. Later assertions in failed run were not reached. |

### Step 10 — Final Personal Loan Credit approval

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-18 | High | Corrected analyst-only negative fixture in hosted run 52961033166 reached final approval; subsequent assertion expected Pre-Sanction, but actual result was Sanction Decision. | Previous incorrect-role assertion passed. Correct Personal Loan expected route to Sanction Decision per original SPEC, assert Conditions Review Skipped and reject stale Conditions Review calls. New hosted execution pending. No route change. |
| E2E10-19 | High | Final Credit approval/LAN transition committed stage/history while retaining old Credit assignee; only a best-effort post-commit allocation call existed. A failure before allocation event insertion could lose handoff and leave stale owner. | Clear prior assignee and persist one target-stage allocation event atomically in the LAN transaction. Existing post-response outbox consumer handles assignment. SQLite service regressions verify both direct Sanction and configured valuation route, replay, and rollback; hosted MySQL assignment acceptance pending. |

Agreement/Insurance module explicitly deferred by user to a separate session.
No changes to template, signing, insurance or document issuance logic.

### Step 10 — MOCK eNACH and fallback controls

| ID | Severity | Reproduction | Status |
| --- | --- | --- | --- |
| E2E10-18/19 | High | Previous hosted rerun required for Personal Loan final approval, role denial, LAN replay and allocation. | Run 52963901789: Windows test job 163983172774 and isolated MySQL job 163983173030 both succeeded; MySQL browser suite 73 passed (2.1m). No continuous lead-to-payout or vendor acceptance claimed. |
| E2E10-20 | High | Legacy Post-Ops case without a pinned owner could allow a different authorized officer to register, refresh or request fallback, including when unassigned. | Require current assignment matching actor and pinned owner if present; recheck locked state. Real-route tests exercise wrong officer, unassigned and legacy assigned cases; UI regression covers blocked actions. |
| E2E10-21 | High | Failed mandate fallback could be submitted against another account reference or approved after signed terms or the failed attempt changed. | Store binding to failed MOCK reference, EMI, schedule digest and masked suffix; validate before request and approval. Reject/resubmit old unbound pending requests; no automatic approval or historical rewrite. Regression covers wrong suffix, stale EMI/reference, same-maker denial and independent rejection/resubmission. |

Agreement & Insurance remains deferred. New actual-DB verification of these
changes and real Easebuzz integration remain pending.

### Active Sanction screen correction
- Fixed: the prior simplified generation controls were only shown in the
  document-review tab, while the active Customer Acceptance tab displayed
  legacy signing controls. Both views now use one compact fixed-pack screen
  for eligible Personal/Employee cases. Current signatures, vendor requests
  and accepted historical files are preserved.
- Open: reviewed blank LD-14 agreement content, final approved mappings and
  insurer form; without them or existing approved content, generation must
  remain blocked. Release-owned format loading now bypasses template master
  lookup when the reviewed release is installed. This does not establish
  legal approval or verify live SignDesk signing/ retrieval.
- Open: Chromium executable missing; desktop and browser workflow checks
  must be rerun on an equipped machine. Windows/MySQL and actual vendor
  signing/payout remain unverified.

### Compact Sanction regeneration and stale evidence
- Fixed: separate KFS toggle, multiple generation/re-issue controls and
  separate review panel conflicted with the final two-document requirement.
  The active fixed-pack view now uses one generation button, a two-row table
  and an explicit inline review attestation; the existing protected API is reused.
- Fixed: a changed case revision could previously permit another review/upload
  before the final acceptance check blocked the stale issue. Both now reject
  stale consolidated issues before storing new evidence. Retired originals
  and signed copies are checked by stored hash even if the active issue history
  is reset by authorized case-data rework.
- Unresolved dependencies: no blank approved main agreement LD-14 in supplied
  source archive, insurer field alignment/approved mapping, consolidated
  SignDesk execution contract. No legal source release payload is added;
  actual PDF generation from final approved content remains unverified.

### LAP / insurer source completion — open

LAP archive includes LD-01 through LD-17 plus declarations; LD-14 is property
declaration, not a main LAP agreement. Main approved LAP/PL agreement and
corrected insurer-approved blank form remain missing. Review tool only: 40 of
1,183 Word occurrences mapped using synthetic values; 1,143 require review,
including legal/manual choices. Insurance: 18 mapped, 27 unmapped, 16 manual.
Exact real-case values, property/security data source and insurer units/enums
remain unverified; no release of incomplete templates. Field ownership and
Windows local review procedure: docs/LAP_DOCUMENT_FIELD_MAPPING.md.

### PL final signing pack — open source and vendor gates

- Fixed new consolidated generation silently falling back to older approved
  template-master rows when the reviewed format release is absent. Existing
  issued PDFs and their signature/acceptance evidence are not modified.
- 14 supplied blank Word files inventoried; 770 occurrences, of which 66 have
  candidate data keys and 704 still require source/manual review. No actual
  case values read in the inventory-only run. Insurance sample controls:
  18 mapped candidates, 27 unmapped and 16 manual evidence groups.
- The supplied filled reference has 72 pages (main agreement pages 38–72).
  Final blank main agreement, approved insurer form
  and full field/pagination review are outstanding. The user confirmed the
  72-page reference structure with case-dependent pagination. Neither the filled legal
  reference nor sample customer values may be used as reusable originals.
- Consolidated digital signing remains blocked pending approved per-party
  positions, stamp sequencing and signed-document status/download contract.
  No synthetic provider response is accepted as a real signature.

### Development integration verification (2027-01-01)

- Open: actual browser validation at 1366, 1536 and 1920 pixels. All 14
  targeted Playwright cases stopped before navigation; Chromium executable
  absent and installation unavailable in this test environment.
- Open: Windows/MySQL acceptance and live provider signing. The final
  company-approved blank Agreement and corrected insurer form remain
  required to enable new consolidated issuance.
- Broad Ruff check reports 640 findings; changed-file F821/F401 passes.
  Existing signed files and maker-checker validation are preserved.

### UI modernization — initial shared design system

| ID | Severity | Observation | Status |
| --- | --- | --- | --- |
| UI-01 | Medium | Legacy theme has inconsistent colors, dark-mode overrides and vertical case tracker. | Shared light theme and horizontal tracker introduced. Full screen-by-screen comparison remains pending. |
| UI-02 | Medium | Development has JSX, no TypeScript compiler, and separate LMS branch. | Do not invent unavailable modules or claim TypeScript validation. Resolve cross-branch scope before complete UI acceptance. |
| UI-03 | Medium | Readiness presentation varies across stages. | Intake panel uses existing server readiness items; remaining stage-specific readiness and reference alignment pending. |
| UI-04 | High | Full live loan journey, dashboard reconciliation and complete role/screen screenshot matrix not yet demonstrated under new UI. | Pending; no production deployment or all-module completion claim. |

| UI-05 | Medium | First shared-theme screenshot did not match the reference's compact case header/body; history/actions used excessive height and readiness was not present beside legacy Borrower and Pre-Ops screens. | Compact summary, horizontal navigation refinements and right-side server-backed readiness provided. Secondary fields remain available under More application details. Screen-by-screen and actual Windows/MySQL acceptance remain open. |

| UI-06 | Medium | Login retained a large legacy brand panel with a separate layout/styling from the authenticated application. | Replaced with matching navy header, existing logo/gold wordmark, light workspace, compact form and shared tokens. Six viewport and authentication interaction fixture checks pass; actual Windows screenshot and separate login-reference acceptance remain pending. |

| UI-07 | Medium | Dashboard had hardcoded zero Bureau/RTD/Insurance counts, inactive Graph/Data buttons, clipped compact typography, a placeholder cluster total, and non-draft cases mislabeled as approvals. | Shared themed cards and working graph/data, honest unavailable states, actual selected-branch totals, and recent applications. Missing aggregate APIs remain pending. |
| UI-08 | High | Dashboard Disbursed metric included cases still in Disbursal queue; card/register predicates duplicated; filter choices narrowed themselves and stale product/sub-product combinations could remain. | Shared metric predicate, successful payout status evidence, deduplicate before filtering, independent product choices with sub-product reset, loading/error and retry guard. Fixture reconciliation verified; actual MySQL/reporting acceptance pending. |

| UI-09 | High | Stage dropdown overlapped common applicant tabs; Sanction employee could open Credit workspace and receive access-denied errors; common data menu persisted in unrelated operational stages. | Inline configured steps, branch/role-scoped navigation and render guard, independent Query, future-stage lock and handoff notice. Verified fixture browser and unit tests; actual Windows/MySQL acceptance remains pending. |

| UI-10 | High | Latest customer screenshot showed excessive case chrome height, clipped/white historical stage label, wrapped applicant tabs and dark text on the orange LOS module. | Applied compact breadcrumb, read-only notice, identity/metrics, workflow position and tabs; explicit stage contrast, white active module lettering and shorter visual data labels. Original transparent logo and actual Windows/MySQL visual signoff remain open. |

### Consolidated Sanction-to-Disbursal coverage and payout evidence

- Fixed: a previously cleared consolidated issue could reach a new payout
  using the QC state snapshot without re-reading the accepted PDFs. Reuse the
  same consolidated acceptance validation immediately before submission;
  rejected or unavailable signed evidence blocks the attempt.
- Fixed: when inspecting an earlier stage, the next action was not apparent.
  The current-step shortcut and guidance use the actual case stage and
  respect existing role-scoped navigation.
- Regression coverage now exercises the consolidated route through mandate,
  QC rework, independent approval, net payout, failure/retry and output
  idempotency using isolated synthetic documents and provider MOCKs.
- Still open: approved blank Agreement and corrected insurer PDF source,
  real-case field binding and vendor contracts (user confirmed sources not
  available yet); actual local MySQL and live end-to-end browser/provider tests.

| UI-11 | High | User's screenshot showed a left-clipped return-to-earlier-step form over the case content; the right edge of the captured case was also incomplete. | Removed legacy fixed form and used native viewport-centered, scrollable return dialog with a labeled action, keyboard cancellation, focus restoration and preserved authorization. Added long synthetic Sanction case / historical Pre-Sanction viewport regression; actual Windows screenshot acceptance pending. |

### Credit data correction and tab overflow

- Fixed in code: common tabs wrapped to a second row and were not available directly in
  Credit. One scrolling row; Credit roles can edit common application data before final
  approval subject to branch authorization and product configuration.
- Fixed in code and migration-backed tests: Credit communication-only correction could
  otherwise route forward to Sanction. It now reopens CAM; new evidence reopens Pre-Ops
  scrutiny and retains existing documents. A stale credit-approval view cannot save
  changes after the database records final approval.
- Open verification: Playwright browser binary unavailable; 1366/1536/1920px layout and
  actual Windows/MySQL workflow remain unverified. Final agreement/insurance originals
  and live vendor validation remain outstanding.


- Fixed in the simple Sanction screen: Generate Sanction Order was enabled even if the
  fixed approved PDF release was missing, producing a predictable HTTP 422. It now
  checks the existing issuance readiness endpoint first, shows the actual blocker,
  and permits a refresh without attempting issuance. The missing final legal release
  itself remains open; neither approval nor signed evidence is bypassed.
| UI-12 | Medium | Employee creation occupied the top of the directory even when no employee was being created; retained case context also appeared on organization masters. | Directory-first layout, icon Create/Edit actions, native responsive modal, existing field and role/branch restrictions preserved, no stale case breadcrumb/banner on organization masters. Windows browser autofill and visual acceptance remain to be checked. |
| UI-13 | Medium | Customer Acceptance repeated case identity and placed status and next action in separate large cards, pushing document work below the fold. | One compact live status/guidance strip and denser document controls/table; mandatory warnings and actual authorization remain visible. Fixture viewport verification added; Windows visual acceptance and approved document source installation remain open. |

| UI-14 | Medium | Generic Fee breakup occupied a full-width row and Conditions Review/Credit headers repeated application details in oversized cards. | Fee breakup action in workflow-position bar, reusable read-only native detail popup, compact status row and on-demand case details. Existing calculations, visibility, assignment, TAT and workflow controls preserved; Windows acceptance pending. |

| UI-15 | Medium | Internal query creation occupied a full-width inline form; the case response used a browser prompt. | List-first Query tab with compact count/status and accessible Raise/Respond dialogs; shared raise dialog in Application and Pre-Ops. Preserved existing request payloads and permission checks. Fixture tests passed; Windows/MySQL acceptance pending. |

### Consolidated issue remains blocked by release content

The supplied filled reference provides a layout but is not an approved reusable
source. Main-agreement clauses and dynamic schedule still need final blank
content and field review; insurance policy data, missing mappings, logo asset
and insurer format approval remain open. The review artifact is not issuable.
Do not install the review files as approved sources or weaken acceptance checks.

| UI-16 | Medium | Clicking the case Query action replaced the workflow screen with a separate query list and count, even when no queries existed. | Both LOS case and intake open the query list in a modal only. No inline block; focus, selected stage and draft retained when closing. Nested modal Escape isolated; query mutations refresh Pre-Ops/Post-Ops readiness and preserve intake read-only state. Fixture regression passed; actual Windows/live MySQL remains open. |

### Sanction prefill progress and remaining release dependencies

The calculator table and elected-plan data are now available to document
rendering. A private synthetic-data review of the supplied 14 Word sources and
insurance HTML is not an approved final Agreement. It found 58 available Word
field occurrences, 11 mapped occurrences needing case values, and 701 anonymous
markers or other occurrences requiring review (not necessarily missing database
columns). Insurance has 19 available fields, 26 fields without a source mapping,
and 16 manual-evidence fields. A selected plan option, joint-life choice, and
authoritative bank choice must not be guessed. The main reusable legal wording,
remaining marker review and final format approval are still required. Real
Windows/MySQL case, live digital signing, and end-to-end disbursement remain
unverified. No uploaded legal files, filled example data or signatures are
published with this code update.

| UI-17 | Medium | Empty query history modal required an unnecessary second click to raise a query. | Direct right-aligned Raise query toolbar action opens the form in one click; separate history appears only for existing queries. Intake and LOS fixture tests passed; Windows/live MySQL acceptance pending. |

### Sanction-to-Disbursal readiness and output fixes (2027-01-02)

- Fixed: readiness could show final issuance enabled with a changed approved
  schedule or an outstanding query. Issue and readiness now share the schedule
  guard; the authoritative transactional query guard still applies.
- Fixed: mock payout previously used a freshly calculated schedule rather than
  the accepted consolidated schedule; downstream events could omit multiple
  parties. Both now use the accepted agreement evidence.
- Fixed: post-disbursement PDF generation could reject an actual identified
  guarantor when only the newer party list was populated. Unidentified parties
  still do not satisfy the mandatory-guarantor check.
- Remaining: approved reusable main Agreement content and unresolved field
  mappings, reviewed insurer source and joint-life selection, approved unsigned
  post-disbursement output formats, consolidated digital signing integration,
  real Windows/MySQL, live vendor verification and browser viewport acceptance.
  The temporary synthetic test release is not an installed production format.

| UI-18 | Medium | Compact status and guidance strips still occupied a full workspace row, duplicating step information and reducing room for forms/documents. | Shared floating circular status control expands on hover/focus and opens compact details on click. Credit through Disbursal status/TAT/guidance retained, active blockers remain visible; Windows/live MySQL acceptance pending. |

### Sanction format preflight and unresolved source dependency (2027-01-02)

- Fixed: release failures previously hid the particular missing/damaged
  sections; case validation stopped on the first section. Diagnostics now
  identify all known invalid sections and aggregate missing case field keys.
- Fixed: approved-source loading now rejects local review-only HTML and
  unmapped Word bullet placeholders (including HTML entity representations)
  before it can be treated as a final source. The insurer PDF mapping and
  replica approval are checked during release loading.
- Blocked: the reviewed blank main Loan Agreement (LD-14, corresponding to
  filled reference pages 38–72), company-approved mapped release files, and
  corrected insurer-approved source remain unavailable. The local preflight
  confirms no installed release; generation stays blocked rather than issuing
  a customer sample or draft. Consolidated vendor signing completion, live
  Easebuzz/payout and Windows/MySQL are not verified. No UAT/prod deployment.

| UI-19 | Medium | Application history navigated away from the current step; intake Timeline also replaced the active form. | Read-only history dialog from the tracker action, searchable existing records, compact empty state and preserved form/step/focus; no API or access changes. Windows/live MySQL acceptance pending. |

| UI-20 | Medium | View-only access banner reserved workspace space, Credit displayed duplicate general application tabs, query hover filled the whole control. | Top-right eye overlay, stage-specific common tabs and stable outlined query hover. Separate explicit development/test-only customer edit OTP checks preserve existing role, assignment, and loan-term guards. Real customer OTP provider and live Windows/MySQL verification pending. |

| UI-21 | Medium | Historical Pre-Ops customer view lacked the reference readiness column; disabled edit controls, duplicate identity text, oversized address fields and truncated evidence list consumed space. | Compact Customer Details, disclosed read-only address/identity fields, permission-gated correction dialog, existing application-readiness sidebar and complete compact document table with direct preview and IST timestamps. Live Windows/MySQL visual acceptance pending. |

### Compact case workflow layout (02 January 2027)

Fixed duplicate workflow-position row and oversized read-only explanation
in the operational workspace. The existing step indicator now exposes the
specific reason without consuming a separate section. No authorization,
workflow state, fee snapshot or signed-document data is changed. Browser
regression exercises compact navigation, history and return controls at
mobile and desktop viewport sizes.

### LD-14 mapping follow-up (02 January 2027)

- Fixed missing case-context mappings for nine agreement placeholders, including
  explicit optional-party absence, recorded insurance choice and a validated
  locked processing fee. Added source provenance and tests for missing fields.
- The remaining legal/operational values and conditional clause wording still
  require confirmed sources (see SPEC). Existing review-only source and the
  final company-approved combined release are distinct; no customer-example
  data or legal source file is included here. Missing-source issuance and
  unresolved fields continue to block generation. Live Windows/MySQL and
  provider signing/payout remain unverified.

### Sanction release mapping follow-up

- Additional six case-backed document keys and private release-directory
  support added. The previously missing fixed-format source is still a
  release blocker; merely configuring a path does not approve a document.
- Confirm consistent charging clauses across KFS, charges schedule and main
  agreement; optional-party and future-use form wording, execution details,
  repayment terms, insurance and final approval remain outside the verified
  release. No source or customer data is committed. No data migration, signed
  file change or maker-checker bypass.
