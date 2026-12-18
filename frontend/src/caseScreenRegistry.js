// The backend workflow menu validator permits only screens registered here.
// The current main.jsx switch mounts the owner for each registered case tab.
export const CASE_SCREEN_REGISTRY = Object.freeze({
  Borrower: 'Borrower',
  Guarantor: 'Guarantor',
  PSR: 'PSR',
  Bureau: 'Bureau',
  'Bank summary': 'Bank summary',
  Deviation: 'Deviation',
  Query: 'Query',
  Stage: 'Stage',
  Financial: 'Financial',
  Agreement: 'Agreement',
  Disbursal: 'Disbursal',
  QC: 'QC',
  'Rejected Docs': 'Rejected Docs',
  TAT: 'TAT',
  Custom: 'Custom',
});

export function resolveCaseScreen(screenKey) {
  return CASE_SCREEN_REGISTRY[screenKey] || null;
}

export function defaultCaseDetailScreen(stage, firstConfiguredScreen) {
  return ['pre-ops','credit','pre-sanction','sanction','post-ops','qc','disbursal'].includes(String(stage || '').toLowerCase())
    ? CASE_SCREEN_REGISTRY.Stage
    : resolveCaseScreen(firstConfiguredScreen);
}
