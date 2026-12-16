/** Read the server's rule-registry result without inventing client-side rules. */
export function applicationReadinessState(result, error = '') {
  const items = Array.isArray(result?.items) ? result.items : [];
  const failed = Boolean(error || result?.error || !result || items.length === 0);
  return {
    items,
    error: error || result?.error || (!result ? 'Readiness has not been checked' : items.length === 0 ? 'No readiness rules are configured' : ''),
    canSubmit: !failed && result?.ready === true && items.every(item => item.done === true),
    completed: items.filter(item => item.done === true).length,
    required: items.length,
  };
}

const legacyTabMetadata = {
  Summary: {required:false},
  Borrower: {section_codes:['borrower']},
  Financial: {section_codes:['employment_income']},
  'Co-applicants & Guarantors': {section_codes:['co_applicants_guarantors'],required:false},
  References: {section_codes:['references']},
  Communication: {section_codes:['communication']},
  PSR: {section_codes:['psr'],required:false},
  Fees: {required:false},
  Timeline: {required:false},
  TAT: {required:false},
  Query: {required:false},
  Deviation: {required:false},
  Bureau: {owner:'Pre-Ops',required_at_stage:'Pre-Ops'},
  'Bank Summary': {owner:'Credit',required_at_stage:'Credit'},
};
const stageOrder = {APPLICATION: 1, 'APPLICATION ENTRY': 1, PRE_OPS: 2, 'PRE-OPS': 2, CREDIT: 3};
function normStage(value) { return String(value || 'APPLICATION').replaceAll('-', '_').replaceAll(' ', '_').toUpperCase(); }

/** Group the server rule-registry output into the configured application tabs. */
export function applicationTabStatuses(tabs = [], result = null, saved = [], stepState = {}) {
  const rules = Array.isArray(result?.items) ? result.items : [];
  return tabs.map((item, index) => {
    const tab = typeof item === 'string' ? {label: item, code: item.toLowerCase().replaceAll(/[^a-z0-9]+/g, '_'), ...legacyTabMetadata[item]} : item;
    const label = tab.label || tab.code || `Tab ${index + 1}`;
    const owner = tab.owner || 'Application';
    const requiredAt = tab.required_at_stage || 'Application';

    const futureOwner = (stageOrder[normStage(requiredAt)] || 1) > 1;
    const sectionCodes = new Set(tab.section_codes || (tab.section_code ? [tab.section_code] : []));
    const matching = rules.filter(rule => rule.tab === label || (rule.section_code && sectionCodes.has(rule.section_code)) ||
      (label === 'Documents' && rule.step === 'Documents Upload'));
    const required = tab.required !== false || matching.length>0;
    if (futureOwner) return {code: tab.code || String(index), label, owner, required, done: false,
      status: ['Bureau','Bank Summary'].includes(label)?'Pending (Pre-Ops)':`Pending (${owner})`, pending: false, blocked_at_this_stage: false, rules: matching};
    if (!required) return {code: tab.code || String(index), label, owner, required: false,
      done: label==='Summary' ? result?.ready===true : label==='PSR' ? stepState['PSR Upload']==='Completed' : saved.some(row=>sectionCodes.has(row.section_code)&&row.completion_status==='COMPLETE'), status: 'Optional', pending: false, blocked_at_this_stage: false, rules: matching};
    if (!matching.length) return {code: tab.code || String(index), label, owner, required: true,
      done: false, status: 'Not configured', pending: true, blocked_at_this_stage: true, rules: []};
    const done = matching.every(rule => rule.done === true);
    return {code: tab.code || String(index), label, owner, required: true, done,
      status: done ? 'Completed' : 'Pending', pending: !done, blocked_at_this_stage: !done, rules: matching};
  });
}

/** Use only the server-confirmed intake link, never infer one from a case number. */
export function intakeWorkspaceSearch(record, header, branch) {
  const id = Number(header?.application_stage_case_id);
  if (record?.stage !== 'Application' || !Number.isSafeInteger(id) || id <= 0 || !branch) return null;
  return '?' + new URLSearchParams({branch:String(branch),application_lead:String(id)}).toString();
}
