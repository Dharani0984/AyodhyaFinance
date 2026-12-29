import {GuardedAction} from './WorkflowUI';
import React, {useEffect, useMemo, useState} from 'react';
import {DataTable,DiffViewer,useModalFocus,useDraftBaseline,useDiscardGuard} from './admin/SharedComponents';

const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata'}).format(new Date());
const EXCEL_PRODUCTS=[
  ['HOUSING','Housing Loan'],['LAP_MORTGAGE','Loan Against Property'],
  ['GOLD_LOAN','Gold Loan'],['CAR_LOAN','Car Loan (four-wheeler)'],
  ['TWO_WHEELER_LOAN','Two-Wheeler Loan'],['THREE_WHEELER_LOAN','Three-Wheeler Loan'],
  ['COMMERCIAL_VEHICLE_LOAN','Commercial Vehicle Loan'],
  ['PERSONAL_EMPLOYEE','Personal / Employee Loan'],['CONSUMER_DURABLE_LOAN','Consumer Durable Loan'],
  ['EDUCATION_LOAN','Education Loan'],['BNPL','Buy Now, Pay Later'],['SME_BUSINESS','SME / Business Loan'],
];
const EXCEL_CODES=new Set(EXCEL_PRODUCTS.map(([code])=>code));
const POLICY_FIELDS=[
  ['age_min_at_application_years','Minimum age at application (years)','Applicant age floor in completed years.'],
  ['age_max_at_application_years','Maximum age at application (years)','Applicant age ceiling in completed years.'],
  ['age_max_at_maturity_years','Maximum age at maturity (years)','Maximum age when the loan ends.'],
  ['foir_max_pct','Maximum FOIR (%)','Maximum allowed fixed obligation to income ratio.'],
  ['bureau_min_score','Minimum bureau score','Minimum bureau score for the product.'],
  ['ltv_max_pct','Maximum LTV (%)','Maximum loan-to-value percentage.'],
  ['employer_min_months','Minimum employment period (months)','Minimum months with the current employer.'],
  ['credit_rate_bands','Credit rate bands','Allowed interest rates by loan amount and bureau score.'],
  ['credit_approval_authority_matrix','Credit Approval authority matrix','Ordered approval levels and amount limits.'],
  ['credit_deviation_approval_matrix','Deviation types and approval limits','Ordered limits per deviation type and Credit authority.'],
  ['company_profile','Company profile','Public legal identity and registered office; Global default only.'],
];
const JSON_POLICIES=['credit_rate_bands','credit_approval_authority_matrix','credit_deviation_approval_matrix','company_profile'];
const POLICY_BY_KEY=Object.fromEntries(POLICY_FIELDS.map(([key,label,description])=>[key,{key,label,description}]));
const productLabel=code=>EXCEL_PRODUCTS.find(([item])=>item===code)?.[1]||(['GLOBAL_DEFAULT','GLOBAL'].includes(code)?'Global default':code);
const policyLabel=row=>POLICY_BY_KEY[row.policy_key]?.label||row.description||row.policy_key;
const parsePolicyValue=(key,value)=>{
  if(POLICY_BY_KEY[key]&&!JSON_POLICIES.includes(key)){
    if(value.trim()==='')throw new Error('Enter a value for this policy.');
    const number=Number(value);if(!Number.isFinite(number))throw new Error('Enter a valid number.');return number;
  }
  try{return JSON.parse(value);}catch{throw new Error('Policy value must be valid JSON.');}
};
const prettyDate=value=>value?new Date(value).toLocaleString():'—';

