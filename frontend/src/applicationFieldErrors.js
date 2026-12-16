const API_FIELD_ALIASES = {
  customer_name: 'customer_name', full_name: 'full_name', pan_number: 'pan',
  date_of_birth: 'date_of_birth', amount: 'requested_amount', requested_amount: 'requested_amount',
  term: 'tenure_months', tenure: 'tenure_months', email_address: 'email',
  document_category: 'document_code', category: 'document_code', upload: 'file',
};
const API_FIELD_LABELS = {pan_number:'PAN', pan:'PAN', customer_name:'Customer name', current_address:'Current address',
  requested_amount:'Loan amount', date_of_birth:'Date of birth', tenure_months:'Tenure', sourcing_employee_id:'SM / BM'};

function detailsOf(error) {
  if (error?.responseData?.detail) return error.responseData.detail;
  if (error?.detail) return error.detail;
  return null;
}

/** Convert FastAPI/Pydantic validation shapes to input-name keyed messages. */
export function mapApplicationFieldErrors(error) {
  const detail = detailsOf(error) || error?.responseData;
  const errors = {};
  const add = (field, message) => {
    const key = String(field || '').split('.').filter(Boolean).at(-1);
    if (!key || !message) return;
    const name = API_FIELD_ALIASES[key] || key;
    errors[name] = errors[name] ? `${errors[name]} ${message}` : String(message);
  };
  for (const fields of [detail?.field_errors, detail?.errors]) {
    if (fields && typeof fields === 'object' && !Array.isArray(fields)) {
      for (const [field, messages] of Object.entries(fields)) add(field, [messages].flat().join(' '));
    }
  }
  for(const failure of detail?.failed_rules||[]){
    const code=failure.rule_code||'';
    const field=code.startsWith('AGE_')?'date_of_birth':code.startsWith('AMOUNT_')?'requested_amount':'tenure_months';
    add(field,(code.includes('MIN')?'Minimum ':'Maximum ')+(field==='date_of_birth'?'age ':'allowed ')+failure.threshold+'.');
  }
  const items = [
    ...(Array.isArray(detail) ? detail : []),
    ...(Array.isArray(detail?.errors) ? detail.errors : []),
    ...(Array.isArray(detail?.missing_fields) ? detail.missing_fields : []),
    ...(Array.isArray(detail?.field_errors) ? detail.field_errors : []),
    ...(Array.isArray(error?.validationErrors) ? error.validationErrors : []),
  ];
  for (const item of items) {
    if (typeof item === 'string') {
      const key=String(item).split('.').filter(Boolean).at(-1);
      add(key, `${API_FIELD_LABELS[key]||key.replaceAll('_', ' ')} is required.`);
    }
    else if (item?.loc?.includes('parties')) {
      const [index,key] = item.loc.slice(item.loc.indexOf('parties')+1);
      add('party_'+index+'_'+key,item.msg || item.message);
    } else add(item?.field || item?.name || item?.loc?.slice?.(-1)?.[0], item?.message || item?.msg || item?.error);
  }
  if (detail?.field && (detail.message || error?.message)) add(detail.field, detail.message || error.message);
  return errors;
}

export function applicationErrorToast(errors) {
  const count = Object.keys(errors || {}).length;
  return count ? `${count} ${count === 1 ? 'field needs' : 'fields need'} attention.` : '';
}
