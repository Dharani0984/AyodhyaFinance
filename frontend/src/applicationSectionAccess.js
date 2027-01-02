const SECTION_EDIT_RULES = {
  borrower: {label: 'Borrower details', roles: ['SM', 'BM'], states: [['Application', 'Draft'], ['Application', 'In Progress']]},
  loan_details: {label: 'Loan details', roles: ['SM', 'BM'], states: [['Application', 'Draft'], ['Application', 'In Progress']]},
  employment_income: {label: 'Employment and income', roles: ['SM', 'BM'], states: [['Application', 'Draft'], ['Application', 'In Progress']]},
  product_details: {label: 'Product details', roles: ['SM', 'BM', 'CREDIT'], states: [['Application', 'Draft'], ['Credit', 'Pending Review']]},
  guarantor: {label: 'Guarantor details', roles: ['SM', 'BM', 'PREOPS'], states: [['Application', 'Draft'], ['Pre-Ops', 'Submitted']]},
  psr_business: {label: 'PSR business details', roles: ['SM', 'BM', 'PREOPS'], states: [['Application', 'Draft'], ['Pre-Ops', 'Submitted']]},
  psr_residence: {label: 'PSR residence details', roles: ['SM', 'BM', 'PREOPS'], states: [['Application', 'Draft'], ['Pre-Ops', 'Submitted']]},
  psr_address: {label: 'PSR address details', roles: ['SM', 'BM', 'PREOPS'], states: [['Application', 'Draft'], ['Pre-Ops', 'Submitted']]},
  bank_summary: {label: 'Bank analysis', roles: ['CREDIT', 'PRESANCTION'], states: [['Credit', 'Pending Review'], ['Pre-Sanction', 'Recommended']]},
  bureau: {label: 'Bureau details', roles: ['CREDIT', 'PRESANCTION'], states: [['Credit', 'Pending Review'], ['Pre-Sanction', 'Recommended']]},
  deviation: {label: 'Deviation details', roles: ['CREDIT', 'PRESANCTION'], states: [['Credit', 'Pending Review'], ['Pre-Sanction', 'Recommended']]},
  agreement: {label: 'Agreement details', roles: ['POSTOPS'], states: [['Post-Ops', 'Approved'], ['Post-Ops', 'Rework Required']]},
  disbursement: {label: 'Disbursement details', roles: ['DISBURSEMENT'], states: [['Disbursal', 'Ready for Disbursement']]},
  qc: {label: 'QC details', roles: ['QC'], states: [['QC', 'Disbursed']]},
};

const dataSections = new Set(['borrower','loan_details','employment_income','product_details','guarantor','co_applicants_guarantors','communication','bank_accounts','bank_summary','bureau','psr_business','psr_residence','psr_address','references','financial','bank_details','co_borrower','psr']);
const stageRoles = {Credit:['CREDIT','CREDIT_ANALYST','CREDIT_MANAGER','REGIONAL_CREDIT','CHIEF_CREDIT_OFFICER'],Application:['SM','BM'],'Pre-Ops':['PREOPS','OPS'],'Post-Ops':['POSTOPS']};
export function applicationSectionEditAccess(sectionCode, caseData, roleCodes = [], employeeId) {
  if (dataSections.has(sectionCode)) {
    const stage=caseData?.stage, roles=stageRoles[stage];
    const configured=(caseData?.configuration || caseData?.product_configuration)?.application_data_edit_stages ?? Object.keys(stageRoles);
    if (['Completed','Disbursed','Paid','Rejected','Cancelled','Declined','Lapsed','Expired'].includes(caseData?.status)) return {editable:false,reason:'This case is closed and read-only.'};
    if (stage==='Credit' && caseData?.credit_terms_locked && !caseData?.stage_move_open) return {editable:false,reason:'Application data is locked after Credit approval. Request a change.'};
    if (sectionCode==='loan_details' && caseData?.credit_terms_locked && !caseData?.stage_move_open) return {editable:false,reason:'Loan terms are locked after Credit approval. Request a Credit reappraisal.'};
    if (!roles || !Array.isArray(configured) || !configured.includes(stage)) return {editable:false,reason:'Application data is read-only at this stage. Request a change.'};
    if (!roles.some(role=>roleCodes.includes(role))) return {editable:false,reason:'Only '+roles.join(' or ')+' users can edit application data here.'};
    if ((stage!=='Credit'||caseData?.stage_move_open) && employeeId && caseData.assignee_user_id && Number(employeeId)!==Number(caseData.assignee_user_id) && !(stage==='Application' && roleCodes.includes('BM'))) return {editable:false,reason:'Only the assigned officer may edit this case.'};
    return {editable:true,reason:''};
  }
  const rule = SECTION_EDIT_RULES[sectionCode];
  if (!rule) return {editable: true, reason: ''};
  const stateAllowed = rule.states.some(([stage, status]) => stage === caseData?.stage && status === caseData?.status);
  if (!stateAllowed) {
    const current = [caseData?.stage, caseData?.sub_stage].filter(Boolean).join(' · ') || 'another workflow step';
    const target = ['borrower', 'loan_details', 'employment_income'].includes(sectionCode)
      ? 'Application Entry' : rule.states.map(([stage]) => stage).join(' or ');
    return {editable: false, reason: `${rule.label} can be edited only at its authorized workflow step. This case is currently at ${current}. Ask a team manager to return it to ${target}.`};
  }
  const roles = new Set(roleCodes || []);
  if (!roles.has('SUPER_ADMIN') && !rule.roles.some(role => roles.has(role))) {
    return {editable: false, reason: `Only ${rule.roles.join(' or ')} users can edit ${rule.label}. Sign in with an authorized role.`};
  }
  return {editable: true, reason: ''};
}
