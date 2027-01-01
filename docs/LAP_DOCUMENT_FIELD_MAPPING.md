# LAP and insurance source-prefill review

## Source audit (1 January 2027)

This is a review of the supplied LAP Word archive and the filled insurance HTML sample, not an approval of legal content. No case data, source files or filled samples are committed. The LAP product code is LAP_MORTGAGE; Personal / Employee Loan remains PERSONAL_EMPLOYEE. The RAR contains 17 numbered Word sections and one declarations document. **The main LAP Loan Agreement itself is missing**: LAP_14 is the Mortgagor Property Declaration, not the agreement. The blank approved PL main agreement and corrected insurer-approved blank form are still outstanding. The HTML insurance sample is not proof of insurer approval or a corrected fillable PDF.

## Verified mapping counts

The local review script processed all 18 files: 1,183 placeholder occurrences, 40 safely mapped and filled using synthetic case values, 1,143 requiring occurrence-level decisions. The latter count includes repeating fields, manual blanks, alternative text, legal choices and signatures; it is not a count of missing database columns. The insurance HTML has 61 distinct named input groups: 18 direct case-data bindings, 27 unmapped, 16 manual/consent fields. A real case may still have missing values for the 40/18 mapped occurrences. No live customer database was accessed.

| Document | Mapped occurrences | Needs review | Principal gap / follow-up |
| --- | ---: | ---: | --- |
| LD-01 Sanction Letter | 10 | 102 | Sanction reference/date, KFS proposal/validity, purpose, party constitution, property and security, EMI dates, charges and mandate |
| LD-02 KFS | 10 | 130 | Proposal, dates, recipient-wise charges, tax/penal terms, schedule rows and actual drawdown assumptions |
| LD-03 MITC | 7 | 65 | Purpose, property owners, mortgage, LTV, fees, dates |
| LD-04 Schedule of Charges | 0 | 80 | Approved item-by-item actual fee, rate, tax, recipient and applicability; never use total fees for individual charges |
| LD-05 DPN and continuity letter | 2 | 64 | Amount in words, agreement date/place, all parties |
| LD-06 Guarantee | 2 | 41 | Each guarantor, verified PAN/address/authority, guarantee limit, dates, property and dispute details |
| LD-07 Disbursement request | 1 | 68 | Tranche, actual release, recipients and verified bank, deduction evidence, independent checker, UTR |
| LD-08 Borrower undertakings | 1 | 26 | Party names, security, purpose, pending approvals and date/place |
| LD-09 Privacy notice | 0 | 29 | Each person's capacity, authority and recorded consent (never automatically tick) |
| LD-10 Credit life election | 4 | 43 | Insurer/product/UIN, master policy, life assured and joint life, nominee, consent and exclusions |
| LD-11 End-use certificate | 0 | 64 | Actual tranche, usage, supporting evidence, certification, unutilised balance |
| LD-12 Welcome/cooling-off | 3 | 101 | Actual payout, UTR, schedule dates, mandate, property, grievance contacts, exit evidence |
| LD-13 No-dues/security release | 0 | 63 | Cleared full repayment, LMS closure, title return, satisfaction filings, release evidence |
| LD-14 Property declaration | 0 | 61 | Owner/share, address/state, survey/door/plot, extent/use, title/SRO, boundaries, occupancy and disputes |
| LD-15 Title deeds inventory | 0 | 80 | Document type/date/no., original/copy, custody/receipt, delivery/receiver and authority |
| LD-16 Property insurance | 0 | 51 | Insurer, cover note, property insured, risk/reinstatement, premium/taxes, endorsement and expiry |
| LD-17 Mortgage checklist | 0 | 65 | Legal/title report, valuation, stamp/registration, CERSAI/ROC, verified conditions and approvals |
| Additional declarations | 0 | 10 | Confirm source applicability and declaration/physical signing requirements |

## Data ownership, not invented defaults

| Already available from existing LOS document context | Source |
| --- | --- |
| Application number, LAN, customer code | application_details, loan_numbers, customers |
| Borrower name, DOB, PAN, address, mobile, email if saved | borrower application section, verified KYC normalization |
| Final amount, annual nominal rate, tenor | final approved credit and issued sanction |
| EMI, APR, total repayment, repayment rows | existing approved schedule calculator |
| Locked total fees and net amount | post-sanction state / approved fee snapshot |
| Insurance election, premium, cover term, sum assured, nominee | insurance election and application nominee |
| Co-applicants/guarantors | case party sections; repeated party-specific fields and verified additional attributes need review |

Field gaps are classified as follows. Check if any of these are already stored elsewhere before adding new columns or forms.

