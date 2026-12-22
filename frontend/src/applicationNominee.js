export function normalizeApplicationParties(payload = {}) {
  const rows = Array.isArray(payload.parties) ? payload.parties : [
    ...(Array.isArray(payload.co_applicants) ? payload.co_applicants.map(item=>({...item,party_type:'CO_APPLICANT'})) : []),
    ...(Array.isArray(payload.guarantors) ? payload.guarantors.map(item=>({...item,party_type:'GUARANTOR'})) : []),
  ];
  const normalized = rows.map((item,index)=>({
    party_id:String(item.party_id||`${String(item.party_type||'CO_APPLICANT').toUpperCase()}_${index+1}`),
    party_type:String(item.party_type||'CO_APPLICANT').toUpperCase(),
    full_name:String(item.full_name||item.name||'').trim(),
    date_of_birth:String(item.date_of_birth||item.dob||'').slice(0,10),
    relationship:String(item.relationship||item.relation||'').trim(),
    mobile:String(item.mobile||item.mobile_number||'').trim(),
    current_address:String(item.current_address||item.address||'').trim(),
    ...(item.pan?{pan:item.pan}:{}),
    ...(item.customer_code?{customer_code:item.customer_code,customer_id:item.customer_id}:{}),
  })).filter(item=>item.full_name);
  if (!rows.length) {
    if (payload.co_applicant_name) normalized.push({party_id:'CO_APPLICANT_1',party_type:'CO_APPLICANT',
      full_name:String(payload.co_applicant_name),date_of_birth:String(payload.co_applicant_date_of_birth||'').slice(0,10),
      relationship:String(payload.co_applicant_relation||'').trim(),mobile:String(payload.co_applicant_mobile||''),
      current_address:String(payload.co_applicant_address||'')});
    if (payload.guarantor_name) normalized.push({party_id:'GUARANTOR_1',party_type:'GUARANTOR',
      full_name:String(payload.guarantor_name),date_of_birth:String(payload.guarantor_date_of_birth||'').slice(0,10),
      relationship:String(payload.guarantor_relation||'').trim(),mobile:String(payload.guarantor_mobile||''),
      current_address:String(payload.guarantor_address||'')});
  }
  return normalized;
}

export function nomineeFromParty(party) {
  return {nominee_selection:party?'PARTY':'OTHER',nominee_party_id:party?.party_id||'',
    nominee_party_type:party?.party_type||'',nominee_name:party?.full_name||'',
    nominee_date_of_birth:party?.date_of_birth||'',nominee_relation:party?.relationship||'',
    nominee_mobile:party?.mobile||'',nominee_address:party?.current_address||''};
}

export function nomineeAgeOn(dateOfBirth, referenceDate = new Date()) {
  const birth=new Date(`${String(dateOfBirth||'').slice(0,10)}T00:00:00`);
  if(!dateOfBirth||Number.isNaN(birth.getTime()))return null;
  let age=referenceDate.getFullYear()-birth.getFullYear();
  if(referenceDate.getMonth()<birth.getMonth()||
    (referenceDate.getMonth()===birth.getMonth()&&referenceDate.getDate()<birth.getDate()))age-=1;
  return age;
}

export function validateApplicationNominee(values={}, config={}, referenceDate=new Date()) {
  const errors={};
  const selected=Boolean(values.nominee_party_id||values.nominee_selection==='OTHER'||values.nominee_name);
  if(config.required!==false&&!selected)errors.nominee_selection='Choose a party or Other person.';
  if(!selected)return errors;
  for(const [field,label] of [['nominee_name','Nominee name'],['nominee_date_of_birth','Date of birth'],
    ['nominee_relation','Relationship'],['nominee_mobile','Mobile'],['nominee_address','Address']]) {
    if(!String(values[field]||'').trim())errors[field]=`${label} is required.`;
  }
  const allowed=(config.allowed_relationships||[]).map(item=>String(item).toLowerCase());
  if(values.nominee_relation&&allowed.length&&!allowed.includes(String(values.nominee_relation).toLowerCase()))
    errors.nominee_relation='Choose an allowed nominee relationship.';
  const age=nomineeAgeOn(values.nominee_date_of_birth,referenceDate);
  const minAge=Number(config.minimum_age_years??18);
  if(age===null)errors.nominee_date_of_birth='Enter a valid nominee date of birth.';
  else if(age<minAge)errors.nominee_date_of_birth=`Nominee must be at least ${minAge} years old.`;
  return errors;
}
