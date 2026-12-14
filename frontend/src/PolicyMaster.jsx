import React, {useEffect, useMemo, useState} from 'react';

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
  ['credit_rate_bands','Credit rate bands','Allowed interest rates by loan amount and bureau score. CAM uses an approved, effective version.'],
  ['credit_approval_authority_matrix','Credit Approval authority matrix','Ordered approval levels and amount limits. Changes need a different policy approver.'],
];
const POLICY_BY_KEY=Object.fromEntries(POLICY_FIELDS.map(([key,label,description])=>[key,{key,label,description}]));
const productLabel=code=>EXCEL_PRODUCTS.find(([item])=>item===code)?.[1]||(['GLOBAL_DEFAULT','GLOBAL'].includes(code)?'Global default':code);
const policyLabel=row=>POLICY_BY_KEY[row.policy_key]?.label||row.description||row.policy_key;
const parsePolicyValue=(key,value)=>{
  if(POLICY_BY_KEY[key]&&key!=='credit_rate_bands'&&key!=='credit_approval_authority_matrix'){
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
  const [newPolicy,setNewPolicy]=useState({product_code:'GLOBAL_DEFAULT',policy_key:'age_min_at_application_years',description:POLICY_BY_KEY.age_min_at_application_years.description,policy_value:'',effective_from:today(),change_reason:''});
  const canEdit=Boolean(session?.can_edit_policy);const canApprove=Boolean(session?.can_approve_policy);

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
    for(const item of visible){const key=item.product_code+'|'+item.policy_key;const old=map.get(key);if(!old||old.version<item.version)map.set(key,item);}
    return [...map.values()].sort((left,right)=>productLabel(left.product_code).localeCompare(productLabel(right.product_code))||policyLabel(left).localeCompare(policyLabel(right)));
  },[items,scope]);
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

  function open(row){setSelected(row);setValue(JSON.stringify(row.policy_value,null,2));setReason('');setHistory([]);setError('');}
  async function loadHistory(row){
    open(row);setBusy(true);
    try{const response=await request(`/policies/${row.product_code}/${row.policy_key}/history`);setHistory(response.items||[]);}
    catch(failure){setError(failure.message||'Policy history could not be loaded. Retry.');}
    finally{setBusy(false);}
  }
  async function save(){
    let parsed;try{parsed=parsePolicyValue(selected.policy_key,value);}catch(failure){setError(failure.message);return;}
    setBusy(true);setError('');
    try{await request('/policies/'+selected.id,{policy_value:parsed,description:selected.description,effective_from:selected.effective_from,effective_to:selected.effective_to,change_reason:reason||'Updated draft value'},'PUT');await reload();setSelected(null);}
    catch(failure){setError(failure.message||'Policy draft could not be saved. Retry.');}
    finally{setBusy(false);}
  }
  async function createDraft(event){
    event.preventDefault();let parsed;
    try{const key=newPolicy.policy_key==='custom'?newPolicy.custom_policy_key:newPolicy.policy_key;parsed=parsePolicyValue(key,newPolicy.policy_value);}
    catch(failure){setLoadError(failure.message);return;}
    setBusy(true);setLoadError('');
    try{
      await request('/policies',{...newPolicy,policy_key:newPolicy.policy_key==='custom'?newPolicy.custom_policy_key:newPolicy.policy_key,policy_value:parsed},'POST');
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
    <div className="page-heading"><div><span className="eyebrow">ADMIN · POLICY CONTROL</span><h1>Policy master</h1><p>Product-specific rules override approved global defaults. Changes need approval from a different employee before they take effect.</p></div><span className="checklist-permission">{canEdit?'Maker access':canApprove?'Checker access':'Read only'}</span></div>
    {loadError&&<div className="policy-error" role="alert"><span>{loadError}</span><button className="secondary" type="button" onClick={()=>reload().catch(failure=>setLoadError(failure.message||'Policies could not be loaded. Retry.'))}>Retry</button></div>}
    <section className="panel policy-scope-filter">
      <label>Product scope<select value={scope} onChange={event=>setScope(event.target.value)}><option value="ALL">All products and defaults</option><option value="GLOBAL_DEFAULT">Global default</option>{products.map(code=><option key={code} value={code}>{productLabel(code)}</option>)}</select></label>
      <span>{latest.length} latest policy rows</span>
    </section>
    <section className="panel policy-list-tools" aria-label="Find policies">
      <label>Search<input type="search" value={search} onChange={event=>setSearch(event.target.value)} placeholder="Search product, policy name or key" /></label>
      <label>Policy key<select value={keyFilter} onChange={event=>setKeyFilter(event.target.value)}><option value="ALL">All policy keys</option>{policyKeys.map(key=><option key={key} value={key}>{key}</option>)}</select></label>
      <span className="policy-result-count">Showing {firstRow}–{lastRow} of {filtered.length}</span>
    </section>
    {canEdit&&<form className="panel policy-new-form" onSubmit={createDraft}>
      <div className="policy-form-heading"><span className="eyebrow">NEW POLICY VERSION</span><h2>Create policy draft</h2></div>
      <div className="policy-form-fields">
        <label>Scope<select value={newPolicy.product_code} onChange={event=>setNewPolicy({...newPolicy,product_code:event.target.value})}><option value="GLOBAL_DEFAULT">Global default</option>{products.map(code=><option key={code} value={code}>{productLabel(code)}</option>)}</select></label>
        <label>Policy to configure<select required value={newPolicy.policy_key} onChange={event=>{const key=event.target.value;const field=POLICY_BY_KEY[key];setNewPolicy({...newPolicy,policy_key:key,description:field?.description||'',policy_value:''});}}>{POLICY_FIELDS.map(([key,label])=><option key={key} value={key}>{label}</option>)}<option value="custom">Custom policy (advanced)</option></select></label>
        {newPolicy.policy_key==='custom'&&<label>Policy key<input required pattern="[a-z][a-z0-9_]*" value={newPolicy.custom_policy_key||''} onChange={event=>setNewPolicy({...newPolicy,custom_policy_key:event.target.value})} placeholder="policy_key" /></label>}
        <label>Description<input required value={newPolicy.description} onChange={event=>setNewPolicy({...newPolicy,description:event.target.value})} /></label>
        <label className="policy-json-field">Value {POLICY_BY_KEY[newPolicy.policy_key]&&!['credit_rate_bands','credit_approval_authority_matrix'].includes(newPolicy.policy_key)?'(number)':'(JSON)'}{POLICY_BY_KEY[newPolicy.policy_key]&&!['credit_rate_bands','credit_approval_authority_matrix'].includes(newPolicy.policy_key)?<input required type="number" step="any" value={newPolicy.policy_value} onChange={event=>setNewPolicy({...newPolicy,policy_value:event.target.value})} />:<textarea required rows={5} spellCheck="false" value={newPolicy.policy_value} onChange={event=>setNewPolicy({...newPolicy,policy_value:event.target.value})} />}{newPolicy.policy_key==='credit_rate_bands'&&<small>Enter bands with min_amount, max_amount, min_score, max_score, annual_rate_pct, rate_min_pa and rate_max_pa. Only an approved version is used by CAM.</small>}{newPolicy.policy_key==='credit_approval_authority_matrix'&&<small>Drafts do not route cases until a different policy approver approves them.</small>}</label>
        <label>Effective from<input required type="date" value={newPolicy.effective_from} onChange={event=>setNewPolicy({...newPolicy,effective_from:event.target.value})} /></label>
        <label className="policy-reason-field">Change reason<input required minLength="5" value={newPolicy.change_reason} onChange={event=>setNewPolicy({...newPolicy,change_reason:event.target.value})} /></label>
      </div>
      <div className="policy-form-actions"><button className="accent" disabled={busy}>Create draft</button></div>
    </form>}
    <section className="panel">
      <div className="policy-table-wrap"><table className="policy-table"><thead><tr><th>Product / policy</th><th>Policy key</th><th>Version</th><th>Status</th><th>Effective from</th><th>Action</th></tr></thead>
        <tbody>{pageRows.map(row=><tr key={row.id}><td><strong>{productLabel(row.product_code)}</strong><small>{policyLabel(row)}</small></td><td><code>{row.policy_key}</code></td><td>v{row.version}</td><td><span className={'checklist-status '+(row.status==='APPROVED'?'completed':row.status==='REJECTED'?'blocked':'in_progress')}>{row.status}</span></td><td>{row.effective_from||'—'}</td><td className="policy-row-actions"><button className="secondary" type="button" onClick={()=>open(row)}>Open</button><button className="secondary" type="button" onClick={()=>loadHistory(row)}>History</button></td></tr>)}
        {!pageRows.length&&<tr><td colSpan="6" className="policy-empty">No policies match these filters.</td></tr>}</tbody>
      </table></div>
      <div className="policy-pagination"><span>Page {currentPage} of {pageCount}</span><label>Rows<select value={pageSize} onChange={event=>setPageSize(Number(event.target.value))}><option value={10}>10</option><option value={25}>25</option><option value={50}>50</option></select></label><div><button className="secondary" type="button" disabled={currentPage<=1} onClick={()=>setPage(currentPage-1)}>Previous</button><button className="secondary" type="button" disabled={currentPage>=pageCount} onClick={()=>setPage(currentPage+1)}>Next</button></div></div>
    </section>
    {selected&&<div className="policy-detail-backdrop" onMouseDown={event=>{if(event.target===event.currentTarget)setSelected(null);}}>
      <section className="panel policy-detail-dialog" role="dialog" aria-modal="true" aria-labelledby="policy-detail-title">
        <div className="section-title"><div><span className="eyebrow">{productLabel(selected.product_code)} · POLICY DETAILS</span><h2 id="policy-detail-title">{policyLabel(selected)}</h2></div><button className="secondary" type="button" onClick={()=>setSelected(null)}>Close</button></div>
        {error&&<p className="policy-error" role="alert">{error}</p>}
        <div className="policy-detail-grid">
          <div><small>Policy key</small><strong>{selected.policy_key}</strong></div><div><small>Version</small><strong>v{selected.version}</strong></div>
          <div><small>Status</small><strong>{selected.status}</strong></div><div><small>Effective dates</small><strong>{selected.effective_from||'—'}{selected.effective_to?` to ${selected.effective_to}`:' onward'}</strong></div>
          <div><small>Created by</small><strong>{selected.created_by??'System'}</strong></div><div><small>Approved by</small><strong>{selected.approved_by??'Not approved'}</strong></div>
          <div><small>Created at</small><strong>{prettyDate(selected.created_at)}</strong></div><div><small>Approved at</small><strong>{prettyDate(selected.approved_at)}</strong></div>
        </div>
        <p className="policy-detail-description">{selected.description||policyLabel(selected)}</p>
        <label className="policy-detail-value">Policy value{POLICY_BY_KEY[selected.policy_key]&&!['credit_rate_bands','credit_approval_authority_matrix'].includes(selected.policy_key)?<input type="number" step="any" disabled={!canEdit||selected.status!=='DRAFT_PENDING_APPROVAL'} value={value} onChange={event=>setValue(event.target.value)} />:<textarea rows={9} spellCheck="false" disabled={!canEdit||selected.status!=='DRAFT_PENDING_APPROVAL'} value={value} onChange={event=>setValue(event.target.value)} />}</label>
        <div className="form-grid"><label>Change / decision reason<input value={reason} onChange={event=>setReason(event.target.value)} placeholder="Reason for change or decision" /></label></div>
        {history.length>0&&<div className="policy-history"><h3>Version history</h3><div className="policy-table-wrap"><table className="policy-table"><thead><tr><th>Version</th><th>Status</th><th>Effective</th><th>Change reason</th></tr></thead><tbody>{history.map(row=><tr key={row.id}><td>v{row.version}</td><td>{row.status}</td><td>{row.effective_from}{row.effective_to?` – ${row.effective_to}`:''}</td><td>{row.change_reason||'—'}</td></tr>)}</tbody></table></div></div>}
        <div className="button-row policy-detail-actions">
          {canEdit&&selected.status==='DRAFT_PENDING_APPROVAL'&&<button className="accent" disabled={busy} onClick={save}>Save draft version</button>}
          {canEdit&&selected.status==='APPROVED'&&<button className="accent" disabled={busy} onClick={startDraft}>Create next version</button>}
          {canApprove&&selected.status==='DRAFT_PENDING_APPROVAL'&&<><button className="accent" disabled={busy} onClick={()=>decide('approve')}>Approve</button><button className="secondary" disabled={busy} onClick={()=>decide('reject')}>Reject</button></>}
          {canEdit&&selected.status!=='INACTIVE'&&<button className="secondary" disabled={busy} onClick={deactivate}>Deactivate</button>}
          <button className="secondary" disabled={busy} onClick={()=>loadHistory(selected)}>View history</button>
        </div>
      </section>
    </div>}
  </section>;
}
