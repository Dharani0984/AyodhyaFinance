const standardDocumentCategories = [
  'business_front_photo', 'business_inside_photo', 'business_stock_photo',
  'residence_front_photo', 'residence_inside_photo', 'address_photo',
  'borrower_pan', 'borrower_identity', 'guarantor_identity', 'property_document',
  'bank_statement', 'bureau_report', 'agreement', 'kfs', 'consent',
  'disbursement_proof', 'supporting_document',
];

const documentLabels = {
  aadhaar: 'Aadhaar',
  aadhaar_kyc: 'Aadhaar (KYC)',
  pan: 'PAN',
  address_proof: 'Address Proof',
  borrower_photo: 'Photograph',
  photograph: 'Photograph',
  salary_slips: 'Salary Slips',
  salary_slips_3m: 'Salary Slips (Last 3 Months)',
  bank_statement: 'Bank Statement',
  bank_statements_6m: 'Bank Statements (Last 6 Months)',
  employment_id: 'Employment ID',
};

function normalizedCode(value) {
  return String(value || '').trim().toLowerCase();
}

const documentCategoryAliases = {
  aadhaar_kyc: 'aadhaar', aadhar: 'aadhaar', aadhar_card: 'aadhaar', aadhaar_card: 'aadhaar',
  borrower_photo: 'photograph', photo: 'photograph', salary_slips_3m: 'salary_slips',
  bank_statements_6m: 'bank_statement',
};

export function canonicalDocumentCode(value) {
  const code = normalizedCode(value);
  return documentCategoryAliases[code] || code;
}

export function matchesRequiredDocumentUpload(document, code) {
  const stage = String(document?.stage || '').trim().toLowerCase();
  return ['application', 'pre-ops'].includes(stage)
    && canonicalDocumentCode(document?.category) === canonicalDocumentCode(code);
}

export function readableCategory(code, checklist = []) {
  const item = checklist.find(document => canonicalDocumentCode(document.document_code || document.code) === canonicalDocumentCode(code));
  return documentLabels[code] || item?.name || code.replaceAll('_', ' ').replace(/\b\w/g, letter => letter.toUpperCase());
}

export function buildRequiredDocumentGroups({requiredDocuments = [], documentChecklist = []} = {}) {
  const checklistRequired = documentChecklist.filter(item => item.mandatory && (!item.master_config || item.master_config.applies_to.includes("BORROWER")))
    .map(item => item.document_code || item.code || item.category);
  const codes = [...new Set([...requiredDocuments, ...checklistRequired].map(canonicalDocumentCode).filter(Boolean))];
  return codes.map(code => ({code, label: readableCategory(code, documentChecklist)}));
}

export function buildDocumentCategoryOptions({ requiredDocuments = [], documentChecklist = [] } = {}) {
  const mandatoryChecklist = documentChecklist
    .filter(document => document.mandatory)
    .map(document => document.document_code || document.code);
  const required = [...new Set([...requiredDocuments, ...mandatoryChecklist].map(normalizedCode).filter(Boolean))];
  const other = [...new Set([
    ...documentChecklist.map(document => normalizedCode(document.document_code || document.code)),
    ...standardDocumentCategories,
  ].filter(code => code && !required.includes(code)))];
  return [
    ...required.map(code => ({ code, label: readableCategory(code, documentChecklist), required: true })),
    ...other.map(code => ({ code, label: readableCategory(code, documentChecklist), required: false })),
  ];
}

export function defaultDocumentCategory({ stage, psrSubTab, detailTab, options = [] } = {}) {
  const stageDefault = stage === 'PSR'
    ? ({ business: 'business_front_photo', residence: 'residence_front_photo', address: 'address_photo' }[psrSubTab])
    : detailTab === 'Bank summary' ? 'bank_statement' : null;
  return options.some(option => option.code === stageDefault)
    ? stageDefault
    : options.find(option => option.required)?.code || options[0]?.code || 'supporting_document';
}
