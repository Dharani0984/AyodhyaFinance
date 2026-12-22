import React,{useEffect,useState} from 'react';
import {canonicalDocumentCode,readableCategory} from './documentCategories';
import {StatusChip} from './admin/SharedComponents';

export default function ProductDocumentMapping({request,session,products,documents,initialProductId,onSaved}){
  const effective=products.filter(x=>x.is_effective);
  const initial=products.find(x=>String(x.id)===String(initialProductId));
  const initialKey=initial?initial.product_code+'/'+initial.sub_product_code:'';
  const [key,setKey]=useState(initialKey);
  const [state,setState]=useState(null),[items,setItems]=useState([]),[reason,setReason]=useState(''),[remarks,setRemarks]=useState('');
  const [search,setSearch]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[reload,setReload]=useState(0);
  const path='/masters/document-mappings/'+key;
  const pending=state?.pending_revision, active=state?.active_revision;
  const direct=Boolean(session?.role_codes?.some(role=>["ADMIN","SUPER_ADMIN"].includes(role)));
  const maker=direct||Boolean(session?.can_edit_policy||session?.access_admin);
  const checker=direct||Boolean(session?.can_approve_policy||session?.access_admin);
  const own=Number(session?.employee_id)===Number(pending?.maker_id);
  const editable=maker&&(!pending||(!direct&&own));
  const required=state?.required_codes||[];
  const docById=id=>documents.find(d=>d.id===id);
  const code=d=>canonicalDocumentCode(d?.document_type);
  const currentDocuments=new Map();
  const day=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata'}).format(new Date());
  for(const doc of documents){if(doc.status==='APPROVED'&&(!doc.effective_from||doc.effective_from<=day)&&(!doc.effective_to||doc.effective_to>=day)&&(!currentDocuments.has(code(doc))||Number(doc.version)>Number(currentDocuments.get(code(doc)).version)))currentDocuments.set(code(doc),doc);}
  const missing=required.filter(c=>!items.some(i=>i.mandatory&&code(docById(i.document_version_id))===c));
  useEffect(()=>{
    let cancelled=false;
    setState(null);setItems([]);setError('');setReason('');setRemarks('');setSearch('');
    if(!key)return;
    request(path).then(data=>{if(!cancelled){setItems(data.pending_revision?.items||data.active_items);setState(data);}}).catch(e=>{if(!cancelled)setError(e.message);});
    return()=>{cancelled=true;};
  },[key,reload]);
  function update(id,patch){setItems(old=>old.map(i=>i.document_version_id===id?{...i,...patch}:i));}
  function choose(doc,checked){
    setItems(old=>checked?[...old.filter(i=>code(docById(i.document_version_id))!==code(doc)),{document_version_id:doc.id,mandatory:required.includes(code(doc))||Boolean(doc.mandatory),needs_review:Boolean(doc.needs_review)}]:old.filter(i=>i.document_version_id!==doc.id));
  }
  async function action(type){
    setBusy(true);setError('');setNotice('');
    try{
      if(type==='submit')await request(path+(direct?'?direct=true':''),{items,product_version_id:state.product_version_id,expected_active_id:active?.id??null,expected_pending_id:pending?.id??null,change_reason:reason.trim()},'POST');
      else await request(path+'/'+pending.id+'/'+type,{remarks:remarks.trim()},'POST');
      setNotice(type==='submit'?(direct?'Current document mapping saved.':'Mapping submitted. The existing approved checklist remains active.'):type==='approve'?'Mapping approved. The application checklist is now updated.':'Mapping rejected. The existing approved checklist is unchanged.');
      setReload(x=>x+1);await onSaved?.();
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const describe=list=>list.map(i=>{const d=docById(i.document_version_id);return (d?d.name+(!direct?' v'+d.version:''):'Document #'+i.document_version_id)+(i.mandatory?' (required)':' (optional)')+(i.needs_review?' · review':'');}).join(', ')||'None';
  return <section className="panel catalog-editor independent-document-mapping">
    <div className="section-title"><div><h2>Product document mapping</h2><p>{direct?'Edit the current customer checklist without changing loan terms. Pending legacy revisions must be decided independently.':'Assign multiple documents to a product variant without changing its loan terms version. A different checker must approve the mapping.'}</p></div></div>
    <div className="form-grid"><label>Product / loan variant<select value={key} disabled={busy} onChange={e=>{setNotice('');setKey(e.target.value);}}><option value="">Choose an approved product</option>{effective.map(p=><option key={p.id} value={p.product_code+'/'+p.sub_product_code}>{p.product_name||p.product_code} / {p.sub_product_code}{!direct&&(' · terms v'+p.version)}</option>)}</select></label><label>Search checklist<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Name or document code"/></label></div>
    {error&&<p className="policy-error" role="alert">{error}</p>}{notice&&<p className="catalog-notice" role="status">{notice}</p>}
    {key&&!state&&!error&&<p role="status">Loading mapping…</p>}
    {state&&<>
      <div className="charge-map-summary"><strong>Loan terms unchanged{!direct&&(' · v'+state.product_version)}</strong><span>{direct?'Current customer checklist':('Active checklist: '+(active?'revision '+active.revision:'Existing product mapping'))}</span>{pending&&<span className="pending-text">{direct?"Earlier change awaiting independent decision":("Revision "+pending.revision+" awaiting approval")}</span>}</div>
      <p className="mapping-help">Active documents: {describe(state.active_items)}</p>
      {pending&&<p>Maker {pending.maker_id} · {pending.change_reason}</p>}
      {missing.length>0&&<p className="charge-map-hint">Missing mandatory mappings: {missing.map(c=>readableCategory(c)).join(', ')}</p>}
      <div className="table-scroll"><table><thead><tr><th>Include</th><th>{direct?"Document":"Document / version"}</th><th>Upload rules</th><th>Mandatory</th><th>Review</th><th>Status</th></tr></thead><tbody>{documents.filter(d=>((direct?currentDocuments.get(code(d))?.id===d.id:['APPROVED','DRAFT_PENDING_APPROVAL'].includes(d.status))||items.some(i=>i.document_version_id===d.id))&&[d.name,d.document_type].some(s=>String(s||'').toLowerCase().includes(search.toLowerCase()))).map(d=>{
        const selected=items.find(i=>i.document_version_id===d.id);
        return <tr key={d.id}><td><input aria-label={'Include '+d.name+' v'+d.version} type="checkbox" checked={Boolean(selected)} disabled={!editable||busy} title={!editable?'A pending legacy decision or missing edit permission blocks changes':busy?'Saving mapping':undefined} onChange={e=>choose(d,e.target.checked)}/></td><td><strong>{d.name}</strong><small>{d.document_type}{direct&&currentDocuments.get(code(d))?.id!==d.id?' · Earlier assigned record':!direct?' · v'+d.version:''}</small></td><td>{(d.allowed_formats||[]).join(', ')} · {d.max_size_mb} MB</td><td><input aria-label={'Mandatory '+d.name+' v'+d.version} type="checkbox" checked={Boolean(selected?.mandatory)} disabled={!editable||busy||!selected||(required.includes(code(d))&&selected?.mandatory)} title={!editable?"Mapping is read-only":busy?"Saving mapping":!selected?"Include this document first":required.includes(code(d))?"Required by product policy":undefined} onChange={e=>update(d.id,{mandatory:e.target.checked})}/>{required.includes(code(d))&&<small>Product required</small>}</td><td><input aria-label={'Review '+d.name+' v'+d.version} type="checkbox" checked={Boolean(selected?.needs_review)} disabled={!editable||busy||!selected} title={!editable?"Mapping is read-only":busy?"Saving mapping":!selected?"Include this document first":undefined} onChange={e=>update(d.id,{needs_review:e.target.checked})}/></td><td><StatusChip value={d.status}/></td></tr>;
      })}</tbody></table></div>
      {editable&&<div className="form-grid"><label>Change reason<input value={reason} maxLength={500} onChange={e=>setReason(e.target.value)} /></label><div className="button-row"><button type="button" className="accent" disabled={busy||missing.length>0||!items.length||reason.trim().length<5} title={busy?'Saving mapping':missing.length?'Select all mandatory documents':!items.length?'Select documents':reason.trim().length<5?'Enter a reason of at least five characters':undefined} onClick={()=>action('submit')}>{direct?'Save current mapping':pending?'Replace pending mapping':'Submit mapping for approval'}</button></div></div>}
      {pending&&checker&&!own&&<div className="form-grid"><label>Checker remarks<input value={remarks} maxLength={500} onChange={e=>setRemarks(e.target.value)}/></label><div className="button-row"><button type="button" className="accent" disabled={busy||!remarks.trim()} onClick={()=>action('approve')}>Approve mapping</button><button type="button" className="secondary" disabled={busy||!remarks.trim()} onClick={()=>action('reject')}>Reject mapping</button></div></div>}
      {pending&&own&&<p className="mapping-help">A different employee must approve your mapping.</p>}
      <h3>Mapping history</h3>{!state.history.length&&<p>No independent revisions yet.</p>}{state.history.map(r=><details key={r.id}><summary>{direct?(r.decided_at||r.created_at||'Earlier change'):('Revision '+r.revision)} · {active?.id===r.id?'Current':r.status} · Employee {r.maker_id}{r.checker_id&&r.checker_id!==r.maker_id?' · Checker '+r.checker_id:''}</summary><p>{r.change_reason} {r.decision_reason}</p><p>Before: {describe(r.previous_items)}</p><p>After: {describe(r.items)}</p></details>)}
    </>}
  </section>;
}
