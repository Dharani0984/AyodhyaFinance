// The server's module grant is authoritative. Old LOS-only fixture payloads
// without a modules field are supported; an explicit empty grant is not.
export function workspaceModule(session, requested) {
  if (!session) return null;
  const modules = Array.isArray(session.modules) ? session.modules : ['LOS'];
  if (requested === 'lms' && modules.includes('LMS')) return 'LMS';
  if (modules.includes('LOS')) return 'LOS';
  if (modules.includes('LMS')) return 'LMS';
  return null;
}

export function scopedSession(session, module) {
  const grant = session?.module_access?.[module];
  if (!grant) return session;
  const branches = grant.branch_ids || [];
  return {...session, role_codes: grant.role_codes || [], branches,
    branch_options: (session.branch_options || []).filter(row => branches.includes(row.id)),
    stage_roles: (session.stage_roles || []).filter(([branch, role]) => branches.includes(branch) && grant.role_codes.includes(role)),
    review_roles: (session.review_roles || []).filter(([branch, role]) => branches.includes(branch) && grant.role_codes.includes(role)),
    entry_branches: (session.entry_branches || []).filter(branch => branches.includes(branch)),
    preops_branches: (session.preops_branches || []).filter(branch => branches.includes(branch)),
  };
}