- **Application / KYC:** borrower gender if not saved, legal constitution and entity registration, verified party PAN/contact/addresses, owner relationship and shares; nominee gender, email and bank details. Joint life requires explicit insurance election identifying the particular co-applicant, not the first co-applicant.
- **Bank accounts:** existing freeform bank information does not identify an authoritative verified account for this insurer form. Confirm selected member/payee account holder, account number, bank/branch and IFSC; nominee account, if required, must be independently saved. Never copy the member bank to nominee.
- **Product / Credit / Sanction:** approved purpose, sanction/reference and KFS proposal/date/validity, loan rate type and schedule frequency, due dates/first and final EMI assumptions, frozen charge-level line items including GST and payee; legal policy values, penalty/prepayment/waiver basis and applicable limits. Amount in words needs reviewed formatting. For actual repayment dates use the actual disbursal calendar, not fabricated dates at sanction.
- **LAP property/security:** property ID, complete owners and shares, address/state/survey/plot/door, title/registration/SRO/date, area/use and boundaries, occupancy, encumbrance and legal/valuation report, adopted valuation, LTV/security cover, mortgage type/rank/state/place, title originals/custody inventory, legal clearance, CERSAI and ROC where applicable.
- **Insurance provider/company:** product, policyholder/master policyholder, approved policy number, plan, premium payment term/mode, cover type, interest-applicable flag, benefit multiplier and moratorium; intermediary name/code, branch support contacts. Property insurance is distinct from Kotak credit life.
- **Execution:** consent, choice, place/date, witness/scribe, signatures, stamp, approvals and clearance are evidence, not automatic prefill. Post-Ops/Disbursal/LMS events supply mandate/UMRN, actual tranche amount/date, UTR, verified payout, closure and security release. Do not populate these at Sanction.

## Insurance field groups

The local insurance field review lists every named control exactly once. Existing mapped fields are sum_assured, premium, cover_term, loan_term, interest_rate, loan_account_no, customer_id, member_name, member_dob, member_gender, member_address, member_contact_no, member_email, nominee_name, nominee_dob, nominee_mobile_no, nominee_address, nominee_relationship. Terms are raw saved months; the final insurer's unit/enum rules require confirmation. Unmapped fields:

- Provider: product, policyholder_name, policy_number, plan_option, premium_payment_term, premium_payment_mode, cover_type, interest_rate_applicable, benefit_multiplier, moratorium_period, master_policyholder_name.
- Member account: member_bank_account_no, member_bank_name, member_ifsc_code.
- Joint life: joint_life_name, joint_life_dob, joint_life_gender, joint_life_relationship.
- Nominee additional: nominee_gender, nominee_email, nominee_bank_account_no, nominee_bank_name, nominee_ifsc_code.
- Intermediary/branch: intermediary_name, intermediary_code, branch_contact_no, branch_email.
- Manual/consent: e_communication_consent, data_consent, declaration_place, declaration_date, assignment_place, assignment_date, assignment_witness_place, assignment_witness_date, filled_by, scribe_full_name, scribe_place, scribe_date, witness_place, witness_date, witness_signatory, nominee_address_same.

## Local review (Windows PowerShell 5.1)

Extract the RAR locally in a private folder. Run from the existing project root on branch lms, using the existing development database connection and an active administrator's numeric employee ID. Use actual numeric application ID from local case API/header; it is not the application number. For inventory only, omit the two ID flags. The output directory must be a new folder named under private-documents; protect its contents as customer-sensitive. The CLI reads the LOS context and does not issue, approve, sign or update documents.

```powershell
cd D:\Ayodhya\Ayodhya_Finance-development
git switch lms
git pull --ff-only origin lms
$env:ENVIRONMENT = "development"
$env:PYTHONPATH = (Join-Path (Get-Location) "backend")
$source = Read-Host "Extracted LAP Documents folder"
$insurance = Read-Host "Insurance HTML file path"
$applicationId = Read-Host "Numeric LAP application ID"
$employeeId = Read-Host "Numeric active admin employee ID"
$out = Join-Path "private-documents" ("lap-review-" + (Get-Date -Format yyyyMMdd-HHmmss))
python -m scripts.review_lap_prefill $source $insurance $out --application-id $applicationId --employee-id $employeeId
```

Open review-summary.json for exact missing case values and each LD-*.fields.json for unresolved occurrence references/context. Review HTML is explicitly marked NOT FOR SIGNING; insurance is a field-review table, not the insurer form. Never upload any of this output as an approved template. The final fixed execution screen remains two documents with optional insurance; release approval, source completeness and fidelity must precede enabling the LAP pack.
