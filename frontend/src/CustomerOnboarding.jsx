import React,{useState} from 'react';
import {mapApplicationFieldErrors,applicationErrorToast} from './applicationFieldErrors';

const choices={
  prefix:['Mr','Ms','Mrs','Dr','Mx'],
  gender:['Male','Female','Other','Prefer not to say'],
  marital_status:['Single','Married','Divorced','Widowed','Separated'],
  residential_status:['Resident','Non-resident'],
  occupation_type:['Salaried','Self-employed','Other'],
  income_category:['Salary','Business','Pension','Other'],
  residence_type:['OWNED','RENTED','FAMILY','EMPLOYER','OTHER'],
  preferred_language:['English','Telugu','Hindi','Kannada','Tamil','Other'],
};
const occupations={'Salaried':['Private employee','Government employee','Public sector','Other salaried'],
 'Self-employed':['Professional','Business owner','Trader','Other self-employed'],
 'Other':['Retired','Homemaker','Student','Other']};
const proofs=['AADHAAR','PASSPORT','VOTER_ID','DRIVING_LICENCE','OTHER'];
const required=['prefix','first_name','last_name','father_name','mother_name','gender','marital_status','residential_status','occupation_type','sub_occupation_type','income_category','email','pan'];
const addressFields=[['house','House name / number'],['street','Street / lane'],['landmark','Landmark'],['place','Locality / place'],['pincode','PIN code'],['district','District'],['proof','Linked address proof'],['landline','Landline']];
function initial(detail){
  const names=(detail.customer_name||'').trim().split(/\s+/);
  return {first_name:names[0]||'',last_name:names.length>1?names.at(-1):'',middle_name:names.slice(1,-1).join(' '),
    email:detail.email||'',pan:detail.pan||'',same_address:false,...detail.payload?.customer_onboarding_draft};
}
function age(dob){
  if(!dob)return '—';
  const today=new Date(),birth=new Date(dob+'T00:00:00');
  if(Number.isNaN(+birth))return '—';
  return today.getFullYear()-birth.getFullYear()-Number(today.getMonth()<birth.getMonth()||(today.getMonth()===birth.getMonth()&&today.getDate()<birth.getDate()));
}
export default function CustomerOnboarding({detail,request,onComplete,onError,onNotice}){
  const [data,setData]=useState(()=>initial(detail)),[errors,setErrors]=useState({}),[busy,setBusy]=useState(false),[locations,setLocations]=useState({});
  const [tab,setTab]=useState('personal');
  const [draftSaved,setDraftSaved]=useState(false);
  const update=(key,value)=>{
    setData(prev=>({...prev,[key]:value,...(key==='occupation_type'?{sub_occupation_type:''}:{})}));
    setErrors(prev=>{const next={...prev};delete next[key];return next;});setDraftSaved(false);
    if(key.endsWith('_pincode'))setLocations(prev=>({...prev,[key.split('_')[0]]:null}));
  };
  const lookup=async(kind)=>{
    const key=kind+'_pincode', pin=data[key];
    if(!/^\d{6}$/.test(pin||'')){setErrors(prev=>({...prev,[key]:'Enter a six-digit PIN code'}));return;}
    try{const location=await request('/los/application/pincodes/'+pin);setLocations(prev=>({...prev,[kind]:{...location,pin}}));setErrors(prev=>{const next={...prev};delete next[key];return next;});}
    catch(e){setLocations(prev=>({...prev,[kind]:null}));setErrors(prev=>({...prev,[key]:e.message}));}
  };
  function field(key,label,{type='text',options=choices[key],required:mandatory=required.includes(key),readOnly=false,value,blur}={}){
    const shown=value??data[key]??'';
    return <label key={key}><span>{label}{mandatory&&<span className="customer-required"> *</span>}</span>{options?
      <select name={key} value={shown} aria-invalid={!!errors[key]} required={mandatory} onChange={e=>update(key,e.target.value)}><option value="">Select</option>{options.map(item=><option key={item} value={item}>{item.replaceAll('_',' ')}</option>)}</select>:
      <input name={key} value={shown} type={type} required={mandatory} readOnly={readOnly} aria-invalid={!!errors[key]}
        maxLength={254} onChange={e=>update(key,e.target.value)} onBlur={blur}/>}
      {errors[key]&&<small className="application-field-error">{errors[key]}</small>}</label>;
  }
  const address=(kind)=>{const found=locations[kind]?.pin===data[kind+'_pincode']?locations[kind]:null;return <div className="form-grid">
    {addressFields.map(([key,label])=>field(kind+'_'+key,label,{required:key!=='landline',options:key==='proof'?proofs:undefined,blur:key==='pincode'?()=>lookup(kind):undefined}))}
    <label>State<input value={found?.state||''} readOnly placeholder="From PIN lookup"/></label>
    <label>City / town<input value={found?.city||''} readOnly placeholder="From PIN lookup"/></label>
    <button type="button" className="secondary" onClick={()=>lookup(kind)}>Look up PIN code</button>
  </div>};
  const personalKeys=[...required,...(data.marital_status==='Married'?['spouse_name']:[])];
  const personalMissing=personalKeys.filter(k=>!String(data[k]||'').trim()).length;
  const addressMissing=['current',...(data.same_address?[]:['permanent'])].flatMap(kind=>addressFields.filter(([key])=>key!=='landline').map(([key])=>kind+'_'+key)).filter(k=>!String(data[k]||'').trim()).length;
  async function save(final){
    setBusy(true);setErrors({});
    try{if(final){const result=await request('/los/application/leads/'+detail.id+'/convert',{profile:data},'POST');onNotice('Customer '+result.customer_code+' created or linked. Application '+result.application_number+' is ready.');await onComplete(result);}
      else{await request('/los/application/leads/'+detail.id+'/customer-profile',data,'PUT');setDraftSaved(true);onNotice('Customer details draft saved. No customer ID has been created.');}}
    catch(e){const mapped=mapApplicationFieldErrors(e);setErrors(mapped);const first=Object.keys(mapped)[0];
      if(first){setTab(first.startsWith('current_')||first.startsWith('permanent_')?'address':'personal');setTimeout(()=>document.querySelector('.customer-onboarding [name="'+CSS.escape(first)+'"]')?.focus(),0);}
      onError(Object.keys(mapped).length?applicationErrorToast(mapped):e.message);
    }finally{setBusy(false);}
  }
  return <section className="panel entry application-stage-form customer-onboarding">
    <div className="register-head"><div><h2>Customer creation</h2><p>Complete personal and address details to create the customer ID and continue to Application Entry.</p></div><span className="status-pill">Customer ID not created</span></div>
    <nav className="customer-steps" aria-label="Customer creation sections">
      <button type="button" className={tab==='personal'?'selected':''} onClick={()=>setTab('personal')}><strong>Personal details</strong><small>{personalMissing?personalMissing+' required fields pending':'Required fields entered'}</small></button>
      <button type="button" className={tab==='address'?'selected':''} onClick={()=>setTab('address')}><strong>Address details</strong><small>{addressMissing?addressMissing+' required fields pending':'Required fields entered'}</small></button>
      <button type="button" className={tab==='review'?'selected':''} onClick={()=>setTab('review')}><strong>Review and submit</strong><small>Customer registration</small></button>
    </nav>
    <fieldset disabled={busy} className="customer-profile-fields">
      {tab==='personal'&&<>
        <h3>Identity and contact</h3><p className="customer-help">Mobile and date of birth come from the lead; age is calculated automatically. PAN is locked if it was supplied when registering the lead.</p><div className="form-grid">
          {field('prefix','Prefix')}{field('first_name','First name')}{field('middle_name','Middle name')}{field('last_name','Last name')}
          {field('customer_type','Customer type',{readOnly:true,value:'Individual'})}{field('mobile','Mobile number',{readOnly:true,value:detail.mobile})}
          {field('date_of_birth','Date of birth',{readOnly:true,value:detail.date_of_birth,type:'date'})}{field('age','Age',{readOnly:true,value:age(detail.date_of_birth)})}
          {field('gender','Gender')}{field('email','Email',{type:'email'})}{field('pan','PAN',{readOnly:!!detail.pan})}
          {field('father_name','Father name')}{field('mother_name','Mother name')}{field('marital_status','Marital status')}
          {data.marital_status==='Married'&&field('spouse_name','Spouse name',{required:true})}
          {field('residential_status','Residential status')}{field('qualification','Qualification')}{field('preferred_language','Preferred language')}
        </div>
        <h3>Occupation and income</h3><div className="form-grid">
          {field('occupation_type','Occupation type')}{field('sub_occupation_type','Sub occupation type',{options:occupations[data.occupation_type]||[]})}
          {field('industry_type','Industry type')}{field('nature_of_occupation','Nature of occupation')}{field('occupation_since','Occupation effective from',{type:'date'})}
          {field('experience_months','Professional experience (months)',{type:'number'})}{field('income_category','Income category')}
          {field('monthly_income','Monthly income',{type:'number'})}{field('yearly_income','Yearly income',{readOnly:true,value:data.monthly_income?String(Number(data.monthly_income)*12):''})}
          {field('additional_income_quantum','Additional income')}{field('gstin','GSTIN (if applicable)')}
        </div>
        <h3>Household and referral</h3><div className="form-grid">
          {field('residence_type','Residence type')}{field('residence_months','Residence vintage (months)',{type:'number'})}{field('dependants','Dependants',{type:'number'})}
          {field('residence_location_category','Residence location category')}{field('market_feedback','Market feedback')}
          {field('existing_association','Existing association',{options:['Yes','No']})}
          {field('sourcing_officer','Canvassed by employee',{readOnly:true,value:detail.sourcing_employee_name_snapshot})}
          {field('referred_customer_code','Referred by customer ID')}
        </div><button type="button" className="accent" onClick={()=>setTab('address')}>Continue to address</button>
      </>}
      {tab==='address'&&<><h3>Communication / current address</h3>{address('current')}
        <label className="customer-same-address"><input type="checkbox" checked={!!data.same_address} onChange={e=>update('same_address',e.target.checked)}/> Permanent address is the same as communication address</label>
        {!data.same_address&&<><h3>Permanent address</h3>{address('permanent')}</>}
        <button type="button" className="accent" onClick={()=>setTab('review')}>Continue to review</button></>}
      {tab==='review'&&<div className="customer-review"><h3>Review submitted details</h3>
        <p>{[data.prefix,data.first_name,data.middle_name,data.last_name].filter(Boolean).join(' ')} · {detail.mobile?.slice(-4).padStart(10,'•')}</p>
        <p>Personal details: {personalMissing?personalMissing+' fields missing':'Required fields entered'}</p><p>Address details: {addressMissing?addressMissing+' fields missing':'Required fields entered'}</p>
        <p>Customer registration does not verify KYC, identity evidence or bank account. Those checks remain in the existing Application and Pre-Ops workflow.</p>
        <button type="button" onClick={()=>setTab('personal')}>{personalMissing?'Complete personal details':'Edit personal details'}</button>
        <button type="button" onClick={()=>setTab('address')}>{addressMissing?'Complete address details':'Edit address details'}</button>
      </div>}
    </fieldset>
    <div className="form-actions customer-onboarding-actions"><button type="button" disabled={busy} onClick={()=>save(false)}>Save customer draft</button>
      <button type="button" className="accent" disabled={busy||Boolean(detail.conversion_blocker)||personalMissing>0||addressMissing>0||tab!=='review'} onClick={()=>save(true)}>{busy?'Saving…':'Submit customer and proceed'}</button>
      <small role="status">{draftSaved?'Draft saved.':detail.conversion_blocker|| (personalMissing||addressMissing? 'Enter all required personal and address fields before submitting.':tab!=='review'?'Review the customer details before submitting.':'Customer ID is assigned by the server on submission.')}</small>
    </div>
  </section>;
}

