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
| U06 | High | Open LD-BM-HYD-DEMO-001 after fresh migrations and seed. No effective PERSONAL_EMPLOYEE / STANDARD version caused a server error. | Preview fixed. Until product approval, conversion stays blocked. Tested the explanation, branch check and HTTP 409. Product setup remains open for Phase 2. |
| A01 | High | Upload twice on Documents, simulate server failure and retry. Check progress, reset and preserved input on error. | Reported null reset not reproduced in helper tests. U04 blocks workflow. |
| A02 | High | Save invalid borrower fields and a non-field error. Verify field focus, counts and no page jump. | Mapping tests pass. UI unverified. |
| A03 | High | Complete mandatory tabs with Bank Summary and Bureau pending. Compare sidebar, tabs and next step. | Reported stall, UI unverified. |
| A04 | High | PSR upload with missing rules, invalid type, >5 MB, incomplete set and three valid photos. | Client helper tests pass. Product setup and UI unverified. |
| A05 | High | Choose a guarantor, edit that party, reopen nominee then choose Other. | Reference helper tests pass. Live synchronization unverified. |
| A06 | High | Raise linked query from each tab, respond, reopen and clear. Verify inbox, blocking and TAT. | Reported gaps, unverified. |
| A07 | Medium | Compare active, paused, holiday and overdue cases with configured working time. | Reported demo breaches, unverified. |
| A08 | Medium | Navigate all Application tabs, edit, reload after autosave and compare persisted values, timestamp and clicks. | Reported gaps, baseline click count blocked by U04. |
| A09 | High | Return a Sanction case for Pre-Ops rework. Compare banner, Aadhaar acceptance, readiness and KYC access. | Reported contradictory status. Live transition unverified. |
| A10 | High | Create Hyderabad lead as admin, assign BM, open as BM and convert. | Seeded BM visibility passed. Admin conversion and branch role unverified. |
