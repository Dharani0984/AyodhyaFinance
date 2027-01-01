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
`application_data_edit_stages` may restrict the defaults Application, Pre-Ops and Post-Ops;
it cannot enable edits at a decision stage. The officer must also have the assigned stage role.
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

## LMS Phase 1 — module foundation (lms branch)

- One existing employee login; active approved employee branch-role assignments determine LOS and LMS membership. LMS-only users open LMS and never need the LOS business menus; dual users can switch workspaces. Legacy `ACCOUNTS` remains a LOS payout role. Super admin retains the existing global administrative access.
- LMS roles: Operations, Collection Executive/Manager, Branch/Cluster/Region/Head Office Manager, Accounts Maker/Checker, Compliance and Auditor. The catalogue migration grants nothing to employees. Existing identity access approval remains the source of authority. A manager title alone never grants other branches; assign each approved branch using existing access management.
- API: `GET /api/lms/workspace` optionally accepts `branch_id`; unauthenticated, unassigned module and unassigned branch requests are rejected. The legacy LOS boundary filters module roles and prohibits LMS-only access. Both workspaces use the existing session and the same UI brand.
- Separate `LMS_DATABASE_URL`, independent Alembic revision `lms_0001_baseline`. No loan ledger, boarding, payment or bureau tables are created in Phase 1. Subsequent phases will consume approved LOS disbursement/boarding events through the existing contract without overwriting LOS records.
- No new financial approval/collection/payout capabilities in this phase; future transaction permissions and maker-checker require explicit implementation and testing. The dashboard and account list show honest empty states, not estimated numbers.

## LMS Phase 2 — LOS-to-LMS loan boarding (lms branch)

- Consumer uses the committed `loan_ready_for_boarding` and matching `disbursement_completed` event snapshots from the LOS post-sanction payout state. A bus message alone is not sufficient evidence. Only a completed successful payout with issued post-disbursement documents, independent payout maker/checker, same approval hash, payout key, approved gross/net/fees, active immutable LAN and matching customer/branch/product identity may board.
- Existing payout transport is MOCK only. Boarding accepts only this known simulated contract in local/development/test/UAT environments, marks every account TEST, excludes test rows from a production workspace, and neither enables nor invents a live payout. Legacy disbursement records without the durable evidence and older incomplete events require review; they are never synthesized.
- The LMS owns `lms_loan_accounts` and `lms_boarding_issues` at revision `lms_0002_loan_boarding`. One immutable snapshot per application, LAN and source event identity, including source SHA-256, principal and net disbursal, rate/tenure, final schedule, parties, fees/GST, mandate reference and approval identities. Identical retries are no-ops; conflicts retain the first account and raise a review issue. No LOS writes or payment retries occur during boarding. The migration does not delete prior records and refuses downgrade if boarding records exist.
- Existing event publisher and a bounded keyset reconciliation sweep on startup and every 60 seconds recover delayed or previously published events without re-executing the payout. Missing documents or inconsistent evidence appear as plain-word boarding issues; resolved issues retain their diagnostic row. Scope is limited to existing approved branch-role assignments. LMS API is read-only: `GET /api/lms/workspace`, `/accounts` (search, mode, pagination, branch), `/accounts/{application_id}`, `/boarding-issues`. Raw bank references and full mandate identifiers are not exposed in the general loan view.
- The dashboard counts live/test loans separately, and shows boarding issues, scoped account list, and read-only issued schedule and parties. No outstanding balance, due-date generation, customer collection, GL, credit bureau reporting, or live transport until later phases.

## LMS Phase 3 — repayment calendar and opening principal ledger (lms branch)

