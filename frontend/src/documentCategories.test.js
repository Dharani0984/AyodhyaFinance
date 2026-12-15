import {describe, expect, it} from 'vitest';
import {buildDocumentCategoryOptions, buildRequiredDocumentGroups, canonicalDocumentCode, defaultDocumentCategory, matchesRequiredDocumentUpload} from './documentCategories';

describe('product document upload categories', () => {
  it('shows required product categories using the exact codes used by readiness checks', () => {
    const options = buildDocumentCategoryOptions({
      requiredDocuments: ['aadhaar', 'pan', 'address_proof', 'salary_slips', 'employment_id'],
    });
    expect(options.filter(option => option.required).map(option => option.code)).toEqual([
      'aadhaar', 'pan', 'address_proof', 'salary_slips', 'employment_id',
    ]);
    expect(options.find(option => option.code === 'address_proof').label).toBe('Address Proof');
    expect(options.find(option => option.code === 'employment_id').label).toBe('Employment ID');
  });

  it('uses approved checklist names and includes mandatory checklist documents', () => {
    const options = buildDocumentCategoryOptions({documentChecklist: [
      {document_code: 'EMPLOYEE_CARD', name: 'Employee Card', mandatory: true},
      {document_code: 'OPTIONAL_FORM', name: 'Optional Form', mandatory: false},
    ]});
    expect(options).toContainEqual({code: 'employee_card', label: 'Employee Card', required: true});
    expect(options).toContainEqual({code: 'optional_form', label: 'Optional Form', required: false});
  });

  it('defaults document uploads to the first required product document', () => {
    const options = buildDocumentCategoryOptions({requiredDocuments: ['aadhaar', 'pan']});
    expect(defaultDocumentCategory({detailTab: 'Documents', options})).toBe('aadhaar');
  });

  it('preserves the configured PSR photo category when available', () => {
    const options = buildDocumentCategoryOptions({requiredDocuments: ['aadhaar']});
    expect(defaultDocumentCategory({stage: 'PSR', psrSubTab: 'business', options})).toBe('business_front_photo');
  });

  it('matches verified Aadhaar uploads from Pre-Ops Document Scrutiny regardless of category case', () => {
    expect(matchesRequiredDocumentUpload({stage: 'Pre-Ops', sub_stage: 'Document Scrutiny', category: 'aadhaar'}, 'AADHAAR')).toBe(true);
    expect(matchesRequiredDocumentUpload({stage: 'Application', sub_stage: 'Documents Upload', category: 'AADHAAR'}, 'aadhaar')).toBe(true);
    expect(matchesRequiredDocumentUpload({stage: 'Credit', category: 'aadhaar'}, 'aadhaar')).toBe(false);
  });

  it('matches legacy product document keys to uploaded document categories', () => {
    expect(canonicalDocumentCode('aadhaar_kyc')).toBe('aadhaar');
    expect(matchesRequiredDocumentUpload({stage: 'Pre-Ops', category: 'aadhaar'}, 'aadhaar_kyc')).toBe(true);
    expect(matchesRequiredDocumentUpload({stage: 'Application', category: 'photograph'}, 'borrower_photo')).toBe(true);
    expect(matchesRequiredDocumentUpload({stage: 'Pre-Ops', category: 'bank_statement'}, 'bank_statements_6m')).toBe(true);
  });

  it('shows each product-required document in Document Scrutiny even when the approved checklist has fewer rows', () => {
    expect(buildRequiredDocumentGroups({
      requiredDocuments: ['aadhaar_kyc', 'pan', 'address_proof', 'borrower_photo', 'salary_slips_3m', 'bank_statements_6m', 'employment_id'],
      documentChecklist: [{document_code: 'aadhaar_kyc', name: 'Aadhaar KYC', mandatory: true}],
    })).toEqual([
      {code: 'aadhaar', label: 'Aadhaar'}, {code: 'pan', label: 'PAN'}, {code: 'address_proof', label: 'Address Proof'},
      {code: 'photograph', label: 'Photograph'}, {code: 'salary_slips', label: 'Salary Slips'},
      {code: 'bank_statement', label: 'Bank Statement'}, {code: 'employment_id', label: 'Employment ID'},
    ]);
  });
});
