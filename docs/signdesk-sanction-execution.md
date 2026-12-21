# SignDesk / Melento sanction execution — UAT creation

Use a local database with the UAT provider by adding these to backend/.env
(existing database settings must remain unchanged):

```dotenv
ENVIRONMENT=local
SIGNDESK_ENVIRONMENT=UAT
SIGNDESK_UAT_MODE=SIGNDESK
SIGNDESK_UAT_ESIGN_APPLICATION_ID=
SIGNDESK_UAT_ESIGN_REST_API_KEY=
SIGNDESK_UAT_ESIGN_REQUEST_URL=https://in-sign.staging-signdesk.com/api/signRequest
SIGNDESK_UAT_ESTAMP_APPLICATION_ID=
SIGNDESK_UAT_ESTAMP_REST_API_KEY=
SIGNDESK_UAT_ESTAMP_REQUEST_URL=https://in-stamp.staging-signdesk.com/api/v2/estamp/requestStampPaper
SIGNDESK_UAT_COMPANY_JSON=
SIGNDESK_UAT_KFS_CATEGORIES_JSON=
SIGNDESK_UAT_SIGNATURE_POSITIONS_JSON=
```

Populate each service's respective API credentials privately. Do not share or
commit actual secrets. Production transport remains disabled.

## Exact configuration schema and safe diagnostics

The configuration names below are LOS environment variables, not raw vendor
request fields. The structures are derived from **Request Stamp Paper API v2**,
sections 4.1, 4.4.1 and 4.4.3, and **Create Sign Request API v2**, sections
4.1, 4.3 and 4.4. The provider's example article codes and coordinates are
illustrative and must not be copied as Ayodhya-approved values.

Copy the following **incomplete templates** into the existing backend/.env only
after replacing the empty strings/nulls with approved values. They deliberately
fail readiness validation until completed. Preserve existing URLs and secrets
if correct, and never commit them.

```dotenv
SIGNDESK_UAT_COMPANY_JSON='{"name":"Ayodhya Business Finance Private Limited","address":{"street_address":"","city":"","state":""}}'
SIGNDESK_UAT_KFS_CATEGORIES_JSON='{"TS":{"PERSONAL_EMPLOYEE":null}}'
SIGNDESK_UAT_SIGNATURE_POSITIONS_JSON='{"SANCTION_ORDER":{"x1":null,"y1":null,"x2":null,"y2":null},"KFS":{"x1":null,"y1":null,"x2":null,"y2":null}}'
```

- COMPANY_JSON: `name` is the verified legal lender name. `address` requires
  `street_address` (3–200 characters), `city` (max 30 characters), `state`
  (provider-supported two-letter state code, not the full name); optional
  `locality`, `pincode` (six-digit string) and `country` (India). Use the
  provider's permitted address character set. Confirm the first party details
  with the company's authorized owner; this address is not the stamp execution state.
- KFS_CATEGORIES_JSON: replace the example state key TS with the actual approved
  execution state(s). Under each state, use the exact LOS product code (for
  Personal/Employee Loan: PERSONAL_EMPLOYEE) and the **positive integer** article
  code assigned by SignDesk to Ayodhya for KFS in that state. No quoted numbers,
  booleans, nulls or unapproved fallback codes are accepted.
- SIGNATURE_POSITIONS_JSON: legacy keys SANCTION_ORDER and KFS or mapped document-code/role keys (see below), with numeric nonnegative
  x1, y1, x2, y2 and x1 < x2, y1 < y2. Coordinates must also fit within each
  final PDF page; the service checks the original documents before stamping and
  the returned stamped KFS before signing. Verify actual PDF placements in both
  languages with the vendor (including the stamped PDF), not sample rectangles.
- Configure an effective **approved KFS stamp duty rule** in the existing stamp
  duty master for the same execution state. It supplies the duty amount, not
  sample curl data.

From the repository root on Windows, with the Python environment activated:

```powershell
python -m scripts.check_signdesk_config --product PERSONAL_EMPLOYEE
```

The command makes no DB or network calls. It reports each required variable as
CONFIGURED, MISSING or INVALID without returning supplied credential, address,
category or coordinate values. For endpoint mismatches it shows only the known
expected UAT URL. It also lists variable *names* whose existing shell values
override backend/.env (as they do at backend startup). Resolve any conflicting
process settings in the actual backend terminal; do not overwrite secrets or
change production isolation. Restart the backend to load .env changes. Refresh
the case or click **Refresh configuration** to inspect the running API's effective
status; a CLI in a different terminal cannot attest to another process's values.

