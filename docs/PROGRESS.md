# Delivery status

| Phase | Status | Verified | Unverified | Open defects |
|---|---|---|---|---|
| 0 — BASELINE AND TOOLING | Baseline recorded | MySQL 8.4.13, ten upgrades, two seeds, BM login and assigned lead, PDF, Ruff, compileall, tests, build | Windows PowerShell 5.1, existing DB upgrade, full UI | T05, U01–U05, A01–A10 |
| 1 — UI FOUNDATION | Implemented with verification limits | Shared feedback, checklist, seeded role menus and BM preview | Windows, full live handoffs, every legacy form | U05, U06, A01–A10 |
| 2 — APPLICATION STAGE DEFECTS | Waiting | — | All | See DEFECTS.md |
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