- One immutable opening-principal record per boarded loan; principal is gross approved principal, not net disbursal. Net disbursal and deducted fees are shown separately. Source event, source hash, loan key, effective date and the versioned calendar rule are retained. Boarding and opening insertion are atomic. Replays compare original evidence, never silently fix conflicts.
- Additive LMS migration `lms_0003_opening_ledger` preserves existing account rows, inserts only missing opening records from their verified snapshots and refuses to overwrite conflicting records or downgrade populated data. Apply while local LMS is stopped.
- Approved calendar rule `MONTHLY_ANNIVERSARY_V1`: first EMI one month after payout, same calendar day; use the last valid day of a shorter month, then return to the original day in later months. Complete, increasing explicit contractual due dates take precedence; incomplete or inconsistent explicit dates block date readiness. Rule version is frozen with the opening record. No rewriting issued LOS payment schedules, terms or fees.
- Branch/module-scoped read-only GET `/api/lms/accounts/{application_id}/ledger`: principal opening, net payout, fee difference, calendar, issued amounts and exact Decimal schedule totals/rounding variance. Test records stay excluded outside the permitted test environments. Missing or conflicting opening evidence returns a plain reconciliation error.
- Loan detail Overview / Loan ledger tabs, date readiness, principal entry and scheduled instalments. Opening balance is not a present-day balance; DPD and current outstanding remain unavailable. No cash receipt, allocation waterfall, payment posting, interest accrual, GL journal or bureau export is introduced in this phase.

## Centralized LOS and LMS role access

For a small organisation, operational roles may be authorized across branches without cloning employee-role links. Role Master has Branch, Cluster, Region and All Branches scopes. Existing assignments and employee accounts remain intact; migration defaults every existing role to Branch. Super Admin requests a scope change and a different administrator approves it using the existing approval inbox. Scope changes take effect only after approval. Sales SM/BM and administrator roles retain their existing rules. Cluster and Region use effective home-branch metadata; cluster names must match within the same region. An inactive role, employee, expired employee, or revoked last effective branch anchor does not convey centralized access. Newly opened effective branches are covered automatically by All Branches.

Recommended one-time configuration for centralized Pre-Ops, Credit Analyst, Credit Manager, Regional Credit, CCO, Sanction, Post-Ops, QC, Disbursement, LMS Operations and Accounts roles is All Branches, subject to independent approval. Assign collection staff according to their actual authorized territory. Keep at least one active home-branch role grant per employee. No maker can approve their own deviation or disbursement; approval matrix, stage ownership, product controls and module separation are unchanged. Scope is not team membership: use existing Global allocation teams, Global member scopes and Global stage mappings for central queues, retaining independently approved levels/capacity and existing cases. No team records are silently changed.

Role scope editor displays the selected role code/name, current approved scope, and the proposed scope separately. For existing pending scope changes it reads the narrowly filtered existing approvals inbox, displays the previous and requested scope and recorded reason, and prevents a second request in the editor until status is refreshed after checker action. A refresh fetches both role and request status. Dashboard and application branch filters remain independent of authorization scope.

### Local LOS role-based processing (31 Dec 2026)
- Optional local/test mode: `LOS_REQUIRE_CASE_ALLOCATION=false` with an explicit
  local/development/test environment. Default and hosted environments retain strict
  allocation. This switch is separate from approved role access scope.
- Existing allocation assignments, workloads, history and auto-assignment remain.
  For an active role with approved branch scope, case allocation is not a
  prerequisite for CAM, applicable Credit actions, Sanction, Post-Ops or payout
  processing. Credit read queues include eligible unassigned and differently
  assigned cases; active approval authority and independent-checker rules remain.
  Disbursal checker must still be an approved team member with amount authority.
- All-branches access uses the existing approved ALL_BRANCHES role policy, not a
  global permission override or physical assignment to every branch.
- Personal/Employee Loan Sanction presents Agreement and conditional Insurance
  and a direct Generate documents action using the existing consolidated issuance
  gate. Advanced review is optional. Approved content, data, stamp, schedule and
  integrity validation are unchanged. The fixed legal source and consolidated
  digital execution are not complete; no unauthorised form is issued.

### Single Sanction signing screen (Personal/Employee Loan)
Both the document step and the active Customer Acceptance step use the same
compact generation/review/upload screen. No product document mapping is
required. Agreement includes KFS by default; optionally issue separate KFS.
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
releases fail closed; when no release is installed, previously approved
reusable content is supported for compatibility. Existing saved case values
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