**CONFIGURED is local schema/presence validation, not provider authentication or
approval of vendor values.** Start UAT remains disabled until both sets of
credentials, exact documented URLs, all three JSON schemas, and an applicable
state/product mapping are configured. A missing mapping for a particular
product cannot fall back to another product or state. The approved stamp duty,
reviewed documents, borrower contact and PDF coordinates are checked again
before the provider call. No production transport is enabled.

Use Sanction > Customer Acceptance after reviewing the issued documents. Select
language and execution state; explicitly confirm sandbox execution with test data.
The service checks fee lock and original PDF hashes, requests KFS stamp paper,
saves the returned stamped PDF when a KFS is present, then creates a single signing docket containing
the current issued PDFs and their configured applicable signer requests. It requests
provider email invitation dispatch to the saved signer contacts. State and reference IDs are
persisted before external requests. If the vendor acknowledges a pending stamp,
reuse that same reference and unchanged payload to check progress. Ambiguous
errors require dashboard reconciliation; signing requests are not blindly retried.

The supplied creation contracts do not define signed-document status/download
request and response schemas or webhook authentication. Signing is intentionally
left SIGNING_PENDING; customer acceptance and Post-Ops transition blocked until
verified signed-artifact retrieval can be implemented. No provider live calls
were made in automated tests. Do not use real customer data in sandbox.

For local MOCK, remove SIGNDESK_ENVIRONMENT override and set
SIGNDESK_LOCAL_MODE=MOCK. Original reviewed docs remain intact; mock PDFs are
visibly marked and cannot be produced in production.


## UAT verification checklist

1. Review the original Sanction Order and KFS and confirm the correct language.
2. Configure effective state/product stamp mapping and the company address. The
   provider expects integer stamp duty; fractional approved amounts are rounded
   up as documented and the submitted amount is retained in the case.
3. Confirm sandbox execution with test-only identity and contact details. A
   corrupt, encrypted or fillable source PDF is rejected before submission.
4. When stamp issuance is pending, refresh the existing reference. For
   SUBMITTING or RECONCILE, inspect the provider dashboard and do not retry
   blindly. Persisted references and stamped KFS remain visible even if the
   integration configuration is subsequently removed.
5. Confirm the KFS contains the correct stamp certificate and both documents
   appear in the provider docket. Complete both signer invitations as a test
   customer. Verify the signed PDFs in the vendor dashboard.
6. **Blocked in LOS:** automatic signed PDF ingestion and acceptance transition.
   Section 8 of the create-sign-request v2 document describes callback events
   and embedded signed content but not its field schema or authentication.
   Section 9 of the stamp v2 document describes encrypted callbacks but not
   decryption/authentication. Obtain an exact successful callback example,
   verification instructions, and the status/download API contracts (including
   document IDs and terminal statuses) from the integration team. Do not mark
   acceptance complete merely because the signing request was created.

Automated tests exercise request construction and simulated provider responses;
they do not issue stamps, send invitations or validate a real signature.

### Approved-template sanction execution

Sanction approval now freezes financial terms without generating synthetic bilingual
PDFs. In Sanction Order + KFS, choose the customer's language and Generate approved
documents. New sanction issuance requires exactly the respective approved
customer-facing PRE_DISBURSAL templates: Sanction Order (ABFPL/PL/LD-01) and
KFS (ABFPL/PL/LD-02). The latest approved version for the selected product and
language is used, with product-specific templates taking precedence over
wildcard templates. If either format is not approved, generation is blocked;
MITC or another document is not substituted.
Existing PRE_DISBURSAL templates default to sanction; set the approved template's
condition_json.execution_stage to POST_OPS for templates intended only for that
later stage. Old issued files remain stored. Re-issue of an unaccepted manual
case requires a reason if signed copies have already been uploaded. Active vendor
requests and accepted or expired cases cannot be re-issued by this action.
Previously issued files and signed-copy bindings remain in the issue history.
Only the actual catalog KFS code receives the approved KFS stamp treatment.

For a mapped document, SIGNDESK_UAT_SIGNATURE_POSITIONS_JSON also accepts keys
equal to the exact approved document code, with role keys borrower, co_borrower,
guarantor or company. Each role value is an independently verified last-page
rectangle with numeric x1, y1, x2, y2. Example schema (nulls deliberately invalid):

    {"ABFPL/PL/LD-01":{"borrower":{"x1":null,"y1":null,"x2":null,"y2":null},"co_borrower":{"x1":null,"y1":null,"x2":null,"y2":null}}}

Use actual coordinates from the approved PDF and include each configured applicable
signer; do not use guessed coordinates. Company and KFS category configuration are mandatory only when a KFS is included in the issued manifest. For a manifest without KFS, the case readiness requires the UAT eSign credentials, documented eSign URL and verified signature positions only; the general diagnostic CLI still checks the complete stamp-and-sign configuration. The create response may return individual invitation links;
an authorized acceptance officer may copy them and share only with the intended
recipient. Email invitation is requested; SMS and authenticated provider status/download
are not implemented by these creation contracts. Refresh recorded status does not
poll the provider. Do not create duplicate requests or mark pending requests accepted.

