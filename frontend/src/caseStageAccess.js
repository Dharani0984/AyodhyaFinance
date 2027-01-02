// Presentation-only access. The API remains authoritative for branch scope,
// case assignment, approval routing and all writes.
const admin = ['ADMIN','SUPER_ADMIN'];
const credit = ['CREDIT','CREDIT_ANALYST','CREDIT_MANAGER','REGIONAL_CREDIT','CHIEF_CREDIT_OFFICER'];
const dataRoles = ['SM','BM','PREOPS','OPS',...credit,'PRESANCTION','POSTOPS','POST_OPS',...admin];
const downstream = ['SANCTION','POSTOPS','POST_OPS','QC','DISBURSEMENT'];
const dataStages = new Set(['Application','Pre-Ops','Pre-Sanction']);
const operationRoles = {
  Application:['SM','BM'],
  'Pre-Ops':['PREOPS','OPS','PREOPS_OFFER','PRE_OPS','PREOPS_OFFICER','PRE_OPS_OFFICER'],
  Credit:credit,
  'Pre-Sanction':['PRESANCTION'],
  Sanction:['SANCTION'],
  'Post-Ops':['POSTOPS','POST_OPS'],
  QC:['QC'],
  Disbursal:['DISBURSEMENT'],
};
export const commonCaseTabs = ['Borrower','Co-applicants and guarantors','Financial','Product details','Documents','Bureau','Bank summary','Bank accounts','Nominee and communication','PSR'];
export function caseStageAccess(stage, roles = [], inStageMove=false) {
  const has = allowed => allowed.some(role => roles.includes(role));
  const data = (inStageMove && has([...(operationRoles[stage]||[]),...admin])) || dataStages.has(stage) && (has(dataRoles) || (stage==='Application' && has(['SANCTION'])) || (stage==='Pre-Sanction' && has(downstream)));
  const operations = has([...admin,...(operationRoles[stage]||[])]);
  return {data,operations,navigate:data||operations};
}
export function resolveStageTab(tab, access) {
  if (['Query','Evidence','History','TAT'].includes(tab)) return tab;
  if (tab==='Stage' && access.operations) return tab;
  if (access.data && (commonCaseTabs.includes(tab)||['Custom','Guarantor','Rejected Docs'].includes(tab))) return tab;
  return access.operations?'Stage':access.data?'Borrower':'Unavailable';
}

// Respect branch-specific assignments when the session supplies them.
export function caseRolesForBranch(session, branch) {
  const roles=session?.role_codes||[];
  if (!Array.isArray(session?.stage_roles)) return roles;
  return [...new Set([...roles.filter(role=>admin.includes(role)),...session.stage_roles.filter(([id])=>Number(id)===Number(branch)).map(([,role])=>role)])];
}

// Administrative viewing access is not workflow decision authority.
export function caseViewOnly(record, roles=[], employeeId) {
  if(!record)return false;
  if(['Completed','Disbursed','Paid','Rejected','Cancelled','Declined','Lapsed','Expired'].includes(record.status))return true;
  const permitted=(operationRoles[record.stage]||[]).some(role=>roles.includes(role));
  if(!permitted)return true;
  return Boolean(record.stage!=='Credit'&&record.assignee_user_id&&employeeId&&Number(record.assignee_user_id)!==Number(employeeId)&&!(record.stage==='Application'&&roles.includes('BM')));
}