export function RegisteredCustomerProfile({profile}){
  if(!profile)return null;
  const personal=[['prefix','Prefix'],['first_name','First name'],['middle_name','Middle name'],['last_name','Last name'],
    ['father_name','Father name'],['mother_name','Mother name'],['gender','Gender'],['marital_status','Marital status'],
    ['spouse_name','Spouse name'],['residential_status','Residential status'],['occupation_type','Occupation type'],
    ['sub_occupation_type','Sub occupation type'],['industry_type','Industry type'],['nature_of_occupation','Nature of occupation'],
    ['occupation_since','Occupation effective from'],['experience_months','Experience (months)'],['income_category','Income category'],
    ['monthly_income','Monthly income'],['yearly_income','Yearly income'],['residence_type','Residence type'],
    ['residence_months','Residence vintage (months)'],['dependants','Dependants'],['qualification','Qualification'],
    ['preferred_language','Preferred language'],['existing_association','Existing association'],
    ['residence_location_category','Residence location category'],['additional_income_quantum','Additional income'],
    ['market_feedback','Market feedback'],['gstin','GSTIN'],['referred_customer_code','Referred customer ID']];
  const fields=(entries)=><dl className="customer-profile-summary-grid">{entries.map(([key,label])=><div key={key}><dt>{label}</dt><dd>{profile[key]||'Not recorded'}</dd></div>)}</dl>;
  return <details className="panel entry customer-profile-summary"><summary>View registered customer profile</summary>
    <p>Original customer registration snapshot. Application-specific details and Pre-Ops verification are separate.</p>
    <h3>Personal details</h3>{fields(personal)}
    {['current','permanent'].map(kind=><React.Fragment key={kind}><h3>{kind==='current'?'Communication address':'Permanent address'}</h3>{fields([...addressFields,['state','State'],['city','City / town']].map(([key,label])=>[kind+'_'+key,label]))}</React.Fragment>)}
  </details>;
}