Manual mode does not require any SignDesk credentials, URLs, signature coordinates
or vendor categories. Download the Sanction Order and KFS separately from Customer
Acceptance, sign physically, and upload a distinct signed PDF for each; view each
copy, compare with its reviewed original, verify the required signatures and any
applicable stamp evidence, then submit the officer's explicit confirmation.
The backend checks application ownership, current source manifest and file hashes,
and transitions to Post-Ops atomically with acceptance. This is officer verification,
not cryptographic signature validation. A pending vendor request must be reconciled
before manual processing; do not bypass pending vendor execution.

Manual signed-copy acceptance binds the confirmation to every uploaded PDF ID and
SHA-256; re-uploading a file invalidates its prior confirmation, and the earlier
upload is retained as superseded. Confirming all current signed copies verifies
them and moves the case to Post-Ops in one database transaction. Signed-copy
verification must use Customer Acceptance, not the general Documents tab.
The initial manual upload locks the document language. Active vendor requests
are not cancelled or bypassed by manual mode.

If a legacy original passes its recorded SHA-256 but has a pending document-row
status from older review logic, the authorized officer's explicit review/acceptance
verifies that row. Legacy application storage and private object storage are both
supported. Readable non-encrypted form PDFs are valid for physical signing; digital
signing retains its stricter form suitability checks. A missing, rejected, altered
or unreadable original blocks acceptance. On the Sanction Order + KFS screen,
re-issue using approved templates, give a reason if copies were uploaded, and
review/download/sign/upload the new pair. Do not edit hashes directly or delete
existing PDFs. The transaction verifies both current signed copies, locks the KFS
fee snapshot, and moves to Post-Ops. No database migration is required.

SignDesk UAT signing links automatically load from the authorized saved-invitation
endpoint once a docket is created (or reopened). Links are read-only and individually
copyable for manual distribution; if clipboard access is denied, select and copy
the field. The provider must actually return an HTTPS invitation link. Missing links
are shown explicitly; no link is fabricated. SMS, provider polling and signed PDF
retrieval remain out of scope until the verified vendor contracts are supplied.

### Post-Ops agreement workflow

Approve the actual agreement and applicable annexure templates for the accepted
customer language and product. Set their Condition JSON to include
`"execution_stage":"POST_OPS"` (merge with any other required conditions).
Agreement Generation now renders only that explicit approved set and merges it
into one PDF; it will not manufacture a legal agreement from placeholder text.
At Agreement Verification compare the approved version and terms. At eSign,
choose Manual signed agreement, select the signed PDF, verify signatures/stamps
and confirm. The backend records the artifact against the original hash and moves
to eNACH Mandate in the same transaction. Mock eSign is available only with
explicit non-production MOCK configuration/confirmation, creates a watermarked
PDF, and cannot satisfy non-MOCK clearance. The existing verified KFS clearance
requirement is retained; approving MITC does not stand in for the KFS.


### Missing-original recovery and manual issue

Generated private PDFs now default to `backend/private-documents` regardless
of the Uvicorn working directory. With no explicit `LOS_PRIVATE_DOCUMENT_ROOT`,
reads also recognize the old checkout-root `private-documents` directory.
If a custom root was configured, retain its absolute path (do not point at an
unrelated folder). Back up both the database and private PDF files.

If an issued PDF is unavailable, use **Sanction Order + KFS → Restore original
from backup** on that document. Only an exact SHA-256 match is accepted; the
original ID, review and signed-copy bindings stay intact. If there is no exact
backup, generate the approved templates again, or choose **Upload externally
approved original PDFs (manual signing)** for the actual separate, application-
specific unsigned Sanction Order and KFS issued by the company outside LOS.
Record the company approval reference and reason, confirm the issued terms/APR/
fees/schedule, then explicitly review both originals. Prior review and pending
signed uploads are archived, not deleted. Obtain and upload fresh signed copies
against this new issue and verify both to move to Post-Ops. Externally approved
PDFs are manual-only; they are not a substitute for template-master approval.
Live SignDesk requires approved generated templates or the valid legacy pair,
configured UAT details, and the authenticated vendor completion contract.

### Editing the template master

Drafts, including seeded empty catalogue entries, have an **Edit draft** action.
Import or paste company-approved HTML and save repeatedly without increasing the
version. The editor preserves the document code, product and language; the last
editor becomes the maker. A different authorized Admin must approve the saved
draft. **New version** remains available when you intentionally need another
version or product/language scope. Approved versions are immutable to protect
issued document history. No database migration is required.