export default function PolicyMaster({request,session}) {
  const [items,setItems]=useState([]);const [products,setProducts]=useState([]);const [scope,setScope]=useState('ALL');
  const [search,setSearch]=useState('');const [keyFilter,setKeyFilter]=useState('ALL');
  const [page,setPage]=useState(1);const [pageSize,setPageSize]=useState(10);
  const [selected,setSelected]=useState(null);const [history,setHistory]=useState([]);
  const [value,setValue]=useState('');const [reason,setReason]=useState('');
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [loadError,setLoadError]=useState('');
  const draft=useDraftBaseline({value,reason});
  const {close}=useDiscardGuard({open:Boolean(selected),dirty:draft.dirty,busy,onClose:()=>setSelected(null)});
  const dialogRef=useModalFocus(Boolean(selected),close);
  const [newPolicy,setNewPolicy]=useState({product_code:'GLOBAL_DEFAULT',policy_key:'age_min_at_application_years',description:POLICY_BY_KEY.age_min_at_application_years.description,policy_value:'',effective_from:today(),change_reason:''});
  const direct=Boolean(session?.role_codes?.some(role=>['ADMIN','SUPER_ADMIN'].includes(role)));
  const canEdit=direct||Boolean(session?.can_edit_policy);const canApprove=Boolean(session?.can_approve_policy);
  const supportsDirect=key=>Boolean(POLICY_BY_KEY[key]||key==='employment_min_current_job_months');
  const directSelected=direct&&supportsDirect(selected?.policy_key);

  async function reload(){
    setLoadError('');
    const [result,catalog]=await Promise.all([request('/policies'),request('/masters/products')]);
    setItems(result.items||[]);
    const codes=[...new Set((catalog.items||[]).map(item=>item.product_code).filter(code=>EXCEL_CODES.has(code)))];
    setProducts(codes);
  }
  useEffect(()=>{reload().catch(failure=>setLoadError(failure.message||'Policies could not be loaded. Retry.'));},[]);
  useEffect(()=>{setPage(1);},[scope,search,keyFilter,pageSize]);

  const latest=useMemo(()=>{
    const visible=items.filter(item=>(item.product_code==='GLOBAL'||item.product_code==='GLOBAL_DEFAULT'||EXCEL_CODES.has(item.product_code))&&(scope==='ALL'||item.product_code===scope));
    const map=new Map();
    for(const item of visible){const key=item.product_code+'|'+item.policy_key;const old=map.get(key);const active=row=>row?.status==='APPROVED'&&row.effective_from<=today()&&(!row.effective_to||row.effective_to>=today());if(!old||(direct&&active(item)!==active(old)?active(item):old.version<item.version))map.set(key,item);}
    return [...map.values()].sort((left,right)=>productLabel(left.product_code).localeCompare(productLabel(right.product_code))||policyLabel(left).localeCompare(policyLabel(right)));
  },[items,scope,direct]);
  const policyKeys=useMemo(()=>[...new Set(latest.map(item=>item.policy_key))].sort(),[latest]);
  const filtered=useMemo(()=>{
    const needle=search.trim().toLowerCase();
    return latest.filter(item=>{
      if(keyFilter!=='ALL'&&item.policy_key!==keyFilter)return false;
      if(!needle)return true;
      return [item.product_code,productLabel(item.product_code),item.policy_key,policyLabel(item),item.description,item.status]
        .some(field=>String(field||'').toLowerCase().includes(needle));
    });
  },[latest,search,keyFilter]);
  const pageCount=Math.max(1,Math.ceil(filtered.length/pageSize));
  const currentPage=Math.min(page,pageCount);
  const pageRows=filtered.slice((currentPage-1)*pageSize,currentPage*pageSize);
  const firstRow=filtered.length?(currentPage-1)*pageSize+1:0;
  const lastRow=Math.min(currentPage*pageSize,filtered.length);

  function open(row){const next=JSON.stringify(POLICY_BY_KEY[row.policy_key]&&!JSON_POLICIES.includes(row.policy_key)?(row.policy_value?.value??row.policy_value):row.policy_value,null,2);draft.markClean({value:next,reason:''});setSelected({...row,status:row.legacy_status||row.status});setValue(next);setReason('');setHistory([]);setError('');}
  async function loadHistory(row){
    if(selected?.id!==row.id)open(row);setBusy(true);
    try{const response=await request(`/policies/${row.product_code}/${row.policy_key}/history`);setHistory(response.items||[]);}
    catch(failure){setError(failure.message||'Policy history could not be loaded. Retry.');}
    finally{setBusy(false);}
  }
  async function save(){
    let parsed;try{parsed=parsePolicyValue(selected.policy_key,value);}catch(failure){setError(failure.message);return;}
    setBusy(true);setError('');
    try{await request('/policies/'+selected.id+(directSelected?'?direct=true':''),{policy_value:parsed,description:selected.description,...(directSelected?{}:{effective_from:selected.effective_from,effective_to:selected.effective_to}),change_reason:reason||'Updated policy value'},'PUT');await reload();setSelected(null);}
    catch(failure){setError(failure.message||'Policy draft could not be saved. Retry.');}
    finally{setBusy(false);}
  }
  async function createDraft(event){
    event.preventDefault();let parsed;
    try{const key=newPolicy.policy_key==='custom'?newPolicy.custom_policy_key:newPolicy.policy_key;parsed=parsePolicyValue(key,newPolicy.policy_value);}
    catch(failure){setLoadError(failure.message);return;}
    setBusy(true);setLoadError('');
    try{
      const key=newPolicy.policy_key==='custom'?newPolicy.custom_policy_key:newPolicy.policy_key;
      const payload={...newPolicy,policy_key:key,policy_value:parsed};
      if(direct&&supportsDirect(key)){delete payload.effective_from;delete payload.effective_to;}
      await request('/policies'+(direct&&supportsDirect(key)?'?direct=true':''),payload,'POST');
      const defaultKey='age_min_at_application_years';
      setNewPolicy({...newPolicy,policy_key:defaultKey,description:POLICY_BY_KEY[defaultKey].description,policy_value:'',change_reason:'',custom_policy_key:''});
      await reload();
    }catch(failure){setLoadError(failure.message||'Policy draft could not be created. Retry.');}
    finally{setBusy(false);}
  }
  async function startDraft(){
    setBusy(true);setError('');
    try{const row=await request('/policies/'+selected.id+'/draft',{},'POST');await reload();open(row);}
    catch(failure){setError(failure.message||'A new policy version could not be created. Retry.');}
    finally{setBusy(false);}
  }
  async function decide(action){
    setBusy(true);setError('');
    try{await request('/policies/'+selected.id+'/'+action,{remarks:reason},'POST');await reload();setSelected(null);}
    catch(failure){setError(failure.message||'The policy decision could not be saved. Retry.');}
    finally{setBusy(false);}
  }
  async function deactivate(){
    setBusy(true);setError('');
    try{await request('/policies/'+selected.id,undefined,'DELETE');await reload();setSelected(null);}
    catch(failure){setError(failure.message||'The policy could not be deactivated. Retry.');}
    finally{setBusy(false);}
  }

  return <section className="policy-master-page">
    <div className="page-heading"><div><span className="eyebrow">ADMIN · POLICY CONTROL</span><h1>Policy master</h1><p>{direct?'Edit current supported policy values. Earlier values remain in History. Lending approval controls remain unchanged.':'Product-specific rules override global defaults. Policy review access.'}</p></div><span className="checklist-permission">{direct?'Administrator':canEdit?'Maker access':canApprove?'Checker access':'Read only'}</span></div>
    {loadError&&<div className="policy-error" role="alert"><span>{loadError}</span><button className="secondary" type="button" onClick={()=>reload().catch(failure=>setLoadError(failure.message||'Policies could not be loaded. Retry.'))}>Retry</button></div>}
    <section className="panel policy-scope-filter">
      <label>Product scope<select value={scope} onChange={event=>setScope(event.target.value)}><option value="ALL">All products and defaults</option><option value="GLOBAL_DEFAULT">Global default</option>{products.map(code=><option key={code} value={code}>{productLabel(code)}</option>)}</select></label>
      <span>{latest.length} policies</span>
    </section>
    <section className="panel policy-list-tools" aria-label="Find policies">
      <label>Search<input type="search" value={search} onChange={event=>setSearch(event.target.value)} placeholder="Search product, policy name or key" /></label>
      <label>Policy key<select value={keyFilter} onChange={event=>setKeyFilter(event.target.value)}><option value="ALL">All policy keys</option>{policyKeys.map(key=><option key={key} value={key}>{key}</option>)}</select></label>
      <span className="policy-result-count">Showing {firstRow}–{lastRow} of {filtered.length}</span>
    </section>
    {canEdit&&<form className="panel policy-new-form" onSubmit={createDraft}>
      <div className="policy-form-heading"><h2>{direct?'Add policy':'Create policy draft'}</h2></div>
      <div className="policy-form-fields">
        <label>Scope<select value={newPolicy.product_code} onChange={event=>setNewPolicy({...newPolicy,product_code:event.target.value})}><option value="GLOBAL_DEFAULT">Global default</option>{products.map(code=><option key={code} value={code}>{productLabel(code)}</option>)}</select></label>
        <label>Policy to configure<select required value={newPolicy.policy_key} onChange={event=>{const key=event.target.value;const field=POLICY_BY_KEY[key];setNewPolicy({...newPolicy,policy_key:key,product_code:key==='company_profile'?'GLOBAL_DEFAULT':newPolicy.product_code,description:field?.description||'',policy_value:''});}}>{POLICY_FIELDS.map(([key,label])=><option key={key} value={key}>{label}</option>)}<option value="custom">Custom policy (advanced)</option></select></label>
        {newPolicy.policy_key==='custom'&&<label>Policy key<input required pattern="[a-z][a-z0-9_]*" value={newPolicy.custom_policy_key||''} onChange={event=>setNewPolicy({...newPolicy,custom_policy_key:event.target.value})} placeholder="policy_key" /></label>}
        <label>Description<input required value={newPolicy.description} onChange={event=>setNewPolicy({...newPolicy,description:event.target.value})} /></label>
        <label className="policy-json-field">Value {POLICY_BY_KEY[newPolicy.policy_key]&&!JSON_POLICIES.includes(newPolicy.policy_key)?'(number)':'(JSON)'}{POLICY_BY_KEY[newPolicy.policy_key]&&!JSON_POLICIES.includes(newPolicy.policy_key)?<input required type="number" step="any" value={newPolicy.policy_value} onChange={event=>setNewPolicy({...newPolicy,policy_value:event.target.value})} />:<textarea required rows={5} spellCheck="false" value={newPolicy.policy_value} onChange={event=>setNewPolicy({...newPolicy,policy_value:event.target.value})} />}{newPolicy.policy_key==='credit_rate_bands'&&<small>Enter bands with min_amount, max_amount, min_score, max_score, annual_rate_pct, rate_min_pa and rate_max_pa.</small>}{newPolicy.policy_key==='credit_approval_authority_matrix'&&<small>Use ordered Credit approval roles and increasing amount limits.</small>}{newPolicy.policy_key==='credit_deviation_approval_matrix'&&<small>Enter rules with deviation_type, max_amount, max_count and role (Credit approval role). Null means unlimited.</small>}{newPolicy.policy_key==='company_profile'&&<small>Use Global default with legal_name, registered_office, city, state and postal_code. Do not enter credentials.</small>}</label>
        {(!direct||!supportsDirect(newPolicy.policy_key))&&<label>Effective from<input required type="date" value={newPolicy.effective_from} onChange={event=>setNewPolicy({...newPolicy,effective_from:event.target.value})} /></label>}
        <label className="policy-reason-field">Change reason<input required minLength="5" value={newPolicy.change_reason} onChange={event=>setNewPolicy({...newPolicy,change_reason:event.target.value})} /></label>
      </div>
      <div className="policy-form-actions"><GuardedAction className="accent" disabled={busy} reason={'An action is in progress.'} title={busy?"Saving policy":undefined}>{direct&&supportsDirect(newPolicy.policy_key)?'Save policy':'Create draft'}</GuardedAction></div>
    </form>}
    {direct?<DataTable rows={filtered.map(row=>({...row,scope_name:productLabel(row.product_code),policy_name:policyLabel(row),legacy_status:row.status,status:row.status==='APPROVED'&&row.effective_from<=today()&&(!row.effective_to||row.effective_to>=today())?'ACTIVE':'INACTIVE'}))} columns={[{key:"scope_name",label:"Product"},{key:"policy_name",label:"Policy"},{key:"policy_key",label:"Key"},{key:"status",label:"Status"},{key:"history",label:"History",render:row=><button type="button" className="secondary" onClick={()=>loadHistory(row)}>History</button>}]} onOpen={open} currentOnly pageSize={12}/>:<section className="panel">
      <div className="policy-table-wrap"><table className="policy-table"><thead><tr><th>Product / policy</th><th>Policy key</th><th>Version</th><th>Status</th><th>Effective from</th><th>Action</th></tr></thead>
        <tbody>{pageRows.map(row=><tr key={row.id}><td><strong>{productLabel(row.product_code)}</strong><small>{policyLabel(row)}</small></td><td><code>{row.policy_key}</code></td><td>v{row.version}</td><td><span className={'checklist-status '+(row.status==='APPROVED'?'completed':row.status==='REJECTED'?'blocked':'in_progress')}>{row.status}</span></td><td>{row.effective_from||'—'}</td><td className="policy-row-actions"><button className="secondary" type="button" onClick={()=>open(row)}>Open</button><button className="secondary" type="button" onClick={()=>loadHistory(row)}>History</button></td></tr>)}
        {!pageRows.length&&<tr><td colSpan="6" className="policy-empty">No policies match these filters.</td></tr>}</tbody>
      </table></div>
      <div className="policy-pagination"><span>Page {currentPage} of {pageCount}</span><label>Rows<select value={pageSize} onChange={event=>setPageSize(Number(event.target.value))}><option value={10}>10</option><option value={25}>25</option><option value={50}>50</option></select></label><div><button className="secondary" type="button" disabled={currentPage<=1} onClick={()=>setPage(currentPage-1)}>Previous</button><button className="secondary" type="button" disabled={currentPage>=pageCount} onClick={()=>setPage(currentPage+1)}>Next</button></div></div>
    </section>}
    {selected&&<div className="policy-detail-backdrop" onMouseDown={event=>{if(event.target===event.currentTarget)close();}}>
      <section className="panel policy-detail-dialog" ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="policy-detail-title">
        <div className="section-title"><div><span className="eyebrow">{productLabel(selected.product_code)} · POLICY DETAILS</span><h2 id="policy-detail-title">{policyLabel(selected)}</h2></div><GuardedAction className="secondary" type="button" data-modal-initial-focus disabled={busy} reason="Wait for the current action to finish before closing." onClick={close}>Close</GuardedAction></div>
        {error&&<p className="policy-error" role="alert">{error}</p>}
        <div className="policy-detail-grid">
          <div><small>Policy key</small><strong>{selected.policy_key}</strong></div>{!directSelected&&<div><small>Version</small><strong>v{selected.version}</strong></div>}
          {!directSelected&&<><div><small>Status</small><strong>{selected.status}</strong></div><div><small>Effective dates</small><strong>{selected.effective_from||'—'}{selected.effective_to?` to ${selected.effective_to}`:' onward'}</strong></div></>}
          <div><small>Created by</small><strong>{selected.created_by??'System'}</strong></div><div><small>Approved by</small><strong>{selected.approved_by??'Not approved'}</strong></div>
          <div><small>Created at</small><strong>{prettyDate(selected.created_at)}</strong></div><div><small>Approved at</small><strong>{prettyDate(selected.approved_at)}</strong></div>
        </div>
        <p className="policy-detail-description">{selected.description||policyLabel(selected)}</p>
        <label className="policy-detail-value">Policy value{POLICY_BY_KEY[selected.policy_key]&&!JSON_POLICIES.includes(selected.policy_key)?<input type="number" step="any" name="policy_value" disabled={!directSelected&&(!canEdit||selected.status!=='DRAFT_PENDING_APPROVAL')} title={!directSelected&&(!canEdit||selected.status!=='DRAFT_PENDING_APPROVAL')?'Only editable through the policy review process':undefined} value={value} onChange={event=>setValue(event.target.value)} />:<textarea rows={9} spellCheck="false" name="policy_value" disabled={!directSelected&&(!canEdit||selected.status!=='DRAFT_PENDING_APPROVAL')} title={!directSelected&&(!canEdit||selected.status!=='DRAFT_PENDING_APPROVAL')?'Only editable through the policy review process':undefined} value={value} onChange={event=>setValue(event.target.value)} />}</label>
        <div className="form-grid"><label>Change / decision reason<input name="change_reason" value={reason} onChange={event=>setReason(event.target.value)} placeholder="Reason for change or decision" /></label></div>
        {history.length>0&&<div className="policy-history"><h3>Change history</h3>{history.map((row,index)=><article key={row.id}><strong>{prettyDate(row.approved_at||row.created_at)} · Employee {row.approved_by??row.created_by??'System'}</strong><p>{row.change_reason||'—'} · {row.status==='APPROVED'?'Saved':row.status.replaceAll('_',' ')}</p><DiffViewer oldValue={history[index+1]?.policy_value} newValue={row.policy_value}/></article>)}</div>}
        <div className="button-row policy-detail-actions">{directSelected&&<GuardedAction className="accent" disabled={busy||reason.trim().length<5} reason={busy?'An action is in progress.':'Enter a change reason of at least five characters.'} title={busy?"Saving policy":reason.trim().length<5?"Enter a change reason of at least five characters":undefined} onClick={save}>Save changes</GuardedAction>}
          {!directSelected&&canEdit&&selected.status==='DRAFT_PENDING_APPROVAL'&&<GuardedAction className="accent" disabled={busy} reason={'An action is in progress.'} onClick={save}>Save draft version</GuardedAction>}
          {!directSelected&&canEdit&&selected.status==='APPROVED'&&<GuardedAction className="accent" disabled={busy} reason={'An action is in progress.'} onClick={startDraft}>Create next version</GuardedAction>}
          {!directSelected&&canApprove&&selected.status==='DRAFT_PENDING_APPROVAL'&&<><GuardedAction className="accent" disabled={busy} reason={'An action is in progress.'} onClick={()=>decide('approve')}>Approve</GuardedAction><GuardedAction className="secondary" disabled={busy} reason={'An action is in progress.'} onClick={()=>decide('reject')}>Reject</GuardedAction></>}
          {!directSelected&&canEdit&&selected.status!=='INACTIVE'&&<GuardedAction className="secondary" disabled={busy} reason={'An action is in progress.'} onClick={deactivate}>Deactivate</GuardedAction>}
          <GuardedAction className="secondary" disabled={busy} reason={'An action is in progress.'} onClick={()=>loadHistory(selected)}>View history</GuardedAction>
        </div>
      </section>
    </div>}
  </section>;
}
