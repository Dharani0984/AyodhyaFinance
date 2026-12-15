export function formatApiError(data) {
  const detail = data?.detail;
  if (Array.isArray(detail)) return 'Check the entered values.';
  if (typeof detail === 'string') return detail;
  if (!detail || typeof detail !== 'object') return null;
  const readinessItems = detail.readiness?.items || [];
  const readinessFailures = readinessItems.filter(item => !item.done).map(item => item.error
    || `${item.tab ? `${item.tab} · ` : ''}${item.label || item.rule_code || 'Required check is incomplete'}`);
  return [detail.message,
    ...(detail.missing_fields || detail.errors || []).map(item => item?.message || item?.field_label || ''),
    ...(detail.failures || []).map(item => item?.field ? `${item.field}: ${item.message || ''}` : item?.message || ''),
    ...readinessFailures, ...(detail.missing_sections || []), ...(detail.missing_documents || [])]
    .filter(Boolean).join(' · ') || 'Check the entered values.';
}
