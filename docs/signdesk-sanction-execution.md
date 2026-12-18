# Sanction document execution (SignDesk / Melento)

After verification, choose the customer document language. The execution workflow
uses only the current reviewed Sanction Order and KFS, preserving source IDs and
SHA-256 hashes. The current proposed sequence is a stamp page on KFS, followed
by e-sign on both documents. Confirm the product/state stamping policy before
making real purchases; no actual duty amount is inferred from a sample curl.

## Local test

In backend/.env set:

```dotenv
ENVIRONMENT=local
SIGNDESK_LOCAL_MODE=MOCK
```

Restart the backend. Open Sanction > Customer Acceptance. Choose English or
Telugu, acknowledge the test-only mode, and simulate execution. On success,
two separate test PDFs are stored and linked to the acceptance record; KFS has a
clearly labelled mock stamp page. Both PDFs contain a mock-sign watermark.
Original reviewed PDFs are preserved. Mock execution is blocked in production.

## Vendor onboarding (not yet live)

The sample uses x-parse-application-id and x-parse-rest-api-key headers but does
not provide a verified complete eSign request/response or stamp retrieval
contract. One sample contains a placeholder URL and the supplied sandbox
signRequest sample contains stamping fields rather than signer details.
No credentials are committed. Rotate any previously shared credentials.

Set environment to local, uat or production and configure ONLY the corresponding
SIGNDESK_LOCAL_, SIGNDESK_UAT_ or SIGNDESK_PRODUCTION_ prefix in backend/.env.
No cross-environment fallback. Configuration keys are in backend/.env.example.
SIGNDESK mode deliberately blocks execution rather than simulating or sending
unverified requests. To implement the real transport, obtain the vendor's:

- eStamp create, status and stamped-PDF download request/response contracts,
  state and document-category mappings, approved duty rules and idempotency.
- eSign signer initiation (including signature placement on both PDFs),
  signer consent, status, signed-PDF download and verified callback contract.
- UAT credentials privately through backend environment variables, configured
  production URLs separately, and valid sandbox test data.

An actual eSign acceptance must be gated on verified signed artifacts from the
provider. No live provider call was made while implementing this test workflow.
