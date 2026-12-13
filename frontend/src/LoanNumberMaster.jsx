import React,{useEffect,useState} from 'react';

function numberingOnly(configuration) {
  const copy=structuredClone(configuration||{});
  Object.values(copy.products||{}).forEach(product=>{
    const credit=product?.credit_workspace;
    if(!credit)return;
    delete credit.loan_number_format;
    delete credit.loan_number_branch_series;
    delete credit.loan_number_effective_from;
  });
  return JSON.stringify(copy);
}

export default function LoanNumberMaster({request,session}) {
  const [master,setMaster]=useState(null);const [product,setProduct]=useState('');
  const [format,setFormat]=useState('AF{YY}{SEQ:05d}');const [branchText,setBranchText]=useState('{}');
  const [effectiveFrom,setEffectiveFrom]=useState('');
  const [reason,setReason]=useState('');const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false);
  const codes=Object.keys(master?.configuration?.products||{}).sort();
  const config=master?.configuration?.products?.[product]?.credit_workspace||{};
  const pending=(master?.pending_versions||[]).filter(version=>
    numberingOnly(master?.configuration)===numberingOnly(version.configuration)
    &&JSON.stringify(master?.configuration?.products||{})!==JSON.stringify(version.configuration?.products||{}));
  const canEdit=(session?.role_codes||[]).includes('SUPER_ADMIN');

  async function load(){setError('');try{const result=await request('/workflow-master');setMaster(result);const first=Object.keys(result.configuration?.products||{}).sort()[0]||'';setProduct(current=>current&&result.configuration?.products?.[current]?current:first);}catch(e){setError('Loan number settings could not be loaded. Retry.');}}
  useEffect(()=>{load();},[]);
  useEffect(()=>{setFormat(config.loan_number_format||'AF{YY}{SEQ:05d}');setBranchText(JSON.stringify(config.loan_number_branch_series||{},null,2));setEffectiveFrom(config.loan_number_effective_from||'');},[product,master?.revision]);

  async function save(event){event.preventDefault();setError('');setNotice('');let branchSeries;try{branchSeries=JSON.parse(branchText);if(!branchSeries||Array.isArray(branchSeries)||typeof branchSeries!=='object')throw new Error();}catch{setError('Branch series must be a valid JSON object.');return;}
    if(!reason.trim()||reason.trim().length<5){setError('Enter a change reason of at least 5 characters.');return;}
    const configuration=structuredClone(master.configuration);const selected=configuration.products[product]||{};const credit={...(selected.credit_workspace||{}),loan_number_format:format.trim(),loan_number_branch_series:branchSeries,loan_number_effective_from:effectiveFrom||null};configuration.products[product]={...selected,credit_workspace:credit};
    setBusy(true);try{await request('/workflow-master',{configuration,change_reason:reason.trim()},'PUT');setNotice('Change submitted for a different Super Admin to approve.');setReason('');await load();}catch(e){setError(e.message||'Loan number format could not be saved.');}finally{setBusy(false);}}
  async function decide(version,action){setBusy(true);setError('');try{await request(`/workflow-master/versions/${version.id}/${action}`,{remarks:`${action==='approve'?'Approved':'Rejected'} loan number format revision ${version.revision}`},'POST');setNotice(`Revision ${action==='approve'?'approved':'rejected'}.`);await load();}catch(e){setError(e.message||'The review action could not be completed.');}finally{setBusy(false);}}

  return <section className="loan-number-master">
    <div className="page-heading"><div><span className="eyebrow">MASTERS · NUMBER SERIES</span><h1>Loan number formats</h1><p>Number formats are approved per product. Branch overrides are optional. Existing numbers never change.</p></div><button type="button" className="secondary" onClick={load} disabled={busy}>Refresh</button></div>
    {error&&<div className="error-banner" role="alert">{error} <button type="button" className="secondary" onClick={load}>Retry</button></div>}
    {notice&&<p className="success-banner" role="status">{notice}</p>}
    {!master&&!error&&<section className="panel">Loading loan number settings…</section>}
    {master&&<>
      <form className="panel form-grid" onSubmit={save}>
        <label>Product<select value={product} onChange={e=>setProduct(e.target.value)}>{codes.map(code=><option key={code} value={code}>{code}</option>)}</select></label>
        <label>Default format<input required maxLength="32" value={format} onChange={e=>setFormat(e.target.value)}/><small>Default AF + 2 digit year + 5 digit sequence: <code>AF{'{YY}'}{'{SEQ:05d}'}</code></small></label>
        <label>Effective from<input type="date" value={effectiveFrom} onChange={e=>setEffectiveFrom(e.target.value)}/><small>Approved format changes take effect on this date. Leave blank to use the approval date.</small></label>
        <label className="field-wide">Branch format overrides · JSON<textarea rows="5" spellCheck="false" value={branchText} onChange={e=>setBranchText(e.target.value)}/><small>Example: <code>{'{"1":{"format":"AF{YY}{SEQ:05d}"}}'}</code>. Use the branch ID as the key. Supported fields: {'{YY}'}, {'{SEQ:05d}'}, {'{BRANCH}'}, {'{PRODUCT}'}.</small></label>
        <label className="field-wide">Reason for change<input minLength={5} maxLength={500} required value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <div className="field-wide"><button className="accent" disabled={busy||!canEdit||!product}>{busy?'Saving…':'Submit for approval'}</button>{!canEdit&&<small>Only a Super Admin can make changes. A different Super Admin must approve them.</small>}</div>
      </form>
      <section className="panel"><h2>Pending approval</h2>{pending.length?pending.map(version=><article className="loan-number-pending" key={version.id}><span>Revision {version.revision} · Maker {version.maker_id}</span>{canEdit&&version.maker_id!==session.employee_id&&<button type="button" className="accent" disabled={busy} onClick={()=>decide(version,'approve')}>Approve</button>}{canEdit&&version.maker_id!==session.employee_id&&<button type="button" className="secondary" disabled={busy} onClick={()=>decide(version,'reject')}>Reject</button>}</article>):<p className="empty">No pending loan number changes.</p>}</section>
    </>}
  </section>;
}
