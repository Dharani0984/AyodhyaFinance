# Ayodhya LOS delivery specification

## ROLE
 You are the lead engineer finishing a lending platform (LOS now, LMS and Accounts later).
Work in the repository on branch `development` only. Never push to UAT or main.

## PRODUCT
 Ayodhya Business Finance. Personal / Employee Loan first; other products are config
later. Stack: React (Vite) + FastAPI modular monolith (modules with their own MySQL databases,
migrations and public.py boundaries), Celery + Redis, local MySQL 8 without Docker, Playwright.
Roles: Sales (SM, BM), Pre-Ops, Credit (analyst, manager, regional head, CCO), Sanction and
Post-Ops, QC, Super Admin. Attached references: Loan_Products.xlsx, a sample 72-page loan
agreement pack, the Kotak insurance membership form, redacted Easebuzz eNACH samples, my screenshots.

## HOW TO WORK (mandatory)
1. First create docs/SPEC.md (this brief, structured), docs/PROGRESS.md (a table per phase: status,
   verified items, unverified items, open defects) and docs/DEFECTS.md (id, severity, steps,
   status). Update them at the end of every phase.
2. Work through PHASES 0 to 9 in order. At the end of each phase: run everything you can, push to
   development, and reply with: what works, REAL test counts, what is unverified and why, the
   exact PowerShell commands I should run, a manual test script with logins. Then STOP and wait
   for me to say "next". Never start the next phase on your own.
3. Never claim something works unless you ran it. Label anything not run "unverified". Unit tests
   are not proof: add API tests that call every endpoint with realistic payloads and UI tests for
   every screen. A screen is done only when it works with seeded data in the real UI.
4. STANDARD RULES for everything: never a blank screen or raw error text; plain words; validation
   messages appear next to the field plus one short toast; every disabled control explains why;
   one primary button per step; no horizontal overflow and no overlapping at 1366, 1536 and 1920
   px; no rule or maker-checker is weakened; seeds are idempotent and never reset progress;
   commands I run must work in Windows PowerShell 5.1 (you may use Bash in your own workspace);
   scan changed files (and committed blobs) for NUL bytes and BOMs before every commit; secrets
   only in environment variables.

## DEFAULTS (use unless I say otherwise, do not ask)
 max 3 co-applicants and 3 guarantors per case
(configurable); co-applicant income counted 100 percent in FOIR, guarantor income not counted;
guarantor liability joint and several, one Deed of Guarantee per guarantor; Pre-Sanction skipped
for Personal Loan; all fees are shown at sanction and deducted at disbursal (net disbursal), APR on
net amount; the fee breakup is LOCKED when the sanction is issued, before the KFS pack is
generated and before customer acceptance; approval levels (DRAFT, editable): Credit Manager up to
Rs 3,00,000, Regional Credit Head up to Rs 10,00,000, CCO above; loan number AF + 2-digit year +
5-digit sequence, generated at final credit approval; stage to team map: Pre-Ops -> Pre-Ops team,
Credit -> Credit team, Sanction, Post-Ops and Disbursal -> Post-Ops team, QC -> QC team;
Super Admin sees everything, allocates and configures, but does not make credit, sanction or
disbursal decisions.

## Phase 0 — BASELINE AND TOOLING

Pull, scan committed blobs for NUL bytes and repair; add pyflakes or ruff (undefined names), a
compileall check and the NUL/BOM scan to the test script. Pinned requirements (pypdf 7 compatible).
PowerShell scripts that call Python entry points: setup, migrate (ALL alembic configs in order,
stop on the first failure), seed (idempotent, deterministic unique mobiles and emails), test, e2e
(local MySQL, creates and drops its own test databases, starts API and Vite, no Docker), run-
backend, reset-demo (explicit only). Reproduce and register every defect in DEFECTS.md, including
the items in Phase 1 and 2.

## Phase 1 — UI FOUNDATION

One design system: 8 px spacing scale, content uses the full width, collapsible nav, sticky header
that never covers content. A toast system (success, error, warning, info; stacking; auto-dismiss;
aria-live), inline alerts for blocking issues, confirm dialogs for destructive actions, field-level
errors, loading skeletons, empty and error states with Retry, and a "disabled because" pattern.
Fix overlaps: the Branch Manager login side navigation is broken and the sticky summary strip
overlaps content. Menu tests for every seeded role. Reusable components: StepLayout, TabChecklist
(status icons, auto-advance, collapse when done), ReadinessLine (driven by the rule registry),
PartyCard, StatusChip. Screenshot checks at the three widths.

### Phase 1 verification boundary

Run the menu checks with a fresh MySQL seed at 1366×768, 1536×864 and 1920×1080. Check the
Hyderabad BM lead detail as well as the dashboard. A missing approved product must leave the
authorised lead readable and block conversion with a reason. Fixture screens exercise UI
transitions separately. Record the two sets of results separately in PROGRESS.md.

## Phase 2 — APPLICATION STAGE DEFECTS

1. Upload error "Cannot read properties of null (reading 'reset')": find every place where a form
   or event is used after an await; fix; upload shows progress, success and friendly errors.
2. Field-level error mapping plus toast for all forms.
3. Tab completion: each tab shows a green tick in the tab row and in the sidebar; when all mandatory
   tabs are done Application Entry completes by itself; fix the case where it stays "in progress";
   Bureau and Bank Summary tabs show "Pending (Pre-Ops)" and do not block Sales Submission.
4. PSR photos: seed and show the rules (JPG, PNG, up to 5 MB, minimum 3, types) before upload,
   validate on client and server with per-photo errors; the message "PSR photo formats and size
   limit are not configured" must never appear.
5. Nominee dropdown listing the co-applicants and guarantors by name and relationship plus "Other";
   selecting one fills the details from that party and keeps them in sync.
6. Query module: raise from any tab (document, data, clarification; linked party, field or
   document; assignee; due date), Open, Responded, Cleared, Reopened, inbox, badges; open queries
   block the step and pause its TAT.
7. TAT: hours per stage and step from policy; clock runs in working hours and days with holidays,
   pauses during queries, stops at completion; shows "Due ... 5h left", "Paused (query)",
   "Breached by 2h", warning at 80 percent. Fix demo data that shows breached or not started
   wrongly.
8. One Application Entry page with tabs (Borrower, Summary, Financial, Parties, Documents, PSR,
   Nominee), autosave with "Saved hh:mm", fewer clicks (report the click count before and after).

### Phase 2 verification boundary

The disposable MySQL E2E runner uses a synthetic Personal / Employee catalogue only with
ENVIRONMENT=test, LOS_E2E=1 and randomly named local schemas. It is not a production policy
approval or a replacement for maker-checker. Normal local installations require business-approved
product and checklist configuration through Masters. No customer data or existing case is
backfilled. The live scenario ends at Pre-Ops entry; later workflow fixture tests do not prove
real later-stage completion.

## Phase 3 — PARTIES (MULTIPLE CO-APPLICANTS AND GUARANTORS)

Party table (applicant, co-applicant, guarantor; sequence; personal, employment, income, address,
PAN, consent; Aadhaar never in full), versioned and audited, existing cases migrated. Product
rules per party type: not allowed, optional or mandatory, min and max count, allowed relationships,
income counting percentage, document checklist per party type. Dynamic parties list in Application
Entry (add, remove with reason), header summary "Applicant + 2 co-applicants + 2 guarantors",
dedupe per party and exposure warning, duplicate PAN or mobile checks, readiness per party.

## Phase 4 — ALLOCATION, TEAMS, NOTIFICATIONS

Teams, team members and the stage-to-team map (masters, maker-checker). Automatic allocation on
stage entry: active, available, in scope, under capacity, conflicts excluded (preparer cannot
approve, QC differs from Post-Ops maker, sanction officer differs from credit approvers), lowest
weighted open-case count, send-back returns to the previous owner, leave triggers re-allocation,
concurrency safe. Remove the separate Credit Allocation step. Allocation menu for Super Admin and
managers: Unassigned, Assigned, Workload; manual assign, reassign (reason), bulk assign; the user
dropdown lists ONLY members of the team that owns the case's current stage. Dev and test only
"View as user". Seed users team-wise (Sales 2 SM and 1 BM; Pre-Ops 3; Credit 3 analysts, 2
managers, 1 regional head, 1 CCO; Post-Ops 3; QC 2). Notifications: email and in-app bell on
assignment, send-back, query, approval pending, TAT warning and breach; every email copied to the
super admin address list (Settings: recipients, CC or BCC, per event, digest); Outbox mode in dev;
templates in English and Telugu; no Aadhaar or full PAN in emails.

## Phase 5 — PRE-OPS

Per party: document scrutiny (accept, reject with reason, a rejection raises a query), KYC with
consent per party (PAN, Aadhaar last 4, address, bank account for the applicant and any mandate
account holder; manual verification with remarks, provider optional; verified name, PAN and address
stored for the document pack), screening per party (dedupe, negative list, bureau). Bureau tab per
party (score 300-900, report date not in future, active loans 0-50, overdue, DPD counts, enquiries,
written-off flag; manual or provider) with the policy result. Queries and TAT as above.

## Phase 6 — CREDIT

CAM with seven tabs saved permanently per tab (reload, restart and reseed never lose progress; a
failed submit never deletes drafts); Eligibility runs approved policy values only and shows one
blocking message when the policy is not approved; Proposed terms with live EMI and fee breakup;
Submit freezes a CAM version and generates a PDF; the submit reads saved data and never needs a
new payload. Deviation type master (FOIR above limit, bureau score below minimum, employment
tenure below minimum, age at maturity, amount above limit, income documents mismatch, KYC or
address mismatch, residence stability, recent DPD, high obligations, guarantor profile weak,
negative field report) with severity and required approval level; Deviations tab with type
dropdown, policy and actual values, reason and mitigant; skipped when none. Recommendation
(approve, reject with reason code, send back). Combined income across parties. Credit Approval
hierarchy: required level = the higher of the amount band and the deviation authority, automatic
forwarding, approve, reject, send back, escalate, delegation, nobody approves a case they prepared
or recommended, banner "With: <role, name> since <date>". Final approval freezes the decision
(amount, tenure, rate, conditions, sanction validity in days, fee snapshot) and generates the LOAN
NUMBER (immutable, concurrency safe, VOID if rejected or lapsed, mapped to the application id,
searchable). Names, never ids, everywhere ("Credit Analyst One", not "Employee 16").

## Phase 7 — eNACH (EASEBUZZ) — target scope

New `enach` module and an Easebuzz adapter in integration_adapter (modes MOCK and SANDBOX; PROD
guarded). Real shapes from my samples: create link POST testdashboard.easebuzz.in/easycollect/v1/
create (merchant_txn, key, name, email, phone, amount 1.00, expiry_date DD-MM-YYYY,
is_auto_debit_link and is_auto_debit_seamless true, auth_details {max_debit_amount,
auto_debit_type ENACH, final_collection_date, holder_account_number, holder_account_type,
holder_bank_ifsc, holder_bank_code, auth_mode DebitCard or NetBanking, amount_rule MAX, frequency
MONTHLY}, operation sms/email/whatsapp, hash) returning payment_url and short_url; completion
check POST .../easycollect/v1/list (search_for merchant_txn, additional_data autocollect_details)
returning payment_made, status Paid or Unpaid and autocollect_details with umrn, txn_id,
payment_status (initiated, failed); mandate retrieve GET sandboxapi.easebuzz.in/autocollect/v1/
mandate/{transaction_id}/ and list GET .../autocollect/v1/mandate/?created_at=&mandate_type=ENACH
returning status authorized or failed, umrn, response_meta code and description. Read the docs
pages (create link, mandate list and retrieve, debit request pages, sandbox testing credentials,
easy collect APIs). They are JavaScript rendered: if you cannot read how the HASH and the
AUTHORIZATION header are computed, do NOT guess; build the signing behind an interface with tests,
continue with MOCK, and ask me for that section. Key and salt only in environment variables
(EASEBUZZ_KEY, EASEBUZZ_SALT, EASEBUZZ_MODE); never in git or logs; account numbers encrypted and
masked; redacted sample payloads as test fixtures. Status engine: DRAFT, LINK_SENT (Unpaid),
INITIATED (Paid with payment_status initiated), AUTHORIZED (retrieve status authorized; store
umrn, bank reference, auth mode, bank code), FAILED (plain reason from response_meta), EXPIRED,
CANCELLED, SUPERSEDED, NEEDS_REVIEW; each attempt a new merchant_txn; Celery polling plus manual
refresh plus an optional callback. Workflow: step "eNACH Mandate" in the Credit stage after
Recommendation and before Credit Approval (position and requirement in workflow_master per
product); Credit Approval stays locked until the mandate is AUTHORIZED or an approved fallback
(PDC or SI, maker-checker) exists. Terms come from the proposed terms (max debit = EMI x buffer,
end date = loan end + buffer); if the approver changes the terms so the mandate no longer covers
them, mark NEEDS_REVIEW and require a new attempt; cancel the mandate when the case is rejected or
cancelled. Mandate account holder is selectable among parties with a verified bank account.
Screen: tabs Bank details, Mandate terms, Send link, Status (timeline, auto refresh every 15 s,
attempt history, retry with reason). Debit request initiate, list and retrieve: interfaces only,
for the LMS. Developer-only mock outcome panel.

## Phase 8 — SANCTION TO DISBURSAL

