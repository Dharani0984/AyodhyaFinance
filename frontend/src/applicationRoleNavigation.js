const MENU_BY_ROLE = {
  SM: ['dashboard', 'leads', 'applications', 'reports'],
  BM: ['dashboard', 'leads', 'applications', 'reports'],
  PREOPS: ['dashboard', 'applications', 'reports'],
  CREDIT: ['dashboard', 'applications', 'reports'],
  CREDIT_ANALYST: ['dashboard', 'applications', 'reports'],
  CREDIT_MANAGER: ['dashboard', 'applications', 'reports'],
  SANCTION: ['dashboard', 'applications', 'reports'],
  POSTOPS: ['dashboard', 'applications', 'reports'],
  POST_OPS: ['dashboard', 'applications', 'reports'],
  QC: ['dashboard', 'applications', 'reports'],
  ADMIN: ['dashboard', 'allocation', 'leads', 'applications', 'masters', 'reports', 'governance', 'settings'],
  SUPER_ADMIN: ['dashboard', 'allocation', 'leads', 'applications', 'masters', 'reports', 'governance', 'settings'],
};

export function applicationMenuLabelsForRoles(roleCodes = [], flags = {}) {
  const allowed = new Set(['dashboard', 'applications', 'reports']);
  for (const role of roleCodes) for (const item of MENU_BY_ROLE[String(role).toUpperCase()] || []) allowed.add(item);
  if (flags.allocationManager || flags.superAdmin) allowed.add('allocation');
  if (flags.accessAdmin || flags.policyAdmin || flags.superAdmin) {
    allowed.add('masters'); allowed.add('settings');
  }
  if (flags.superAdmin) allowed.add('governance');
  return [...allowed];
}

export function filterApplicationNavigation(items = [], roleCodes = [], flags = {}) {
  const allowed = new Set(applicationMenuLabelsForRoles(roleCodes, flags));
  return items.filter(item => allowed.has(item.id));
}

export const SEEDED_ROLE_MENU_EXPECTATIONS = {
  SM: ['Dashboard', 'Leads', 'Applications', 'Reports'],
  BM: ['Dashboard', 'Leads', 'Applications', 'Reports'],
  PREOPS: ['Dashboard', 'Applications', 'Reports'],
  CREDIT: ['Dashboard', 'Applications', 'Reports'],
  SANCTION: ['Dashboard', 'Applications', 'Reports'],
  POSTOPS: ['Dashboard', 'Applications', 'Reports'],
  QC: ['Dashboard', 'Applications', 'Reports'],
  ADMIN: ['Dashboard', 'Allocation', 'Leads', 'Applications', 'Masters', 'Reports', 'Governance', 'Settings'],
};
