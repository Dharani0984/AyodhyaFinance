const APPLICATION_LEAD_ROLES = new Set(['SM', 'BM', 'ADMIN', 'SUPER_ADMIN','PREOPS','OPS','PREOPS_OFFER','PRE_OPS','PREOPS_OFFICER','PRE_OPS_OFFICER']);
const CREDIT_WIDE_ROLES = new Set(['CREDIT', 'CREDIT_MANAGER', 'ADMIN', 'SUPER_ADMIN']);

export function isCreditAnalystOnly(session) {
  const roles = new Set(session?.role_codes || []);
  return roles.has('CREDIT_ANALYST') && ![...CREDIT_WIDE_ROLES].some(role => roles.has(role));
}

export function canReadApplicationLeadQueue(session) {
  return (session?.role_codes || []).some(role => APPLICATION_LEAD_ROLES.has(role));
}

export function onlyAssignedCreditCases(items) {
  return (Array.isArray(items) ? items : []).filter(item => item?.assigned_to_me === true);
}
