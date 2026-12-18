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

Configuration JSON structure (replace examples with approved data):
- COMPANY_JSON: object with name and address object (street_address, city, state).
- KFS_CATEGORIES_JSON: object keyed by two-letter execution state, then product
  code, containing the approved vendor document category integer.
- SIGNATURE_POSITIONS_JSON: object with SANCTION_ORDER and KFS keys, each mapping
  to x1, y1, x2, y2 numeric coordinates on the final page. Verify positions on
  both customer-language PDFs with the provider. No arbitrary defaults.
- Configure effective approved KFS stamp duty rule in existing stamp duty master
  for the execution state. It supplies the duty amount, not sample curl data.

Use Sanction > Customer Acceptance after reviewing the issued documents. Select
language and execution state; explicitly confirm sandbox execution with test data.
The service checks fee lock and original PDF hashes, requests KFS stamp paper,
saves the returned stamped PDF, then creates a single signing docket containing
both PDFs and a borrower electronic-signature request for each. It requests
invitation dispatch to the saved borrower contact. State and reference IDs are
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