Sanction Decision (frozen credit decision, fee breakup, authority, maker != checker, issue locks
the fee breakup, APR never below the nominal rate, rate within the product corridor). Document
pack from the 14-document structure of my sample agreement: validation gate (no unresolved
placeholder, parties' KYC values present, locked fee breakup matches the approved snapshot);
plain-language failure messages with a Go to link to the owning step (never raw JSON); per-party
acceptance; one Deed of Guarantee per guarantor; parties clause and schedule in the agreement;
e-stamp and e-sign adapters (MOCK) with signers in order (applicant, co-applicants, guarantors,
company), per-party resend; optional credit-life insurance with the Kotak form mapped (joint life
for exactly one chosen co-applicant). Post-Ops agreement verification and mandate verification
(auto from the authorized eNACH), QC per party with rework routing, Disbursal: bank verification,
request (net amount), approval limits, payout with idempotency, UTR, events. After payout the
case is read-only and loan_ready_for_boarding carries the parties list and the mandate (umrn).

## Phase 9 — END-TO-END TESTING AND HARDENING

Run and fix until green: (a) full happy path from lead to payout with 2 co-applicants and 2
guarantors and eNACH authorized; (b) the same with no parties; (c) one negative path per stage;
(d) query loops, TAT breach, send-back at each stage, reject with reason, eNACH failed then
retried, mandate invalidated by changed terms; (e) every role's menu and permissions, branch
isolation, maker-checker, super admin limits, View as user blocked in production; (f)
concurrency (allocation, loan numbers, double submit); (g) PII masking and secrets scan; (h) all
screens at 1366, 1536 and 1920 px with screenshots and no overlap; (i) migrations on a fresh
MySQL database and on a copy of an existing one; (j) every endpoint tested with a realistic
payload. Produce the UAT workbook (one sheet per stage, manual execution columns), the execution
report (pass, fail, unverified; defects fixed and open by severity) and a final PROGRESS.md.
Anything that cannot run in your environment is listed as unverified with exact commands for me.
Do not promote to UAT or main.

## Phase 7 reference index

The brief lists the same create/update link twice. These are the eight distinct references.
Keep the four original response samples outside git. Prepare redacted fixtures during Phase 7.

- <https://docs.easebuzz.in/docs/payment-gateway/d0dec33e441c4-create-update-link-seamless-authorization-link-for-enach>
- <https://docs.easebuzz.in/docs/8-autocollect-recurring-payment/r33awo13pvu98-mandate-list-e-nach-upi-2-0-si>
- <https://docs.easebuzz.in/docs/8-autocollect-recurring-payment/1hahe2a838h3h-mandate-retrieve-e-nach-upi-2-0-si>
- <https://docs.easebuzz.in/docs/8-autocollect-recurring-payment/ufvnjaracm2sc-debit-request-initiate-e-nach>
- <https://docs.easebuzz.in/docs/8-autocollect-recurring-payment/nnc4sr99c6xgb-debit-request-list-e-nach-upi-2-0-si>
- <https://docs.easebuzz.in/docs/8-autocollect-recurring-payment/saphngwn0uf04-debit-request-retrieve-e-nach-upi-2-0-si>
- <https://docs.easebuzz.in/docs/8-autocollect-recurring-payment/426w7nkqcqoai-sandbox-testing-credentials>
- <https://docs.easebuzz.in/docs/payment-gateway/j7zy0xpyl26ts-easy-collect-ap-is>

### Phase 2 — organisation and branch access

- The signed-in session returns approved, effective branch IDs and display names. The employee directory filters by branch, employee/role, and reports missing assignments, inactive roles, inactive or out-of-date branches, and inactive employees.
- Employee profile edits preserve existing branch-role rows. Branch access grants/revocations are distinct maker-checker requests. A Sales employee transfer moves only the selected SM/BM role after an independent administrator approves; the destination must be effective, and an SM must have an active destination BM. The original application branch is immutable. Open original-branch cases, source-branch team memberships and BM direct reports must be dealt with explicitly before transfer; no silent reallocation or deletion is allowed.
- Transfer requests are effective on approval, not a scheduled future transfer. The audit shows source, destination, actor, reason and decision time.
- Team branch scope and queue filters use branch names with stored IDs as values. Existing numeric region codes remain supported; a textual-region catalogue is not yet represented by stable numeric region IDs.
- Allocation displays queue totals by All, Assigned, Unassigned and Overdue plus workload; the case branch/customer names and alert application numbers come from their owning schemas. Organisation permissions govern organisation APIs, not the entire LOS stage/action registry.

### Phase 2 — customer registration before Application Entry

- A lead has a lead number, product, branch, sourcing officer, identity/contact basics and loan requirement. New and still-unconverted leads must submit personal and communication/permanent address data before allocating an application number and customer ID.
- Customer creation is an inline three-section workspace: Personal details, Address details, Review and submit. Drafts do not allocate a customer ID. Server validation requires the starred personal and address fields, a spouse name for married applicants, dependent sub-occupation, email and PAN format, and configured PIN codes. Age is derived from lead date of birth; yearly income is derived from entered monthly income. State/city derive from the Geography catalogue; district is captured separately since the current catalogue does not model districts. Same-address copies the communication address at submission.
- Customer identity is created in the customer database and linked to canonical LOS. Retry reuses the same ID, exact existing identity (PAN, mobile, date of birth, name) may reuse its customer ID, and ambiguous/legacy mobile matches are stopped rather than merged. The received profile and original lead reference are stored; the borrower section is prefilled for existing downstream rules. Submitted master identity is not silently edited by application data entry. Previously converted cases keep their existing IDs.
- This is data capture, not KYC verification. Photo, signature, identity evidence, bank information and verification still follow the approved Application and Pre-Ops rules. OTP provider integration, referral customer lookup, identity correction workflow, admin-editable demographic picklists and a district master are not introduced in this increment.

Legacy case visibility: where an active, effective approved product configuration cannot be resolved, authorised case summary and history remain readable with an explicit configuration blocker. Do not permit legacy case mutations or policy evaluation based on missing or stale configuration. Product replacement and approval remain governed by maker-checker.

### Product document mapping (Application, Phase 2)

- Loan terms, document master definitions and product-document assignments have separate version histories. Masters > Products > Product Document Mapping selects an effective approved product/variant and multiple document versions with product-specific mandatory and review flags. The maker submits a complete revision with reason; a different checker approves or rejects with remarks. The product version and charges are unchanged.
- Before the first independent approval, use legacy product-version mappings. Thereafter the latest effective approved mapping for the exact variant controls upload, Application and Pre-Ops readiness; pending/rejected revisions are never active. The approved revision applies immediately on approval and subsequent terms versions inherit it. Existing uploaded evidence is retained; newly required documents may block further progression until satisfied. Baseline required categories from applicable approved product configurations cannot be removed or made optional.
- One canonical category per mapping is allowed, with valid document master IDs, approved status and effective dates/upload limits at approval. Stale maker submissions and self-approval fail closed. Initial products still need approved terms; draft terms publication retains charge and mandatory-document checks. Historical mapping revisions record before/after items, maker/checker, reasons and dates.
- Masters > Products > Documents shows product names, variant, terms version and effective upload availability. Open product document mapping directly from an approved product, not a new terms draft. The LOS migration adds an independent revision table; no business data reset or auto-approval.
- Existing Application cases can refresh the checklist after approval; uploaded documents are retained and their review status is separate from upload completeness.

## Section 18 superseding requirements — confirmed document workflow (2026-12-21)

This section takes precedence over earlier document scope and signing assignments. Deliver only one
part at a time; report executable test results, unverified items and manual tests, then stop.

- A: separate template master (HTML and fillable PDF, field maps, EN/TE, versioning, draft edits,
  independent approval, immutable issue history, data dictionary and real-case preview) from
  product/sub-product/language stage policy (mandatory/optional/conditional, generation and
  verification stage, signing method, stamp, signers and order). One case document repository and
  Documents and Query tabs in every stage. Reuse customer documents; additional document requests
  record party, reason, due date and query. Queries block progress and pause TAT.
- Personal/Employee Loan: Sanction KFS (borrower and co-applicants, digital, no stamp), insurance
  when opted (borrower and joint-life co-applicant, digital). Post-Ops consolidated application,
  sanction letter, loan agreement and repayment schedule annexure (manual or digital, stamp,
  all applicable parties and company); deed of guarantee per guarantor when present.
  Post-disbursement welcome letter and repayment schedule are unsigned. Avoid duplicate standalone
  documents whose contents are included in the consolidated document.
- B: issue Sanction Decision locks fee breakup; generate configured Sanction documents using approved
  templates and complete case data. Validate approved fee snapshot, APR and corridor. Vendor signing
  links per required signer, manual sharing, status refresh, verified signing artifacts; manual
  upload and verification independent of vendor readiness. KFS acceptance is configurable as customer
  acceptance. Transition to Post-Ops only after required signers complete.
- C: distinct Post-Ops agreement generation, verification, stamping/signing, eNACH and clearance
  screens. Easebuzz mandate based on approved EMI; require_mandate_before_approval OFF; retry and
  maker-checker fallback. Clear all required conditions before QC.
- D: same Post-Ops owner for Sanction, Post-Ops and Disbursal; QC handoff and return to owner.
  Independent Disbursal approver (not Super Admin), net payout, penny-drop and idempotent payout
  adapter, UTR, post-disbursal outputs and boarding events; full end-to-end regression.
- Compliance must review the approved template wording, statutory KFS fields, APR, fees and
  product-specific signature/stamp requirements. Do not fabricate template content or stamp rules.

Part A implementation boundary: the independent workflow configuration is stored separately from
the legacy execution mapping. The legacy execution rules are deliberately not changed until B/C
so that new editable policy cannot bypass the existing signature and fee gates.

Part B implementation boundary: new Sanction issues resolve the latest independently approved
policy for the exact product, sub-product and selected language, validate the locked fee snapshot
and approved data, and pin the policy and template versions with each stored PDF hash. The
Personal/Employee KFS is mandatory and unsigned drafts never qualify. Insurance is selected only
on opt-in; a missing joint-life election with a co-applicant blocks issuance. The previous
reviewed Sanction Order/KFS manifest remains readable for existing cases. Explicit reissue retains
old records; the same issued language and unchanged manifest do not create another pack.
Manual mode is available only when all required signing documents permit it; officer verification
must cover each required role and the uploaded artifact hash. Configured KFS needs no stamp.
Mock digital execution requires explicit confirmations and is not a legal signature. SignDesk UAT
request creation uses one request per configured document; links and request references are exposed,
but acceptance remains blocked without verified vendor completion evidence. No live status, resend or
signed-file API is invented. Configured acceptance retains the assigned summary owner and records
workflow history; full one-owner routing remains Part D. KFS acceptance is currently the aggregate
required signing gate, not a separately editable policy switch. See the Part B open defects.

Part C implementation boundary: for new Post-Ops issues after configured Sanction, and legacy
Sanction cases with an independently approved workflow policy, use the exact product/sub-product/
language policy. The legacy generation mapping is retained only for legacy cases with no approved
independent policy. Reject an invalid approved policy rather than falling back. A mandatory
consolidated document and conditional separate deed for the current supported single guarantor
are issued with separate hashes and pinned revisions. Actual consolidated legal content must
come from the approved template; no document wording is invented. Required signing roles,
methods and stamp flags are pinned per document; officer manual evidence confirms every role
and physical stamp where applicable. MOCK executes stamping before signing and visibly marks
the PDF as test-only. Mixed configured methods are allowed per document; advancing waits for
every required signed artifact. Generated unsigned documents still require verification.
The approved EMI from the agreement schedule is the mandate test input. Live Easebuzz is
disabled (no provider module in this branch); explicit non-production EASEBUZZ_MODE=MOCK
enables test attempts, history, failed-attempt retry and separate evidence-based fallback
maker/checker. Pending attempts cannot be blindly retried. The current master already places
eNACH in Post-Ops; the requested pre-approval flag does not exist in source. Clearance
validates signed artifacts and current configured Sanction evidence, conditions and successful
test mandate or independently approved test fallback before moving to QC. No production
transport, real authorization link, or legal signature/stamp is enabled.

Part D implementation boundary: carry the Sanction assignee as the pinned workflow owner
through Post-Ops, and return to that owner after independent QC. The allocator requires
the same active, branch-authorized team member, respecting capacity and conflict rules;
if unavailable, leave unassigned and alert management, never silently substitute.
Independent checker roles remain required; no super-admin payout approval.
QC checks combine the approved checklist with applicable party-document/signature rows.
Rework archives prior evidence and invalidates downstream completion; it does not delete
issued originals or signed files. QC approval binds to the clearance evidence snapshot.
Disbursement binds the independently approved request, verified beneficiary and accepted
net fee snapshot to an idempotency key. Bank verification and payout are explicitly
non-production MOCK only, disabled by default. A known failed payout requires a fresh
request and checker; uncertain outcomes are blocked for reconciliation. Successful test
payout is persisted before issuing two approved unsigned post-disbursement outputs.
All output pages are marked test-only. Stable event IDs and pending publication state are
persisted, including party roles/names and mandate reference; mock UMRN remains null.
Output retry never calls payout. Boarding waits for post-disbursement output documents.
Events are at-least-once intent, not a guarantee of downstream delivery or deduplication.
Compliance review required for actual KFS, APR, fee and consolidated legal wording.

### A–D audit clarification

The current-stage Agreement Verification checklist verifies already accepted Sanction evidence,
not signatures on an agreement which has yet to be signed. Approved configured agreements also
require party and schedule verification. Historical verification records remain unchanged.
Readiness and preview schedule calculations are read-only with respect to policy decision history;
the public schedule calculation retains recording by default. Missing schema or approved product
configuration must block generation with an actionable non-secret diagnostic. The consolidated
agreement must contain the approved legal text, not fabricated text or duplicate standalone
documents. The compliance team must verify KFS, APR, fees, and the approved consolidated wording.
See [LOS document workflow audit](LOS_DOCUMENT_WORKFLOW_AUDIT.md) for the detailed A–D acceptance gaps.

### Consolidated product configuration (Personal / Employee Loan)

The Products > PDF document configuration screen displays all nine stages in order,
for one product/sub-product and language, with a separate reusable PDF template master.
For the Application stage, customer upload requirements remain an independent customer
checklist; later steps reuse these records or raise queries. This is not a second generated
PDF mapping. Generated PDF execution currently supports Sanction, Post-Ops and
Post-Disbursement only. Other stage generation rules must not be approved until their
execution is implemented. New Personal/Employee generation uses the approved workflow
configuration, even for a legacy accepted Sanction case entering Agreement Generation.
Earlier approved execution mapping rows, issued PDFs, signed copies and audit records are
retained. Earlier Personal/Employee execution mapping mutation and pack generation are
blocked; the earlier assignments remain readable to authorized administrators. Existing
templates can be selected by exact approved ID/version after review; no automatic mapping
by name, automatic approval, or duplicated templates. Other products retain backend
legacy compatibility until they adopt an approved workflow configuration.

For Personal/Employee configuration approval, validate every referenced template and
all supported stage rules against the fully applicable signer/insurance/guarantor shape,
including KFS, insurance when opted, consolidated agreement, conditional guarantee and
mandatory unsigned post-disbursement outputs. Templates must match the accepted language
and pre/post-disbursement phase. Checker approval is independent; draft edits and
unavailable templates do not change issued PDFs. The generated agreement readiness and
generation routes both require the approved scope, locked fees and valid data.
Generation is blocked rather than silently recreating an already issued agreement.

### Outstanding queries in Sanction through Disbursal

An open, responded-but-not-cleared, or reopened case query blocks workflow advancement
in Sanction, Post-Ops, QC and Disbursal. The Post-Ops readiness response and case
workspace identify the blocker and link to the existing Query tab. Query creation
and reopening serialize on the workflow case row with advancement. Mock eNACH and
mock payout check the same gate before calling an adapter. Replay of a previously
submitted payout is read-only with respect to the adapter. Existing query clearing
permissions and maker-checker requirements are unchanged. This gate does not itself
pause the downstream TAT clock or extend the case query inbox.

### Same-owner allocation and independent payout approval

For cases with a recorded workflow owner, Allocation may assign only that employee
during Sanction, Post-Ops and Disbursal. QC continues to use its separate team.
An unavailable operator remains unassigned until their existing branch or team access
is restored; managers may not assign a substitute by manual or bulk allocation.
Disbursement review requires a checker other than the maker, effective approval authority
for the amount, the current approved Disbursal team assignment, and active checker
membership on that team. The review does not grant branch permissions or bypass QC.

Fresh isolated Branch 1 demo data adds DEMO_WORKFLOW001 for this operator path.
Use a different Sanction officer for its checker, QC001 and QC002 for independent
QC steps, and DISBURSEMENT001 for the payout checker. Existing stage maps are not
overwritten by seeding. For an existing local database, the approved Sanction,
Post-Ops and Disbursal mappings must all accept the recorded operator's team level
and the operator must hold the effective branch roles for all three stages.

### Party evidence and case clarification clocks

Application and later case screens use an optional saved case-party reference
for new evidence; no filename or document category is used to guess historical
ownership. Uploaded files remain in the case repository and are filterable by
borrower, saved co-applicant or guarantor. A related-party upload cannot be
used to satisfy a primary or case-level document checklist. Existing untagged
evidence retains its previous checklist behavior and remains visible.
Application copies its party reference into the canonical LOS document without
duplicating file bytes. A removed party does not reassign or delete evidence.

The Application case Query tab and downstream case Query actions use the same
case-scoped clarification records. Downstream responses require the assigned
role on the branch (or existing Super Admin scope); the raiser or an authorized
admin may review/clear/reopen. Existing Sales/Pre-Ops clarification permissions
are retained. Responded queries still block progression until they are cleared.
Sanction through Disbursal case and task views compute TAT from the approved
working calendar, union overlapping pause windows and retain prior breaches.

## Confirmed ten-step delivery — Step 1: Alerts (2026-12-22)

The newer ten-step sequence supersedes conflicting earlier delivery assumptions. Step 1
only: extend the existing FeedbackProvider; do not add a second toast framework. A
single JSON/multipart/binary API client emits action outcomes (including read refresh,
pending approval and explicit business failure). Save, upload, generate, signing,
assignment, approval, rejection, send-back and query update share this path. Application
and PSR uploads keep the form until a valid response. Read refresh messages coalesce.
Success/warning/info dismiss automatically; errors stay until closed; immediate existing
screen-specific success can replace the generic toast. A blocking mutation failure or
explicit failed business result opens a keyboard-dismissible alert dialog with a reference,
without clearing its toast. Named input validation retains existing inline mapping and
adds fallback field hints in the originating form. Native invalid fields emit a warning.
Server reference IDs are bounded and validated. Local-development technical details
expose only reference, method, HTTP status and exception type, never raw SQL, tracebacks,
vendor payloads, credentials or dynamic request paths. Production UI does not show them.
Existing approvals, data, workflow permissions and signed files remain unchanged.

Verification boundary: native browser document links/iframe previews are not AJAX actions
and still need conversion to the shared file client; forms without matching named controls
still rely on their existing inline validation. Individual endpoint/screen action coverage,
every disabled-control explanation and actual browser layout must be verified before a
complete Step 1 sign-off. No master or signing workflow changes are included.

## Latest 10-step specification — Step 2 (masters without visible versions)

Requested target: authorized administrators directly edit the current master, while previous values remain available through History. Existing case CAM, accepted fee breakup, sanction terms and issued or signed documents must remain immutable. Lending approvals and maker-checker controls are not removed by this requirement.

Implemented in this increment:
- Reference masters (vendors, banks, lenders, states, cities, pincodes, serviceability, reason codes) reuse their existing admin CRUD API; the editors no longer ask for technical effective dates or display a version/draft state. Legacy date columns remain compatible; actual vendor empanelment and lender contract dates remain business fields.
- Calendar records retain scheduling date controls because those dates govern TAT; migration of historical calendars is not implemented in this increment.
- Record-scoped History uses the local master audit table, with actor, timestamp and old/new values for new create/update/deactivation events, including masked rather than encrypted or plaintext vendor bank details. Old events lacking snapshots are identified explicitly instead of fabricating values.
- Reference lists load all API pages and provide search, status and applicable type/scope/relationship filters, sorting, pagination and CSV export. The products landing list shows searchable product names and opens the existing editor.

Not implemented: direct current revision writes and safe migration for products/charges/policies/checklist/document and notification templates, teams, deviations, company profile and stamping rules; migration of historical effective date semantics; product detail tabs; complete cross-master filtering/history and case snapshot verification. This increment retains existing version-oriented workflows for those master families. Do not treat this as completion of Step 2 or proceed to Step 3 automatically.

### Step 2 continuation — current product, charge, checklist and supported policy records

- Administrator-only direct saves reuse the existing master endpoints with `direct=true`. Internally a new immutable revision is inserted; previous revisions are kept and continue to identify historical case snapshots. Legacy review endpoints and their maker-checker checks remain unchanged for non-admin policy staff and unsupported policy types.
- Product terms, selected charges and legacy checklist mappings are saved in one LOS transaction. The same existing product readiness validation runs before publication, including required documents and approved charges. Independent customer document mapping is left intact. Direct terms editing preserves existing workflow configuration; it does not remove mandatory rules.
- The admin product editor has Terms, Charges, Documents and History tabs. The direct charge/checklist editor stores a current record; the product owner must select that new record and save the product for new product snapshots to use it. Existing absolute mapping IDs are not silently cascaded or rewritten. History displays preserved revisions and actor/time/reason. A pending seed is not automatically activated just by listing it; the administrator must explicitly save valid values.
- Supported policy types validate numeric limits, rate bands and the credit approval authority role sequence. Unsupported types retain the existing review path. Credit case approval, sanction acceptance, QC and payout maker-checker remain unchanged.
- No destructive migration is introduced. Historical effective windows and internal versions remain necessary for old records. Direct deactivation semantics, automatic current-charge propagation, all-template and other master families, on-disk data migration, cross-database publishing and complete frozen-case verification are not yet finished.

### Step 2 continuation — notification and PDF template masters

- Administrator sessions with ADMIN or SUPER_ADMIN claims use the current-template view instead of version/draft/approval controls. Current records have a direct save and History. Internal versions are retained for existing case/document and delivery references; pending legacy seed rows are not activated by listing them.
- The notification endpoint supports explicit admin-only direct saves. It validates simple declared placeholders (body and subject), requires a reason and rejects stale or duplicate edits. Each save is a new immutable row; current inactive records block delivery instead of resurrecting earlier content of the same code. History includes preserved content, actor/time and reason; existing rendered deliveries remain unchanged. No external notification transport is enabled. Legacy notification review routes remain compatible.
- PDF template direct saves require administrator access, nonblank legal content or a valid fillable PDF, existing assignment checking, a reason and the current fingerprint on edit. Saving adds a new immutable row and records the prior template ID. Existing PDF pack bytes, template references, signed documents and explicit configuration mappings are not changed. A new template must be selected in explicit product mappings for subsequent issuance where those mappings pin an ID. Use only business-approved wording; this feature does not certify legal content. Legacy draft/approval endpoints remain available for compatibility.
- Allocation teams, deviations, company profile and stamping rules are still outstanding. Team membership/branch-role grants are access-control operations, not ordinary lookup edits; do not weaken their independent approval or self-grant restrictions. The current document configuration paths are retained pending Step 3. No schema changes, migration of all historic effective windows or deployment.

### Step 2 continuation — deviation authority, company profile and stamping

- Deviation authority is a supported current policy on the existing policy master, not a second list. Admin saves require explicit type code, allowed Credit role, amount and count limits and ordered thresholds; invalid roles/ranges and stale saves are rejected. Case decisions still use the existing Credit approval workflow.
- Company profile is a global-only current policy containing public legal identity and registered office details. No credentials, vendor configuration, real company values or legal documents are seeded. Binding these values to new agreement PDFs belongs to Step 6; issued documents are untouched.
- Masters > Products > Stamping rules exposes current rule search, filters, sorting, CSV export, reasoned admin saves and retained history on the existing documents stamp-duty table. Rules require validated flat amount or percentage, optional positive cap, and business/compliance-confirmed inputs. No vendor categories or rates are invented. Existing successful certificates block another stamp request for the same pack/document. Legacy draft approval remains available with a different checker and latest-draft guard.
- Team membership and routing changes are not ordinary lookup edits; their independent approval and access restrictions remain. Teams direct metadata editing, independent document mapping consolidation, and a structured non-JSON policy editor remain outstanding. No migration of historical rows or external transport activation.

### Step 2 continuation — team names and independent customer mapping

- The existing Teams screen now exposes a current name-only editor and record-scoped History, with search, status/scope filters, sorting, pagination and export. Only active teams may be renamed, by an administrator holding organization management permission. A reason and expected current name are required. Team ID/code, membership, manager, scope, dates and routing remain unchanged by this operation. Earlier pending routing requests preserve a subsequently renamed team; conflicting explicit rename requests must be reviewed again. Team creation, access changes and stage routing remain independent maker-checker operations.
- The existing product customer-document mapping API accepts explicit administrator direct saves with the existing variant lock, expected product/current/pending IDs and full approved-document validation. Missing mandatory categories, duplicate categories, inactive document versions and pending legacy requests are rejected. Prior mappings remain in history and no loan terms version, signed file, application row or issued pack is rewritten. Administrator UI displays current checklist records plus earlier assigned entries when necessary; pending legacy mapping decisions remain protected. Existing checklist resolution for non-frozen cases still uses current policy.
- Step 2 current-edit interfaces now cover the named master families, with protected access operations and unknown policy keys remaining under review. Internal historical versions/effective windows are intentionally retained; no bulk migration or deletion of historical values is performed. Retiring the separate document configuration screens and fixed signing configuration belongs to Step 3, not this change. Full MySQL and frozen-case verification, structured policy fields in place of JSON, and universal cross-master UI refinements remain unverified or outstanding.

### Latest 10-step specification — Step 3: unified Documents master

Masters > Documents (also accessible from Products > Documents) is the only visible document
configuration editor. It maintains name, type (KYC and Pre-Sanction / Post-Sanction), category,
sub-category, applicant/co-applicant/guarantor applicability, mandatory, product scope (empty
means all), active status and audit reason. The category choices include Identity, Address,
Income, Bank, Property or Asset, Photographs, Agreement, Insurance, Welcome letter and
Repayment schedule. The state-based stamping rule master remains for Step 6; the legacy
product signing and template configuration screens are no longer exposed in this menu.

LOS migration 0051 adds nullable metadata to the existing checklist history. Existing rows
and exact per-product mapping revisions remain intact; unedited legacy entries are projected
into the new master without broadening their scope or approving drafts. An authorized admin's
explicit current save adds a new historical record and overrides legacy assignments for that
document code. Inactive or out-of-scope entries are excluded; approved mandatory product policy
cannot be removed by master edits. Existing upload size/format constraints are retained. New
entries default to PDF/JPG/JPEG/PNG, 10 MB, review required. Party-specific requirements use
the saved case party reference; borrower evidence cannot satisfy a co-applicant or guarantor
requirement. Post-Sanction catalogue entries are displayed in later-stage Documents without
entering Application readiness. They do not generate or sign documents yet.

Preserve issued and signed evidence, approvals, and legacy template execution until Step 6.
Legacy APIs remain for compatibility with stored cases; no storage deletion, legal wording
replacement, or vendor transport change is authorized in Step 3.

### Step 4 — customer and loan numbers (22 Dec 2026)

- A registered lead retains its lead number; conversion creates the canonical application number
  and customer number. Existing application, customer and loan numbers are never renumbered.
  The application number counter is serialized globally per year for new conversions, preserving
  the existing branch/product/year display prefix and skipping historical collisions.
- Borrower and additional parties use one customer resolver. Matching PAN or normalized mobile
  reuses the canonical customer number when identity evidence agrees. Conflicting or ambiguous
  matches require authorized reconciliation, not an automatic merge. Party numbers are assigned
  on completing the parties tab; unchanged drafts retain their server-assigned numbers.
- The final configured independent Credit approval allocates the LAN in its LOS transaction.
  Intermediate approvals, drafts, rejection and send-back do not allocate it. Default format
  AF + two-digit year + five-digit running sequence; existing configured formats are supported.
  Existing LANs remain immutable and unique. The customer ID link is backfilled and immutable.
- Rejected and expired pre-payout cases retain a VOID LAN; opening the post-sanction workspace
  assesses expiry and marks an unpaid case Lapsed. Successful or unresolved payouts are not
  automatically voided. No scheduled lapse sweep is introduced in this step.
- The case header and current register show the customer number and LAN (or Not assigned);
  document/insurance inputs expose application.customer_number, application.customer_id
  (customer number, not internal ID) and application.loan_account_number. Boarding events
  carry optional customer and LAN references. No live LMS consumer is claimed.
- Apply customer migration 0004_customer_number_guard and LOS migration 0052_loan_customer_identity.
  Existing historic duplicate identities and previously issued documents are not rewritten.

### Step 5 — Application data correction and dependencies

Case detail retains the Application data navigation at every stage. The existing stage
ownership and branch checks apply. The product configuration key
`application_data_edit_stages` may restrict the defaults Application, Pre-Ops, Credit
(before final approval), and Post-Ops. The officer must have an active role authorized for
the case branch. Credit data correction does not require individual allocation; approval
routing and independent checker requirements do not change. Existing assignment checks at
other editable stages remain in place. Credit identity/evidence corrections return to
Pre-Ops; other Credit edits return to CAM, including communication-only changes. New Credit
evidence requires a reason and is pending Pre-Ops scrutiny; generic document review in
Credit is blocked. Previously uploaded and signed evidence is retained.
The common applicant tabs use one horizontally scrolling row rather than wrapping.
Closed cases remain read-only. In a read-only stage the assigned officer can request correction
with a reason; the case returns to the appropriate authorized workflow. Credit-approved loan
terms are not directly editable from application data tabs.

The correction ledger (LOS migration 0053_case_data_rework) records actor, timestamp, reason,
changed fields, before/after values and superseded evidence. Existing data and files are retained.
Initial entry is not a correction. No-op saves do not invalidate evidence. Dependency matrix:

| Group | Evidence to redo / route |
| --- | --- |
| Borrower and additional parties | KYC/screening, CAM/Credit, fees, documents, mandate, clearance; Pre-Ops |
| Employment/income, financial, bank details or summary, bureau | CAM/Credit, fees, documents, mandate, clearance; Credit |
| Locked loan terms | Request Credit reappraisal, then reissue dependent evidence |
| Nominee/communication | Documents and signatures, clearance; Sanction where required |
| References/field visit | Dependent screening/Credit and downstream evidence |

The current correction banner reports invalidated dependencies. Superseded originals/signed
files remain historical records, and current document/insurance execution must not reuse them.
A reapproval reuses an already allocated immutable LAN. Payout/closed case safeguards remain.
This increment covers the canonical application-data and linked intake paths; dedicated legacy
fee-change maker-checker, other workflow-specific inputs, full party-row editing, and external
vendor cancellation/reconciliation are not treated as completed coverage.

### Step 6 — Agreement and insurance (increment; not a completed rollout)

The confirmed destination is a fixed Personal/Employee Loan Agreement PDF, conditional
insurance PDF and optional separate KFS in Sanction, followed by one signing flow. No
duplicate loan agreement should be executed again in Post-Ops. Existing issued and signed
documents and their original maker-checker approvals remain immutable.

The fixed-pack composition service uses individually approved reusable section content:
LD-01, LD-02, LD-03, LD-04, LD-05 and LD-14, plus LD-06 once per recorded guarantor.
Separate KFS removes LD-02 from the agreement slot. The internal code
KOTAK/MEMBERSHIP identifies the conditional insurance template; it is not a vendor
article or stamp category. An insurance HTML replica requires recorded insurer approval;
otherwise only an approved blank compatible fillable PDF is eligible. This composition
does not use product-wise signing mappings. Missing content, approval, policy or case data
blocks readiness. The existing Sanction workspace exposes the read-only readiness check,
not the uncompleted fixed-pack execution. The renderer supports per-section dynamic values,
A4 HTML rendering, bookmarks, page counts and SHA-256; no actual sample customer data or
signature assets are included. Complete approved legal content, repeated party/schedule
rendering, and actual PDF visual equivalence are still required before rollout.

For the existing approved Sanction execution, a manual uploader explicitly attests the
current original hash, all required signatures and applicable stamp evidence. The upload
checks PDF readability, file size, hash uniqueness, and page count (every original page
must be present; extra pages permitted only when stamping applies). When every required
current copy has a hash-bound attestation by the current officer, reuse the existing
acceptance gate with all signer confirmations. It validates original and signed hashes,
locked fees, stage access and blocking queries before transition to Post-Ops. If acceptance
is blocked after the upload commits, report saved evidence and the blocker; no false
transition is reported. Legacy clients and the existing explicit verification/retry remain
supported. Physical comparison remains a human attestation, not cryptographic validation
of physical signatures.

The uploaded agreement sample has 72 pages and three populated signature fields. The
four-page insurance sample is static, with no AcroForm fields. Neither is a safe
reusable blank source; do not publish their customer fields/signatures in Git.

### Step 6 increment: Original Kotak fillable insurance form (2026-12-23)
Use the existing approved PDF-form path, not a recreated insurance form. The supplied
blank four-page Kotak membership form has 79 named fields and 116 widgets. Fill
text fields from saved data; a mapped checkbox/radio must use the exact PDF export
state (e.g. /On), not an inferred selection. Leave signature fields unmapped.
Flatten each widget with its own appearance resource, retain the source catalog and
optional content for a standalone form, and do not add a footer, page numbers,
letterhead, or any legal wording. Keep the PDF source outside Git.

The supplied edition has misaligned gender widgets on page 1; this exact source
fingerprint blocks mappings for those widgets and the consent/declaration fields.
Never synthesize a health declaration, witness or signature. The review-only
mapping in `docs/document-mappings/kotak-membership-review.json` is not a seed,
not approved, and not a complete issue configuration. Plan, terms, dates, bank,
joint insured and intermediary mappings must be confirmed before issuance;
a corrected insurer form is required for automated gender fields. Fixed
consolidated agreement/insurance execution remains gated. No workflow transition,
maker-checker, existing signed document or database schema is changed here.

### Step 6 increment: consolidated review PDF
The Sanction review screen can render/download each applicable consolidated
Agreement, Insurance, or optional separate KFS review copy after the fixed
pack readiness check. Readiness and preview share the same approved-template
and authoritative-case-value resolution. A disabled latest section must block
rather than resurrect earlier wording. Original PDF templates are structurally
validated before being reported ready. Preview requires current workflow owner,
branch acceptance access, active unaccepted sanction and matching locked fees,
and rechecks stage/state after render. A preview is a no-store review copy with
a SHA-256 hash, not an issued document or signing evidence. Do not create
document IDs, sign requests or workflow transitions from a preview. The fixed
issue/acceptance flow stays gated until approved legal content and per-party
signing/handoff are completed. No new product configuration path.

### Step 6 — Editable PL legal-source intake (review only)

The business-provided numbered PL Word sections (LD-01 through LD-13) are editable
source candidates. The supplied 72-page filled/pre-ticked PDF is a layout reference,
not reusable customer data or a blank legal template. LD-14 (main Loan Agreement)
must be supplied/approved separately. The two declaration formats require a business
choice; LD-10 is the election/consent document, not the original Kotak membership form.
Post-disbursement/closure documents must remain at their respective stages.

Use the local `scripts/review_pl_word_sources.py` source preparation tool. It
preserves source paragraph order, common run emphasis and table row/column merges,
records each distinct bracket/blank/choice occurrence with a stable reference,
context and source SHA-256, and suggests a small set of already available backend
values. Suggestions are not decisions; signatures, options, dates, fees, schedule
rows and other ambiguous values require individual review. A reviewed binding file
can associate individual source occurrences with template keys, but resulting
HTML remains marked REVIEW ONLY. Neither the approval/direct-save API nor pack
generation may activate/render this review content. No automatic template approval,
case writes or vendor requests. Do not remove the review marker until the genuinely
approved legal wording, mapping, conditional decisions, dynamic schedule, layout
and signer/stamp requirements have been independently reviewed. Word page layout,
headers/footers and numbering are not guaranteed identical by this local conversion.

### Step 6 increment: fixed per-party signing readiness

Consolidated readiness now reports the required signer identities separately from
the approved section/rendering readiness. Agreement requires the borrower, each
saved co-applicant, each saved guarantor and the authorized company signer.
A separate KFS lists borrower and co-applicants. Insurance lists the borrower
and explicitly blocks signing preparation when insured co-applicant selection
cannot be established from the existing election. A missing company signer,
missing or duplicate party reference, or unresolved legacy singular party
blocks signing preparation; do not guess a signer from a party's presence.

The agreement uses the existing stamp-duty master with internal document type
`AGREEMENT` and execution-state key. Require a currently approved rule, including
an explicitly approved zero amount if no duty applies. Do not infer duty, seed
a rate, or treat the internal document type as a vendor article/category.
The read-only review displays rule identity and amount; it does not buy a stamp.
Legacy KFS stamping keeps its existing policy and reads the same rule lookup.

Agreement/KFS review PDFs carry an explicit review-only footer/header marking
on every page and a hash of the resulting bytes. Preserve the standalone
insurer original form without extra marks or pages. No review copy is registered
as an issued PDF. Readiness and preview responses from an obsolete case/language
selection must not populate the new selection. Existing manual copy validation
rejects mismatched explicit source-document IDs, retaining support for legacy
records bound by the original map key and hash.

Consolidated final issuance, immutable execution manifest, signing and automatic
Post-Ops transition remain disabled. This is not an approval of legal content,
stamp values or insurer coverage; LD-14 blank agreement source and business
approval of mappings remain outstanding.

### Step 6: consolidated original issuance and manual signing

The fixed Personal/Employee Loan consolidated workflow now supports original
issuance (not the review watermark) through the same approved-section renderer.
This supersedes the prior review-only execution limitation for manual signing
only. It never approves a missing template or invents a stamp rule. Issue only
for an authorized assigned Sanction owner after the approved fee breakup and
repayment schedule match, approved content and placeholders resolve, actual
signers and stamp rule are ready, and case revision and insurance election are
current. KFS appears once, either inside Agreement or separately; insurance is
conditional. Preserve earlier originals and audit the reissue reason. Identical
requests for an unchanged already-issued pack return the verified originals.

Each immutable original has its source template IDs, SHA-256, page count,
language, actual signer roster and applicable approved stamp rule. The officer
reviews the originals, downloads them for physical signing, and uploads changed
PDF bytes bound to the original ID/hash with page-count and integrity checks,
attesting every signature and applicable stamp and entering the physical stamp
reference where required. No second acceptance checker and no SignDesk
configuration are needed for this manual route. The final required copy triggers
acceptance and the existing workflow handoff directly to Post-Ops eNACH Mandate;
Agreement Generation, Verification and eSign are recorded complete using the
already reviewed signed originals. No duplicate agreement generation. Clearance
revalidates current pack revision, insurance election, source and signed bytes,
all signer attestations and stamp evidence along with existing mandate and
condition gates. Disbursement maker-checker is unchanged. Earlier-case routes
remain available for earlier issues; no destructive migration is needed.

Digital execution for consolidated originals is not enabled; provider status,
retrieval, joint-life insured-party selection, approved LD-14 source and final
legal mappings/layout are still outstanding. QC agreement rework is blocked
rather than silently regenerating signed originals in Post-Ops; use a case-data
correction/fresh sanction pending a complete consolidated rework workflow.

### Step 7: Post-Ops eNACH mandate status and retry (MOCK only)

The existing eNACH step follows agreement signing and precedes clearance. The
case workspace reads the existing borrower KYC verified bank name and last four
account digits; no full account is newly retrieved or entered into the adapter.
The installment is the approved signed-agreement EMI. An authorized assigned
owner registers a test attempt; it initially remains PENDING. Refresh recorded
status is read-only; POST /enach/refresh checks the current reference using the
server-configured MOCK outcome. PENDING cannot create a new request, FAILED can
retry with a new reference, SUCCESS moves to clearance. Each attempt stores its
status timeline, masked account suffix, schedule digest and approved EMI. On
refresh and clearance the digest/EMI and available KYC suffix must still match.
No real authorization, debit, SMS, UMRN or customer link is fabricated. Existing
fallback requests remain separate PDC/SI maker-checker decisions and block retry
while pending, with query and signed-agreement gates. No deployment or schema
migration is required.

Easebuzz transport remains disabled. The supplied Autocollect Postman collection
contains older Generate Access Key and Mandate Retrieve scripts (respectively
key|rounded amount|transaction_id|salt and key|transaction_id|salt, SHA-512) and
no captured responses. The supplied Enach - New command is a register mandate
sample, not the newer seamless authorization link API contract. Do not assume
these formulas carry over to the newer merchant_txn/pay_hash_url flow. Obtain
current Create/Update Seamless Authorization Link, Mandate List and Retrieve
request/response examples, exact hash and Authorization construction per call,
bank/auth enumerations, link expiry, status and UMRN semantics, and authenticated
callback verification before enabling a vendor route. No live credentials or
card fields from the samples are included in tests.

### Step 8 — all-stage screen design (shared workspace increment)

Retain the configured workflow and existing role/owner gates. Across both the
intake and canonical case shells, display the server-reported current workflow
stage/step and distinguish an inspected step from the actual current step.
This is a visual indicator only, never an instruction to bypass requirements.
Use readable case identifiers, requested amount and stage/status with wrapping
rather than truncating important values, a consistent tab strip, compact
workspace cards, bounded tables and inputs, accessible keyboard focus, and
reduced-motion styling. The shared styles apply to Application, Pre-Ops,
Credit, Pre-Sanction, Sanction, Post-Ops, QC and Disbursal; keep Login for Step 9.
The existing verification checklist panel must not inherit the old navigation
arrow's clipped shape, background, flex layout or white text.

Explain blocked manual Credit assignment/reassignment and Pre-Sanction condition
review in the UI using the existing action predicates. Preserve existing
requests, route selection, ownership, maker-checker, and historical evidence.
No backend, migration, seed, vendor, or deployment changes. This is the shared
layout increment, not exhaustive Step 8 acceptance: the dedicated screen and
drawer audit, all disabled-action reasons, keyboard navigation and a live
Windows/MySQL walkthrough still need completion. Do not begin Step 9 yet.

### Step 8 — action feedback and master drawer increment

Use inline, accessible disabled-action explanations for the audited Application,
Pre-Ops, CAM, Credit Approval, Sanction, Post-Ops, QC and Disbursal actions.
The existing explicit disabled predicate remains the sole UI gate; a reason
must not grant permission, change workflow state or replace backend validation.
Where multiple requirements are unmet, explain the first actionable blocker;
preserve the original action, enabled state, submit semantics and API requests.
For the shared master drawer and confirmation dialog, focus an initial safe
control, contain keyboard focus in the topmost open modal, support Escape
through the existing cancel/dirty-discard path, restore the opener on close,
and keep the header/footer usable while the content scrolls. The master
editor footer Close must use the same unsaved-change guard as header Close.
Confirmation reason/busy explanations must not relax the existing minimum.
Other bespoke dialogs, all remaining controls and actual Windows/MySQL
workflows are still subject to review. Step 9 is not authorized.

### Step 8 — bespoke master dialog increment

Use the same modal focus scope for Product details, Charge details, Documents
master, Policy details, Document Template editor/history and Branch lead-user
preview. Initial focus is a safe Close control; keyboard Tab/Shift+Tab remain
within the active editor; Escape uses its existing Close semantics and focus
returns to the previously focused opener. Native blocking feedback and
confirmation dialogs must keep their browser top-layer focus and receive
Escape before the underlying master editor. Native confirmation starts on
Cancel and restores its opener. Do not modify business actions or permissions.

Expose accessible inline reasons alongside audited master action buttons,
including missing document parties, unavailable product mapping, missing
policy decision reason, template maker/checker restrictions, and bulk-import
dry-run readiness. Existing button disabled predicates and action requests
remain unchanged. Bound the custom dialog dimensions inside the padded
viewport and allow long content to wrap/scroll. The existing bespoke editor
Close/discard semantics are not redesigned in this increment; dirty-state
warnings for those editors, exhaustive responsive and field/control coverage
and real Windows/MySQL workflows still require verification.

### Step 8 — master draft protection increment

Product and Charge details, Documents master, Policy details, Document
Template editor, Stamping rules, team-name drawer and generic record drawers
must protect unsaved values on their supported Close/Escape paths (including
backdrop and footer where available). Compare against the explicitly opened
or acknowledged saved draft; for product mappings compare the loaded sets of
assignments. Normalize number-input representations and unordered document
party/product selections when comparing. Canceling the confirmation must
retain the editor and values, and accepting it must not write anything.
An unchanged editor may close without a discard prompt. Busy actions prevent
user-initiated close; a browser reload/leave uses the browser's standard
beforeunload warning while an audited editor is dirty or busy. Preserve
native blocking alert precedence, authorization, existing save/approval
requests and focus restoration. The Product variant and local master-tab
switches and Open Documents master route entry also use the product guard.
This does not introduce a global SPA navigation guard or change workflow
approval actions, and is not exhaustive mobile or Windows/MySQL acceptance.

### Step 8 — workspace navigation and inline master drafts

The workspace shell checks registered open master editors before user-initiated
sidebar/admin navigation (including admin screen changes), global search,
workspace-register navigation, branch selection and explicit sign-out. A
pending save/review prevents departure and shows a readable reason; dirty
editors share one confirmation. Cancel preserves editors, values, branch
and navigation UI; accepting discards the registered unsaved drafts without
submitting them. A clean editor does not prompt. Browser reload/leave uses
the existing native beforeunload warning; forced session expiry and loss of
branch authorization are not intercepted. This is not a universal browser
history or case autosave guard.

Register the existing protected master drawers and the inline Loan Number
Formats and Workflow Master editors. Loan format fields and change reason
compare against the loaded product; switching product, Refresh/Retry and
reviewing a pending revision cannot silently discard a local draft.
Successful submission remains maker-checker controlled; a failed save
retains the form, and pending writes disable competing editor inputs.
Workflow Master retains edited configuration across its own stage/product
tabs, tracks the acknowledged submitted configuration and unadded custom
menu/submenu text, and protects pending review actions from silently
overwriting edits. Existing approval predicates and payloads are unchanged.

### Step 8 — access and screening inline drafts

Branch Staff & Access registers unfinished grant selections and transfer
destination/manager/reason in the existing workspace guard. Cancel or replace
a transfer confirms only changes to that transfer; the independent grant
selection remains. Staff branch selection checks both forms once; cancelling
preserves branch and values, confirming clears both without an access write.
A successfully acknowledged grant clears its selection, while a failed
request retains the values. Revoke, grant and transfer retain existing
maker-checker requests and role predicates; pending requests disable competing
inputs/actions and prevent supported workspace departure.

Negative List registers only the authorized manual-entry draft, including
match type, value and reason, in local React state (not browser storage).
Discard clears these values without posting, while failed add retains them.
Acknowledged add clears the draft; independent bulk upload/removal preserves
any unfinished manual entry. Pending add/upload/removal disables inputs and
competing actions and blocks supported departure. Existing match validation,
CSV upload and masked-list API contracts are unchanged; no actual screening
identifiers are used as test data.

### Step 8 — shared navigation keyboard behavior

The shared accordion excludes disabled or locked controls from arrow-key
focus movement without hiding their explanatory state or altering access
predicates. Right Arrow opens a group and focuses its first enabled child;
Up/Down follow visible enabled controls in expanded and collapsed layouts.
Left Arrow from a child closes its group and restores parent focus. Escape
closes a rail flyout with focus restoration when focus is inside navigation;
outside pointer activation closes without stealing focus. Expanding the
rail clears its previous flyout so it cannot reappear on a later collapse.
The rail flyout is bounded to the available viewport, with its own scrolling
for long menu groups and a visible inset keyboard focus ring.
Expanded menu height changes immediately before pointer scrolling; only opacity
may transition. This avoids a moving scroll target during group expansion.

### Step 8 — modal mobile workspace navigation

At viewport widths up to 680px the shell uses a full-width workspace and
a separate overlay navigation drawer. The saved desktop collapsed/expanded
rail preference remains unchanged and does not hide mobile menu labels.
When closed the mobile navigation is not exposed to keyboard or assistive
technology; when opened the drawer is a labelled modal, with focus on Close,
contained Tab traversal and inert header/workspace. Escape or backdrop close
only the navigation without discarding form data; a successful guarded menu
selection closes the drawer, while a cancelled selection keeps it open.
Closing returns focus to the opener; resizing to desktop closes the overlay
and restores desktop rail focus/preference. The drawer scrolls within the
available viewport; passive notifications remain behind the open drawer
while warning/error notifications remain visible.

### Step 8 — mobile workspace tools and global search

At widths up to 680px the ribbon exposes a labelled Workspace tools button
instead of a non-interactive search icon and hidden branch control. The modal
contains the shared workspace search and, outside a case, the same permitted
branch options as the desktop ribbon. It uses the existing draft/pending-action
guard before submitting a search or switching branches; cancelled actions keep
the modal and current draft intact. Escape, Close or backdrop dismiss the
modal without discarding data. The workspace and ribbon are inert while the
modal is open, focus stays within it, and dismissal restores the opener
(or desktop search on resize). The profile icon retains the employee name
in its accessible label when the visible name is hidden.

A submitted workspace search exits case/lead context in the current branch,
clears stage, substage, date, product, subproduct and dashboard-metric filters,
and displays matching records in the application register. Search remains
limited to the existing branch and role-authorized records; there is no new
API, permission, cross-branch lookup or persistent search history. The modal
does not add a case-level branch-switch operation.

### Step 8 — responsive case-stage navigation

At viewport widths up to 1024px, the case workflow tracker is a full-width
grid of named stages, with the current stage highlighted and existing
completed/locked/query/rework indicators retained. A selected stage displays
its steps within the grid's flow, with a bounded scroll area for long lists.
Locked steps remain disabled with their existing reason. Escape closes the
step list and restores stage focus when focus was inside the workflow;
choosing an available step restores the originating stage button's focus.
Application history is available in the narrow tracker as well as the
expanded desktop panel. Moving between viewport modes dismisses stale step
lists without changing the employee's saved desktop panel preference.

At 680px and below, the shared application summary uses a wrapping two-column
layout with readable values; no fields are hidden by their position in the
summary. Stage/status and long values can wrap. The summary scrolls with the
page while the ribbon remains sticky. Existing case data, stage authorization,
return workflow and business rules are unchanged.

### Step 8 — responsive evidence review and stage-form regression

At up to 680px, the case Documents workspace stacks the bounded, scrollable
checklist above a full-width preview. Filenames and metadata wrap, review
actions remain reachable, and the selected preview button exposes its
pressed state. On 681–1024px the panes use fixed responsive proportions;
the desktop resize control is hidden through 1024px because its saved width
does not apply there. Above 1024px the existing desktop splitter and saved
width remain available. Preview is a labelled region: image and PDF elements
fit its grid track; unsupported file types retain their open-file fallback.
The collapsed desktop case rail stays inside its own column after resizing.

Pre-Ops document scrutiny at up to 680px wraps long filenames, rejection
controls, preview toolbar and remarks without horizontal page overflow.
The existing zoom, rotate and review decisions, document access, upload
rules and stage permissions remain unchanged. Wide tables and designated
scroll containers can still scroll independently.

Representative configured stage fixtures now check the case-position and
viewport contract at 390x844 and 680x900 in addition to the three required
desktop sizes. These fixture checks do not replace actual device, PDF
viewer, live database or vendor acceptance.

### Step 8 — Sanction customer acceptance action accessibility

For the current assigned Sanction acceptance user, each manual signed-PDF
input and disabled uploader attestation exposes its applicable visible
blocking reason through a unique accessible description. Reasons follow the
existing expiry, reviewed-original, document completeness, manual policy,
hash-bound attestation and physical stamp-reference predicates. Final
acceptance uses the shared guarded action with the current reason, including
missing copies, per-signer confirmation or signed-PDF verification, and the
existing test-signing gates. Once a gate clears, its description is removed
or replaced by the next applicable blocker. Explicitly denied Sanction
permissions and different assigned owners are distinguished in read-only
views; neither exposes acceptance write controls. No role grants,
authorization changes, provider calls, or changes to evidence/approval
predicates, request payloads or database schema are made.

### Step 8 — Sanction issuance and SignDesk start accessibility

Sanction issuance/re-issue, consolidated readiness and review rendering,
original-PDF import and identical-backup restoration, configuration refresh,
and UAT start/stamp refresh and saved invitation reload expose their
existing disabled prerequisites through visible accessible descriptions.
A selection locked to an existing execution or unavailable configuration
has its own reason. As inputs become valid the current reason is removed
or replaced by the next applicable prerequisite.

The Order + KFS UI and Customer Acceptance mirror the existing backend
assigned-owner check, including the legacy assignee fallback when no
workflow owner is pinned. Explicit branch permission remains required;
the non-owner can still review existing PDFs but cannot issue, import,
restore or verify. Lapsed/Expired are read-only in the post-sanction
workspace, matching the backend terminal-status guard. Final consolidated
issuance is blocked when a provider execution already exists, even if the
review-only readiness check returns ready. This mirrors the existing
server rejection and does not prevent viewing review copies. No provider
contract, authority grant, API payload, server-side policy, or schema
changes are introduced.

### Step 8 — Post-Ops agreement signing and clearance accessibility

Agreement generation readiness is requested only for the actionable,
non-consolidated Post-Ops Agreement Generation step. While a readiness
check is pending the refresh and generate controls explain the blocker;
refresh does not overlap a current check, and the server-provided readiness
message is linked to the disabled generation action. The existing document
generation endpoint remains authoritative.

For legacy and individually configured agreement signing, switching between
manual and MOCK invalidates the selected file and the current document's
signer, stamp and test confirmations. It does not affect already saved
signed evidence or other documents. Manual attestation and configured
signing actions expose the actual missing prerequisite. MOCK remains
test-only, with the existing server signing, integrity and policy checks.

Post-Ops clearance counts only non-satisfied, non-superseded pre-disbursal
conditions, matching the server. Superseded evidence stays in history;
it is not offered for completion. Only an open condition's authorized
owner or Admin may complete it, subject to the existing stage/owner
access. Signatures, mandate/fallback and remaining condition blockers have
specific visible accessible reasons. The server still verifies all documents,
evidence, signing policy and clearance prerequisites before advancing.

### Step 8 — QC checklist, rework and independent approval screens

The QC checklist shows the server-provided required checks, confirmed count,
and current blocker. Pass requires all checks confirmed and explicit remarks;
unchecked items are a rework decision, not an incomplete pass. The officer
must select a configured supported Post-Ops target and active reason, with
remarks. The request records a Boolean for every configured check and passes
null target/reason for an all-confirmed checklist. Block submission until the
existing Post-Ops clearance and case-query gates are met and the checklist
officer differs from the pinned workflow owner.

Rework options are limited to the existing server-supported sequence.
Agreement generation/verification/eSign targets are disabled for a
consolidated Sanction-signed pack; rework at or before eNACH is disabled
when a successful non-MOCK mandate requires reconciliation. Display
these restrictions rather than creating an alternate signing path.
The Rework view is a read-only record of the saved QC outcome, checks,
reason, remarks and returned step. Actual correction occurs in Post-Ops.

QC Approval displays the recorded checklist evidence and requires PASSED
status, a recorded evidence hash, cleared queries, explicit remarks and
a checker different from the workflow owner, Post-Ops maker and checklist
maker; Super Admin cannot approve. Server-side evidence hash equality,
authorization, configuration, transitions and rework invalidation remain
authoritative. This UI increment does not implement or alter an eventual
same-owner QC policy; the current backend rejects same-owner checklist
submission and independent approval remains mandatory.

### Step 8 — Disbursal bank verification, request, approval and payout

The bank verification checklist uses domain-specific accessible validation
before Save: the known non-production MOCK payout configuration, recorded
independent QC approval, cleared queries, valid account field lengths and
active override reason for a non-verified decision. The existing backend
still checks the separate bank MOCK configuration, actual result/threshold,
override authority and evidence. The shared checklist's optional domain
blocker leaves other verification domains unchanged.

The Disbursement Request displays the approved NET amount and verified bank
details as read-only and uses these same values in its request. No edited
beneficiary can be submitted without authorized correction. Payment modes
come from the first approved inclusive amount band, using exact comparison
of ordinary decimal monetary values rather than binary floating point. If
the policy or matching band is absent, the action explains the blocker.
Date, remarks, independent QC, MOCK configuration, query clearance and
prior successful/uncertain payout barriers mirror existing server gates.
The server retains final authority for branch calendar, fee acceptance,
amount routing, and current evidence.

Disbursement Approval shows the pending maker/proposal and requires an
independent authorized checker, recorded QC and matching net/bank evidence,
cleared queries, explicit comment, and active rejection reason if rejecting.
The server continues to confirm effective authority, approved team and
proposal equality. The payout screen permits only the existing authorized
MOCK execution with recorded approval, matching request/idempotency key,
proposal hash present, recorded QC, verified matching net/bank evidence,
cleared queries and remarks. The server remains responsible for hash
equality, final schedule, reconciliation and idempotent submission.
Pending/timeout/success cannot create another payment; successful payment
output generation/event publication retry remains a separate action.
Read-only account reference display is masked. No actual bank/provider
transport, business policy, authority or schema changes.

### Step 8 — Credit and Pre-Sanction final screening increment

Credit case state is scoped to the application identifier: switching cases
unmounts the previous drafts and prevents a late response from displaying
the previous case's evidence in the new one. Recommendation and deviation
decision controls explain the applicable prerequisite through a linked
accessible description. Recommendations require explicit 2–1000 character
remarks and an active configured rejection reason for rejection, selected
from the server-provided options rather than a browser prompt. Current
non-approved deviations are not considered complete. Existing assigned
analyst, routing, checker and server policy gates are retained.

Pre-Sanction Conditions Review requires at least one complete valid
condition and explicit 2–1000 character remarks, consistent with the
existing endpoint. Masters template values are read-only and resolved from
the active configured template; additional conditions can be removed from
the unsaved draft. Super Admin visibility alone does not confer the
Pre-Sanction write role; read-only views explain why submission is absent
and display recorded conditions. No new business policy, database schema,
authority or external service integration is introduced.

Step 8 verification is incremental: automated screen fixtures establish
coverage across the principal stage workspaces, not every possible product,
role, data combination, disabled control or physical device. Windows/MySQL,
actual provider and legal evidence, exhaustive accessibility and end-to-end
acceptance remain separate work.

### Step 8 — Credit Approval decision recovery and Application readiness

The Credit Approval screen separates delegation errors from decision
errors. A failed delegation lookup/save cannot retry a final approval.
A failed approval response requires a fresh case check before a new
explicit decision; refresh is a read operation, not a duplicate approval.
After a successful decision, the submitted approval level remains blocked
while refreshed state is outstanding. Decision drafts are reset when
the pending approval level changes.

Actions use the pending Credit Approval step, effective case role, existing
maker/checker independence and known CAM/recommendation/deviation
prerequisites. Decision remarks and sanction validity must satisfy the
existing endpoint bounds; active rejection reason selection and send-back
target are validated. Delegation requires an eligible listed employee,
valid date range and reason. Terminal/current-stage and role-denied views
are read-only. The server remains authoritative for delegation, approval
chain, amount routing, current policy, locks and idempotent LAN issuance.

The Application case-shell Sales Submission action links its disabled
state to the server readiness registry result or readiness availability
error. No new readiness rules, role/approval policy, backend, migration
or provider behavior is introduced.

## Confirmed ten-step delivery — Step 9: Premium Login Redesign (2026-12-31)

Dharani accepted Step 8 conditionally and authorized Step 9. The remaining
Step 8 Windows/MySQL, exhaustive role/product/device/accessibility and
actual provider/end-to-end checks are carried forward, not marked passed.

The employee login is a dedicated responsive view, using the existing
Ayodhya Finance logo, original orange brand accent, navy brand panel,
and a compact, high-contrast light sign-in form. The brand panel collapses
to a single-column composition on narrow screens; the form can scroll on
short displays without horizontal overflow. Decorative motion and spinner
animation are disabled under the user's reduced-motion preference, with
static loading text retained.

The existing named identifier and password inputs, required validation,
username/current-password autocomplete and `POST /api/login` contract
remain unchanged. Password is masked by default, can be revealed or
hidden through a separately labelled keyboard-operable button, and is
masked on submit. Caps Lock information is linked to the password field
and updated via keyboard events with a polite live announcement. Pending
submission locks repeat form submits and preserves the entered credentials
only in the existing browser form; no credential persistence is added.
Session restoration displays a dedicated loading state without credential
entry or workspace access until the server validates the cached session.

Login failures retain the existing API feedback, field validation,
persistent toasts and blocking dialogs/references, with safe inline error
copy also visible on the login form. Session expiry and redirect/authorized
branch behavior are unchanged. No password reset, MFA, new authentication
route, token/cookie change, backend policy or deployment is introduced.

## Confirmed ten-step delivery — Step 10: E2E testing and defect resolution (2026-12-31)

For the local isolated MySQL E2E runner, obtain the loopback MySQL
connection settings from the local environment, then create a child-only
test configuration. Allocate disposable schemas and temporary legacy/private
document roots; disable dotenv loading in child processes and remote S3
storage, remove inherited provider credentials/URLs, explicitly select
MOCK for all supported adapters and LOCAL/MOCK SignDesk, disable UAT and
production SignDesk environments, and generate fresh session, employee
and encryption secrets. Do not change the existing development setup
or its document storage. Migrations, repeated seed, synthetic application
fixture and Playwright share this isolated environment. The live browser
suite uses one worker because its cases share mutable seeded master
data; fixture-only tests retain two workers.

At payout, a definitive failure may follow the existing independently
approved retry path. PENDING and TIMEOUT must retain the original
idempotency key and reconciliation state, must not resubmit a transfer
on replay, and must block replacement requests and completion outputs.
The actual HTTP routes are exercised against SQLite with synthetic
fixtures and mock integrations; no change to payout policy or transport.
The legacy case-list GET route has a single registration with unchanged
branch authorization and response, and PAN metadata retains the previously
effective field mappings.

These checks are incremental acceptance evidence, not completion of
Step 10. Genuine lead-to-payout MySQL execution and the full scenario
matrix, manual role/device acceptance and approved provider/legal evidence
remain separate gates. No UAT or production deployment.

### Step 10 — automated isolated MySQL acceptance gate

Retain the existing Windows checks job. Development push and pull-request
CI additionally schedules an isolated Ubuntu browser job with a disposable
MySQL 8.4 service, dynamically mapped host port, read-only repository
permissions and no repository secrets. The job installs the existing
Python/Node dependencies and Playwright Chromium, then invokes the same
`python -m scripts.local_los e2e` lifecycle used by the local Windows
wrapper. The service password is a synthetic CI-only value. Test schemas,
document roots, provider mock mode and cleanup remain controlled by the
runner; no development or production database is connected. The job is
time-limited and any migration, seed or browser failure fails the job.
Existing fixture tests and real-MySQL browser tests remain distinguishable
in the run output. The pipeline does not deploy the application, issue
real mandates, sign actual documents or make payments.

The job verifies the existing executable test inventory, not a blanket
complete lead-to-payout acceptance or Windows MySQL verification.

### Step 10 — Application document upload accessibility regression

The Application Documents checklist action selects its approved document
type and brings the associated upload form into the scrollable workspace
away from sticky case headers. Keyboard focus moves to the file input;
a cleared/empty field-error entry must not restore focus to the selector
or override that scroll. Actual nonempty field validation errors retain
the existing error-focus behavior. Read-only and in-progress upload
controls retain their existing guards, and document types, party scope,
upload validation and review authorization are unchanged.

The desktop acceptance checks exercise the visible checklist action at
1366x768, 1536x864 and 1920x1080 with expanded navigation, expecting
the selected type, viewport-visible document/file inputs, file input
focus and an actionable selector (not obscured by sticky UI). The
workspace may scroll; resizing alone does not imply a fixed page scroll
position. The actual MySQL browser workflow retains its document mapping,
upload, submission and evidence review assertions.

### Step 10 — restore generated-document operations within one Documents master

The Step 3 single Documents navigation destination remains. Within it,
Upload requirements continues to manage customer/document catalogue
metadata. Authorized ADMIN/SUPER_ADMIN users additionally have Generated
PDF rules and Template library sections backed by the existing document
workflow configuration and template APIs; no separate legacy menu items.
Read-only/non-admin catalogue access does not expose these editors.
Switching within Documents preserves in-progress rule edits; Refresh
template choices reloads approved-template candidates without replacing
the edited rules. Template library uses existing draft and different-Admin
approval routes for legal content; configured rules retain independent
maker/checker approval. No automatic mapping, approval, template content
creation or conversion of earlier signed cases. Diagnostic messages point
to Masters > Products > Documents > Generated PDF rules.

Rules for earlier split execution and post-disbursement outputs remain
distinct from the fixed consolidated Sanction original pack, which reads
approved template sections by code and language, validates actual signers
and stamp evidence and hands off completed manual copies to eNACH rather
than generating another agreement. Restoring editor access does not
certify legal wording or make a missing approved template available.

The actual MySQL application acceptance fixture must enter an audit change
reason when modifying the prefilled registered borrower section; verify
persisted data after autosave, retaining existing authorization and
change-audit requirements.

### Step 10 — acceptance evidence boundaries and outstanding inputs

CI may report the isolated MySQL migration/seed/browser inventory green
without certifying a continuous real-DB lead-to-payout workflow. Distinguish
actual server/database browser execution, fixture-response UI tests,
SQLite API regressions, and authorized vendor sandbox acceptance in
release evidence. Demonstrate real-DB synthetic stage transitions and
maker/checker/failure paths without bypassing authorizations or making
external provider calls. Do not reuse historic signed copies as approved
blank templates or convert existing cases automatically. Actual legal
acceptance requires the approved blank LD-14 and declared field/conditional
mappings, corrected approved Kotak form and option mapping, and the
current approved SignDesk/Easebuzz sandbox interface contracts before
their corresponding integrations can be certified. Store no credentials
or actual customer documents in source or CI. Step 10 does not authorize
UAT or production deployment.

### Step 10 — Pre-Ops Credit handoff fail-closed guard

For Query Clearance, resolve the configured Credit destination before
recording the step complete. PASS continues to the configured Credit
entry step. Legacy workflows explicitly containing Deviation Review
retain existing REFER/FAIL routing. In the CAM-first workflow
(migration 0036), Deviation Review has been replaced by Deviations,
which requires a submitted CAM and independent approval. Until the
Credit policy owner confirms the non-pass screening-to-CAM/deviation
handoff, return an actionable conflict rather than falsely recording
clearance or skipping mandatory CAM. Preserve the screening decision;
do not weaken the eligibility gate or synthesize a deviation approval.
This increment does not change the separate transition transaction or
other screening, eligibility, or authorization policies.

The isolated KYC practice acceptance test uses the actual HTTP API with
seeded PREOPS/SM identities and synthetic manual KYC evidence, checks
consent, all four checks, mismatch blocking, progression to Screening
and read-only enforcement. It is distinct from the lead-to-Pre-Ops
case; no provider credential/use, and no claim of a continuous
end-to-end lead-to-payout run.

### Step 10 — modern Credit screening referral routing

The subsequent user instruction to continue was interpreted as general
assent to PASS -> CAM, REFER -> CAM with independent deviation review,
and FAIL -> hold/reject only under approved policy. For CAM-first product
workflows, modern PASS and REFER enter CAM; FAIL stays at Query Clearance
with a clear hold/conflict (no automatic rejection or terminal state).
An unknown/missing screening decision also blocks. REFER needs both CAM
and Deviations configured. Existing explicitly configured legacy
Deviation Review destinations retain their previous behavior; they are
not automatically converted.

The modern referral marker is written in the same database transaction
as Query Clearance completion and stage move. Recheck the case step,
blocking queries and prior screening evidence under the transaction
before updating; a failed stage move rolls back completion and marker.
For a marked referral, the actual stored screening outcome contributes
the server-owned PREOPS_BUREAU_REFERRAL eligibility failure in CAM
preview and submission, even if a later manually assessed bureau score
or other eligibility result passes. This is a workflow guard, not a
replacement for existing bureau score/approved eligibility calculations.
The type is BUREAU, not selectable as another cheaper authority;
require the existing active deviation reason/mitigant, approved
deviation matrix and independent checker, with recommendation/final
approval blocked until that current-CAM referral is approved. No default
threshold, approval authority, or legal/provider configuration is seeded.
Existing unmarked historical Credit cases are not retroactively restaged.

The isolated practice case extends to a mock retry/REFER screening,
dedupe review if necessary, actual query raise/respond/clear gates and
CAM handoff; the actual-DB test uses synthetic inputs and no provider
transport. A separate SQLite real-route test covers CAM preview/draft,
wrong-type and missing-authority denial, independent approval and
recommendation progression. Hosted real-MySQL full CAM approval and
continuous lead-to-payout are still pending.

### Step 10 — Pre-Sanction to Sanction workflow handoff

Completing Conditions Review requires the existing authorized
Pre-Sanction role, unchanged valid condition input, the current case
stage/step/status/assignment under lock, no outstanding OPEN, RESPONDED
or REOPENED queries, and the configured Pre-Sanction → Sanction edge.
The condition revisions, completion state, history, new stage and
pending allocation event commit together. Clear the old assignee at
stage entry: the existing allocation worker selects an eligible
Sanction owner or leaves the case for allocation review. It must not
inherit a Credit/Pre-Sanction owner by accident. No change to condition
content policy, final Credit authority, or maker-checker rules.
The new isolated DB acceptance test uses the seeded CM approval case
and the existing synthetic authority matrix via the normal policy
checker; it asserts no LAN before approval, one LAN on approval/replay,
locked terms, query gates, and the configured Sanction owner. It stops
at Sanction Decision, not approval, document issuance or signing.

### Step 10 — Credit Approval read-only visibility

The Credit Approval case page may display the approval chain,
recommendation and terms to an already authorized case viewer without
requiring access to the separate personal approval inbox. Request and
render that inbox only for session roles admitted by its existing API:
CREDIT_MANAGER, REGIONAL_CREDIT, CHIEF_CREDIT_OFFICER, ADMIN, SUPER_ADMIN.
Discard stale inbox responses when changing case, employee or inbox
eligibility. Preserve genuine authorized inbox errors and retry controls.
Branch access, delegation, maker-checker, and final decision authority
remain server-enforced and unchanged.

The isolated final Credit acceptance negative check uses the seeded
analyst CAM maker, not SUPER01 (also seeded with CREDIT_MANAGER in
branch 1). The test must verify both inbox and final-decision denial
without expanding roles or changing production policy.

### Step 10 — Final Personal Loan approval and durable allocation

The original Personal Loan default remains unchanged: final Credit approval
issues the immutable LAN and proceeds directly to Sanction Decision, marking
Conditions Review Skipped. Configured products with valuation/legal
Pre-Sanction steps retain their existing route. Do not force a Personal Loan
into Conditions Review for an acceptance test. The earlier Step 10 conditions
review scenario remains applicable only to a case that actually enters that
stage.

The final approval/LAN transaction now clears the previous stage assignee
and writes one pending allocation event for the resolved actual target stage,
with Credit as source, together with stage/history and LAN. Reuse the existing
post-response allocation worker. If immediate allocation is unavailable,
the saved event remains pending, and a Credit owner is not inherited as the
Sanction operator. Replayed identical allocation-event keys must not reset a
new stage owner. Existing configured team eligibility, approval matrix and
maker-checker gates remain unchanged.

### Step 10 — MOCK eNACH ownership and fallback evidence

Only the assigned workflow owner may register, refresh or request fallback
for a test mandate. Legacy cases without a pinned owner still require an
actual current assignee matching the caller; unassigned cases do not permit
these writes. A pinned owner must also match the current assignment. Recheck
ownership after locking workflow state and the case. The independent checker
retains the existing branch and authorized role gates and cannot be the maker.

PDC/SI fallback requires a failed MOCK mandate with the current signed EMI,
schedule digest and the verified KYC account suffix where available. The
request account suffix must match the failed attempt; bind the request to
its reference, EMI, schedule digest and masked suffix. At approval compare
that saved binding with current failed evidence before advancing. Old pending
requests without a binding cannot be approved; an authorized independent
checker may reject them and the owner may submit a fresh request. Rejection
must still recheck workflow state/assignment and may resolve a pending
request even when a query is open. Existing approved historical records are
not rewritten. No new vendor transport, legal document, insurance or
production behavior is introduced.

### Single Sanction signing screen (Personal/Employee Loan)
Both the document step and the active Customer Acceptance step use the same
compact generation/review/upload screen. No product document mapping is
required. Agreement includes KFS; already issued separate KFS remains in history.
Insurance is issued only when applicable. The actual Customer Acceptance
authorization, expiry, query, locked fees, schedule, original PDF digest,
signer and stamp validation remain authoritative. Physical signing uses the
existing attested upload endpoint and automatic acceptance; a blocked
transition can be retried with the current saved evidence. Accepted or
in-progress legacy signed/vendor cases retain their existing workflow.
Consolidated eSign stays disabled with a reason until provider support is
verified; no simulated signatures are represented as real.

For code-owned approved sources, release engineering may package
`backend/app/modules/documents/fixed_formats/EN/manifest.json` and the Telugu
equivalent with reviewed blank legal files alongside each manifest. Release
manifest fields: positive integer `version`, company `approval_reference`,
and a `sections` array with `code`, `title`, `file`, `sha256`, and
`required_fields`. Required agreement codes are LD-01, LD-02, LD-03, LD-04,
LD-05, LD-14 (prefix ABFPL/PL/); include LD-06 for guarantee and KOTAK/MEMBERSHIP
for insurance when applicable. Insurance PDF entries also require the complete
`pdf_field_map`; HTML insurance requires explicit insurer replica approval.
Only company-approved release assets may be installed; no sample customer
data, unreviewed legal text or secrets. Source bytes and mapping metadata
are bound to the issued section identity. Invalid or partial installed
releases fail closed; when no release is installed, new consolidated issuance
is blocked. Existing issued documents remain valid. Existing saved case values
and all validation still apply. No legal format approval is implied by this
code change. No actual approved release payload is included in this commit.

### Final compact Sanction control
For new Personal/Employee Loan consolidated issues, both the document view and
actual Customer Acceptance show the same two-row table: Loan Agreement
(including KFS and repayment schedule) and Insurance (only when elected).
The single Generate Sanction Order button is always available to the authorized
operator for an active unaccepted issue. It regenerates from approved terms
and current case data with an audit reason; prior originals and signed files
are retained, not overwritten. If a signed upload exists, regeneration requires
operator confirmation. No separate-KFS choice or additional re-issue toggle is
shown. The historic separate-KFS issue remains visible until replaced; other
legacy active signing cases are preserved.

Original PDF review is a single explicit in-place attestation after the
operator has checked all issued originals against approved terms. The API
records the existing review with the exact original hashes. Physical signing
and stamp attestations are still required per document before upload. No
independent second review screen and no SignDesk dependency for manual signing.
All required signed uploads trigger the existing acceptance gate and Post-Ops
transition. When a data revision differs from the issued pack, display Outdated
and reject review or upload until fresh generation. Rejected or superseded
signed/original hashes in the case-document repository cannot be re-uploaded
as fresh signatures even if the previous issue was cleared by a data correction.
Consolidated provider signing is not enabled until the vendor execution
contract and approved form/positions are verified.

### LAP source prefill review (non-issuable)

Keep LAP and Personal/Employee formats separate. The local review utility in
scripts/review_lap_prefill.py reuses the LOS saved document context, with explicit
local development/test environment, active administrator, LAP product and locked
fee snapshot checks. It binds only inspected, source-specific occurrences, leaves
unconfirmed placeholders and manual evidence untouched, and writes private
review-only HTML and status inventories (not an issue template). Insurance sample
controls are inventoried without copying sample values or selecting consents.
No workflow, legal approval, signed PDF, provider, or maker-checker gate changes.
See docs/LAP_DOCUMENT_FIELD_MAPPING.md for per-document gaps and local commands.

### Personal / Employee Loan final format readiness (2027-01-01)

The active Sanction screen remains one Generate Sanction Order action, one
signing-method selector and two document slots (Agreement including KFS, and
Insurance when opted in). Show actual rendered PDF page counts. New consolidated
generation must use the reviewed, immutable release-owned formats; absence of
that release blocks preview/readiness/issuance with a plain reason, not a silent
fallback to older template-master content. Existing issued originals and signed
copies remain linked to their original evidence and are not migrated or altered.
Earlier separate KFS issues remain visible for history and completion.

The private prefill review CLI supports PL and LAP independently. It counts
reference PDF pages without copying their content, and binds only inspected
blank Word occurrences to saved case data. Future payout evidence, signature
lines and consent selections are not inferred. Review output is not issuable.
No fixed page count is asserted for a different case/party configuration without
approved final source pagination. The user confirmed the supplied 72-page reference structure as the baseline;
pagination may change with case data. No additional page is invented. The final blank agreement and insurer-approved
form, field binding review and provider execution contract remain release gates.

### Branch ownership

LOS workflow fixes and shared LOS changes are published to development. LMS-only
work belongs on lms; the entire LMS branch is not merged to apply a LOS fix.
Existing development eNACH owner, QC and disbursement maker-checker controls
remain in force. No branch history is rewritten and no UAT/production deployment
is implied.

### UI modernization — approved Ayodhya enterprise reference (2027-01-01)

Design scope is presentation across all existing modules, not a rewrite. Use
navy #071E3B only for the global navbar, orange #FF5100 and gold #FFC247
branding, light #F8FAFC workspace, white cards, #EDF4FA section headers,
#14243C primary text, #64748B secondary text and #D8E2EC borders. Status
colors: #16803D, #D97706 and #DC2626. Centralized Inter typography,
tabular financial figures, visible focus and reduced-motion support.
Darker orange #C43D00 is used for white-text actions and accent text
to improve contrast.

First increment: shared theme, role-filtered module shortcuts, compact
case summary and horizontal case-stage tracker with expandable detailed
workflow, and dynamic intake readiness using existing server validation
items. Retain the existing draft, stage, query, document, approval and
navigation guards. No invented counts, permissions or routes. The current
development branch contains JSX (not a configured TypeScript project).
Keep existing libraries and stack. LMS branch integration is not part of
this increment; Collections/Accounts/MIS availability and route inventory
must be confirmed before claiming full cross-module acceptance. Existing
Agreement/Insurance logic stays deferred.

#### Reference layout refinement

The primary loan header places case title, application identity/status and
customer name adjacent to amount, product and branch metrics; secondary
metadata (sourcing, tenure, stage and origin)
remains in the existing More application details disclosure with sourcing
actions unchanged. Customer and loan identifiers stay visible as concise identity metadata. Horizontal stage nodes and history/return utilities
occupy compact rows; existing detailed accordion is retained. Intake and
legacy case shells use the same presentation. Application Borrower view
shows a read-only supporting-document summary linking to the existing
Documents screen and existing server-driven Application readiness. Pre-Ops
uses its existing per-step readiness response (not Sales readiness);
each step's current readiness context is labeled. No percentages are
invented during missing/loading/error states; no new eligibility or
document approval rules are introduced.

#### Employee sign-in alignment

Sign-in and session restoration share the authenticated application's navy
top header, existing company logo, gold wordmark, light workspace, Inter
typography, compact bordered card and pale-blue section surface. Use the
same contrast-safe orange primary action and visible keyboard focus.
The supplied visual reference depicts a loan detail screen, not sign-in;
the two-column desktop sign-in composition adapts that design language,
with stacked panels on narrow screens. No unauthenticated module links
are exposed. Preserve the existing identifier/password form contract,
password visibility, duplicate submission guard, error handling, Caps
Lock hint and server session restoration; no authentication or RBAC
contract changes.

#### LOS dashboard reference refinement

Use a shared enterprise dashboard card, compact date/branch/product/sub-product
controls, explicit refresh/reset, accessible graph/data toggle, proportional
stage bars and a recent-application table. Figures are derived from the
existing authorized case list plus accessible unconverted leads, deduplicated
before product filtering. Current record state is grouped by creation date
in IST; these are not historical stage-event statistics. Card counts and
register drill-downs share the same predicates. Disbursed means explicit
Disbursed status or Disbursal / Completed (the payout-success transition),
not the pending Disbursal queue. Unknown/unavailable bureau, RTD, insurance,
partner and query counts are displayed as unavailable, not zero; do not
invent approval requests from non-draft cases. The existing approval inbox
and query workflows are unchanged. Branch performance is scoped to the
selected branch, not an unsupported cluster aggregation. Credit Analysts
retain their assigned-only workspace. No API, database or authorization
contract changes. Historical event metrics, aggregation across authorized
regions/clusters, actual approval/query reporting and Excel export remain
separate reporting requirements.

#### Stage-specific loan detail navigation (01 January 2027)

The eight-stage horizontal tracker is a status and stage selector, not a
flyout or duplicate accordion. Display configured substeps inline beneath
the current workflow position (for example CAM/Deviations/Recommendation/
Credit Approval for Credit and Sanction Decision/Sanction Order + KFS/
Customer Acceptance for Sanction). Query remains an independent action.
Show common applicant data tabs only when inspecting Application, Pre-Ops
or Pre-Sanction with an eligible intake/Pre-Ops/Credit/Pre-Sanction/Post-Ops
or administrative role. Credit and Post-Ops may inspect eligible earlier
data stages without mounting other roles' operational workspaces. Restrict
operational navigation by role and case branch assignments from session
stage_roles; preserve existing admin visibility. Future stages remain locked.
After handoff, an employee without the new stage's role sees its position and
an explanatory notice, not its workspace or API request. Existing server
assignment, authorization, stage transition, edit, maker-checker and document
generation rules remain authoritative; no API or schema change. Historical
step evidence retains its original verification semantics.

### Approved reference refinement — compact LOS case chrome
The case breadcrumb uses LOS / Loan Applications / actual application ID.
Keep the actual workflow position and historical inspection context visible in
a compact line and the administrative read-only notice compact; do not
suppress permissions or recalculate stage status for appearance. Use the
approved navy, orange, gold, light workspace, section and border tokens;
active module text is white at a large bold size, active tab text uses an
accessible darker orange with the brand-orange underline. Stage labels have
explicit text contrast even on selected and blocked nodes. Shorter visual
common-data tab labels retain the full accessible name and existing tab keys.
Retain all actual customer/product/branch data, actions, and stage-level
authorization. Do not display unavailable modules or substitute a fabricated
logo. The supplied reference indicates a transparent brand mark not present
in the repository; retain the existing approved company asset pending supply.

### Fixed Sanction issue readiness
The Personal/Employee Loan signing screen checks consolidated issuance readiness for the
current case and language automatically. Generate Sanction Order is enabled only when
the server reports both readiness and execution enabled. If the reviewed legal release is
absent, the server's plain-language reason is shown beside the disabled action. Refresh
readiness checks again after release installation or data correction. The actual issuance
endpoint still revalidates the approved fee snapshot, schedule, release, signing requirements,
and evidence. No template-master setup, draft fallback or approval bypass is introduced.

### Sanction-to-Disbursal guided handoff

For Personal/Employee consolidated cases, the accepted Agreement and optional
Insurance are reused in Post-Ops. The next active step is eNACH; no separate
agreement generation or signing is required. Each Sanction-to-Disbursal screen
shows its actual current step, one next-action instruction and responsible
role. An available shortcut respects the role-scoped stage navigation; a
restricted stage remains inaccessible. Query clearance takes precedence over
the next action. Existing owner, authority and maker-checker rules are unchanged.

Before a new payout transport attempt, recheck current consolidated acceptance
against both original and signed document rows and stored bytes, including
case revision, insurance election, original hashes, required signers, verified
stamp reference and page-count evidence. Use the same validation as Post-Ops
clearance; missing or rejected evidence blocks payout without incrementing
the attempt or publishing events. Successfully paid or uncertain existing
attempts replay their recorded status instead of attempting another transfer.
No actual payout or vendor signing is enabled by this change.

#### Return-to-earlier-step presentation
For authorized users, expose the return action beside Application history.
Use a native modal dialog centered in the viewport rather than a fixed form
inside the case rail. Its entire body must be scrollable at short heights;
select the earlier step and enter the existing mandatory reason. Cancel or
Escape closes without submitting and returns keyboard focus to the trigger;
an in-flight submission cannot be dismissed. Keep existing eligibility,
target, reason validation and return API unchanged. Preserve actual case
stage and role-scoped tabs. Long application identifiers and case metrics
must remain inside the page width at both desktop and narrow viewports.

#### Compact employee and post-sanction workspaces
Employee masters must prioritize the searchable directory and its filters.
Create and Edit open the same compact responsive native dialog; close and
Escape discard unsaved input, restore focus and are disabled while saving.
Preserve existing field requirements, employee create/update contracts and
role/branch approval boundaries. Use new-password autocomplete metadata for
the initial/replacement password instead of suggesting sign-in credentials.
Do not show retained loan breadcrumbs or case-only notices on organization
masters.

Sanction, Post-Ops, QC and Disbursal detail screens combine step status, TAT,
next action, responsible role and permitted current-step shortcut in one
compact strip. Do not repeat application identity already in the case summary.
Prioritize the actual document table and working controls with compact
headings, aligned inputs and status indicators. Preserve missing source
warnings, outstanding query blockers, signing guards, and all actual
workflow permissions and status values. Do not invent completion percentages.

#### On-demand case information
Where the generic case fee breakdown was previously shown, put a compact
Fee breakup action in the existing workflow-position bar. Its read-only
dialog preserves current estimate versus locked acceptance, gross and net,
all charge rows, base/GST/total, total fees and APR. Preserve the original
visibility rules and separate maker-checker fee-change action.
Credit and Conditions Review headers show owner, TAT, priority and applicable
step state compactly. Step details opens the remaining case identity,
assignment date and due-date information. Native detail dialogs support
Escape, focus restoration, responsive bounds and internal table scrolling;
opening/closing does not reset working forms or alter approval guards.

#### Compact internal query workspace (UI-15)
Keep the Query tab independent of workflow sub-stage tabs. Show the actual
query list first, with pending (not cleared) and total counts, status and an
empty state. Raise query opens a compact accessible modal; the canonical
case Query tab also uses a modal for Respond. Application and Pre-Ops query
creation use the shared modal. Retain the existing fields, assignment roles,
links, due dates, validation, permissions, and API payloads. Preserve the
entered draft on failed save, prevent duplicate submissions while saving, and
close on confirmed save or explicit cancellation. Restore focus on close;
support Escape and responsive two-column/one-column form layouts. Existing
clear/reopen actions and backend authorization remain unchanged.

### Private insurance layout review

The source-review utility can now preserve the supplied HTML form's visual
structure in a non-issuable private preview. Existing case mappings fill only
available values; supplied sample input values, checked defaults, scripts,
external images and links are not retained as active content. An unavailable
logo is identified. No insurer approval or document-release authorization is
inferred. The issue gate, signed evidence and product/stage workflow stay intact.

#### Case Query as an overlay action (UI-16)
Supersedes the UI-15 full-page query list placement. The independent Query
action in the workflow tabs and existing case navigation opens a responsive
modal on top of the current work screen, never a separate page or inline
query-list panel. Counts, query list, empty state and query actions are
inside the modal; no query block takes up the working canvas when closed.
Keep the current sub-stage and entered draft in place, restore focus on
close, and support Escape (closing only the topmost dialog). Preserve the
existing intake read-only restrictions and backend permissions, request
payloads and validation. Refresh Pre-Ops and Post-Ops readiness after
successful query updates without navigating away.

### Sanction document prefill — database sources

The document context exposes the saved loan purpose, normalized borrower contact
aliases, public company identity from the effective policy, and the exact
approved insurance plan selected by the recorded opt-in election. It never
selects a policy or plan option from the filled sample. The HTML renderer accepts
the built-in `schedule.repayment_table` placeholder: calculator instalment rows
are validated and rendered as a printable table, with no invented calendar
dates. Ordinary values remain escaped. The private PL review maps additional
purpose and insurance-policy fields. Approved fixed-format release content and
all existing issue and signing gates remain required.

#### Direct Raise query toolbar action (UI-17)
Supersedes the UI-16 two-click creation flow. Place the compact orange
Raise query button directly on the right of the workflow sub-stage tabs.
One click opens the existing query creation form, without opening the
query-list modal first. Show Query history with a count only when records
exist; preserve response, clear, reopen and blocker-driven history access.
Keep the selected work screen, drafts, role restrictions, validation,
request mappings and server readiness refresh unchanged. Both the intake
and main LOS workspace use this pattern.

### Consolidated Sanction-to-Disbursal regression contract

Readiness and final issuance check the same checker-approved repayment
schedule; an outstanding case query also disables final issuance. Review PDFs
remain non-issuable and the release hash/approval gate is unchanged. After
manual acceptance, the payout and downstream boarding events use the signed
agreement's frozen schedule rather than recalculating accepted terms. The
consolidated agreement party manifest supplies borrower, each co-applicant and
each guarantor (including their distinct party keys), rather than collapsing
parties to the legacy single-role data. Unsigned post-disbursement rendering
recognizes identified guarantors in the current party list. The legacy single
guarantor field and existing independent QC/disbursement approval gates are
retained.

#### Floating workflow status (UI-18)
Supersedes the full-width status/guidance strips from UI-13 and UI-14.
The ready-to-work Credit, Pre-Sanction, Sanction, Post-Ops, QC and
Disbursal screens use one shared 44px floating step-status control at the
bottom right. Its icon and colour communicate the existing step/TAT state,
not a new approval or readiness rule. Hover or keyboard focus expands
the control into a compact rounded rectangle; click/tap opens a bounded,
accessible details dialog with the existing status, assignment, TAT,
priority, next action and role information where applicable. Preserve
authorized navigation and focus restoration. No full-width status row
is reserved. Keep mandatory workflow prerequisites, read-only warnings,
validation failures and actual action controls visible on the work screen.

### Installed sanction format preflight (2027-01-02)

The release-owned format loader reports all known missing/invalid legal
sections in one blocked response, including missing source files, source hash
mismatches, duplicate section codes, required metadata, review-only sources,
unmapped Word bullet placeholders and insurer mapping/replica approval checks.
It never returns partial approved content or falls back to template masters.
Case readiness collects missing dynamic fields across applicable sections
before final issuance. The read-only administrator command
`python -m scripts.check_sanction_formats --language EN --insurance --guarantor`
checks the installed English release including both conditional documents.
Omit conditional flags for loans where they are not applicable; use TE for
Telugu. This is a source integrity and coverage check, not legal approval,
case readiness or vendor verification. No format files are synthesized.

#### Application history overlay (UI-19)
The Application history action in the workflow tracker opens a read-only
dialog rather than selecting a history screen. Use the server-returned
movement records (including recorded timestamps, employee IDs, status
changes, remarks and durations) or the authorized intake Timeline records.
Keep the current step, tab and draft mounted. Provide local search over
the existing record values and matching counts, a bounded table scroll
area, a compact empty state, and Escape/close with focus restoration.
The configured intake Timeline permission remains unchanged, and the
product-configuration read-only fallback retains its history access.

#### Compact read-only access and customer correction test OTP (UI-20)
The case-view-only notice uses a top-right floating eye action instead of a
full-width banner. It does not replace existing section/step authorization
or mandatory blockers. Hide it for the current authorized officer; expand
the label on hover/focus and show the explanation on click. Credit is a
workflow-step workspace; common application data tabs are visible only
when inspecting Application, Pre-Ops or Pre-Sanction and the existing role
permits inspection. Post-Ops and Credit staff can still inspect these
earlier stages. The Raise query action uses a stable outlined style and
gentle scale interaction instead of a filled hover background.

Customer-data corrections on Application, Pre-Ops and Post-Ops section
save routes support opt-in synthetic OTP testing. The backend validates
the configured six-digit code before mutation, in addition to existing
role, branch, assignment, change-reason, stage, and loan-term locks.
First entry and unchanged saves do not require a test OTP. Set
`CUSTOMER_EDIT_TEST_OTP` only in an explicit local/development/test
environment with synthetic data. The value is never part of saved
section payloads. If configured outside these environments, correction
requests fail closed. When unset, the existing section permissions and
save behavior remain unchanged. In mock mode, intake changes require an
explicit save instead of background autosave; pending field drafts remain
in memory while switching tabs. No SMS or genuine customer verification
is implemented; a production OTP provider and policy are still required.

#### Compact customer reference canvas (UI-21)

The authorized customer view uses the approved light-theme customer card,
supporting document table and right-hand readiness panel even when an earlier
application-data stage is being inspected. The panel reports the existing
application readiness API, not current-stage approval or a fabricated score;
later-stage views are explicitly labeled as application requirements. It
stacks below the main card on narrow screens. Read-only customer details show
the primary customer fields with an expandable address/identity section;
all fields remain available without enabling edits. Editable forms retain
their complete existing field set, validation and OTP/assignment guards.
The correction request opens a dialog only when the server permits it.
Supporting Documents shows all returned evidence, actual review status,
upload date/time in IST and a direct action to select the existing authorized
document preview. No new upload, review or download permissions are granted.

#### Compact workflow position and read-only status (02 January 2027)

Show the current workflow position once, in the stage tracker utility row
beside Application history and Return to earlier step. A historical view
still identifies the inspected step; fee details remain available through the
existing compact popup. At narrow widths the utility controls may wrap.
Do not duplicate the position as a full-width content strip. For a read-only
Sanction/Post-Ops/QC/Disbursal step, retain the exact reason in the existing
Step details indicator (hover, keyboard focus, or click/tap for a dialog),
not a separate content panel. The case-level view-only eye, query blockers,
terminal-case notice and all existing permissions remain unchanged.

### LD-14 database field mapping (02 January 2027)

The fixed Personal/Employee Loan release may reference `agreement.*` in
addition to the existing case context. Borrower and explicitly saved party
names, the configured company signatory name/designation, a single consistent
locked processing-fee row (including GST), and the recorded insurance choice
and approved-plan premium are read from the existing records. An explicit
zero-premium opt-out permits a not-applicable payment basis. A pending signing
election may be printed for customer review; this does not establish consent,
coverage, or signature completion. Missing, conflicting or invalid values
remain unresolved. No new master or editable case override is introduced.

The remaining LD-14 legal/operational field mappings need reviewed sources:
execution particulars, borrower/co-borrower legal clause variants, disbursement
bank details, EMI due-date rule and repayment mode, fixed/floating interest
basis, IRR and total repayable definitions, cooling-off and penal rates,
grievance contact, jurisdiction, and opted-in insurance payment basis.
These must not be inferred from a filled example. All release approval,
readiness, snapshot, consent and signing checks are unchanged.

### Sanction source mapping and private release installation

The fixed format reader and source preflight now share the optional
`SANCTION_FORMATS_ROOT` environment setting (absolute directory). With a
configured private directory, no fallback to bundled files is allowed.
The EN/TE manifest, approval reference, required section, source hash and
review-marker checks are unchanged. The source remains an administrative
release, not a product template configuration. Keep legal assets outside
the public repository and do not install a draft.

Additional reusable Word-section data keys: `application.created_date`
(saved application timestamp), `credit.sanction_approved_date` (checker
approval timestamp, not signing date), `approved_credit.amount_in_words`
(exact Indian rupees/paise), `schedule.total_interest` (total scheduled
payment minus approved principal with component reconciliation), and
`agreement.processing_fee_base` / `agreement.processing_fee_gst` (same
validated locked fee row). Recorded timestamps are displayed in IST.
No legal execution date, policy rate, first EMI date or signature is
inferred from an example.

The source owner must reconcile inconsistent charging clauses between the
Word and example agreement, decide which future-use forms from the Word
set belong in the issuance pack, and approve conditional party clauses
and the final insurer format. The review drafts must not be issued.
