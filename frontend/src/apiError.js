export function safeMessage(value, fallback='The request could not be completed. Please retry.') {
  if(typeof value!=='string'||!value.trim()||/^\s*[{[<]/.test(value)||/traceback|sqlalchemy|pymysql|password\s*[=:]|api[_ -]?key\s*[=:]|bearer\s+|mysql\+|(?:SELECT|INSERT|UPDATE|DELETE)\s+.*(?:FROM|INTO|SET)/i.test(value))return fallback;
  return value.trim().slice(0,1200);
}
export function formatApiError(data) {
  const detail = data?.detail;
  if (Array.isArray(detail)) return 'Check the entered values.';
  if (typeof detail === 'string') return safeMessage(detail);
  if (!detail || typeof detail !== 'object') return null;
  const array=value=>Array.isArray(value)?value:[];
  const readinessItems = array(detail.readiness?.items);
  const readinessFailures = readinessItems.filter(item => item && typeof item==='object' && !item.done).map(item => item.error
    || `${item.tab ? `${item.tab} · ` : ''}${item.label || item.rule_code || 'Required check is incomplete'}`);
  return [detail.message,
    ...array(detail.missing_fields || detail.errors).map(item => item?.message || item?.field_label || ''),
    ...array(detail.failures).map(item => item?.field ? `${item.field}: ${item.message || ''}` : item?.message || ''),
    ...readinessFailures, ...array(detail.missing_sections), ...array(detail.missing_documents)]
    .filter(value=>typeof value==='string'&&value.trim()).map(value=>safeMessage(value)).join(' · ') || 'Check the entered values.';
}
