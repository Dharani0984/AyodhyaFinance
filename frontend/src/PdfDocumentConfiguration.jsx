import React,{useEffect,useState} from 'react';

const phases=[['SANCTION','Sanction'],['POST_OPS','Post-Ops'],['POST_DISBURSAL','Post-disbursal']];
const pair=['ABFPL/PL/LD-01','ABFPL/PL/LD-02'];

export default function PdfDocumentConfiguration({request,products=[],session,onTemplates}){
  const unique=[...new Map(products.map(row=>[row.product_code,row])).values()];
  const [product,setProduct]=useState(''),[stage,setStage]=useState('POST_OPS'),[language,setLanguage]=useState('EN');
  const [rows,setRows]=useState([]),[templates,setTemplates]=useState([]),[selected,setSelected]=useState([]);
  const [reason,setReason]=useState(''),[busy,setBusy]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const code=product||unique[0]?.product_code||'';
  const scope=rows.filter(row=>row.execution_stage===stage&&row.language===language);
  const latest=scope[0],approved=scope.find(row=>row.approval_status==='APPROVED');
  const options=templates.filter(row=>row.language===language&&row.stage===(stage==='POST_DISBURSAL'?'POST_DISBURSAL':'PRE_DISBURSAL')&&row.customer_facing&&row.include_in_pack&&pair.includes(row.doc_code)===(stage==='SANCTION'));
  async function load(){
    if(!code)return;
    setBusy(true);setError('');
    try{
      const [mapping,master]=await Promise.all([request('/documents/execution-mappings?product_code='+encodeURIComponent(code)),request('/documents/templates?product_code='+encodeURIComponent(code))]);
      setRows(mapping.items||[]);setTemplates(master.items||[]);
      const current=(mapping.items||[]).find(row=>row.execution_stage===stage&&row.language===language);
      setSelected(current?.template_ids||[]);
    }catch(e){setRows([]);setTemplates([]);setSelected([]);setError(e.message);}
    finally{setBusy(false);}
  }
  useEffect(()=>{setNotice('');setReason('');load();},[code,stage,language]);
  async function save(){
    setBusy(true);setError('');setNotice('');
    try{await request('/documents/execution-mappings',{product_code:code,execution_stage:stage,language,template_ids:selected,change_reason:reason,expected_version:latest?.version||0},'POST');await load();setReason('');setNotice('Draft saved. A different Admin must approve it.');}
    catch(e){setError(e.message);}finally{setBusy(false);}
  }
  async function approve(){
    setBusy(true);setError('');setNotice('');
    try{await request('/documents/execution-mappings/'+latest.id+'/approve',{},'POST');await load();setNotice('Mapping approved. New document generation uses this version.');}catch(e){setError(e.message);}finally{setBusy(false);}
  }
  return <section className="panel entry">
    <div className="section-title"><div><h2>PDF document configuration</h2><p>Assign approved document versions to a product, workflow stage and customer language. This does not change existing issued or signed documents.</p></div><button className="secondary" onClick={()=>onTemplates?.(code)}>Open template master</button></div>
    <div className="form-grid">
      <label>Product<select value={code} disabled={busy} onChange={e=>setProduct(e.target.value)}>{unique.map(row=><option key={row.product_code} value={row.product_code}>{row.product_name||row.product_code} ({row.product_code})</option>)}</select></label>
      <label>Workflow stage<select value={stage} disabled={busy} onChange={e=>setStage(e.target.value)}>{phases.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
      <label>Customer language<select value={language} disabled={busy} onChange={e=>setLanguage(e.target.value)}><option value="EN">English</option><option value="TE">Telugu</option></select></label>
    </div>
    {error&&<p role="alert" className="policy-error">{error}</p>}{notice&&<p role="status">{notice}</p>}
    <p>{approved?'Active mapping v'+approved.version:latest?'Mapping pending approval. Generation is blocked until a checker approves it.':'No independent approved mapping. Existing legacy approved assignments remain effective.'}</p>
    {latest&&<p>Latest revision v{latest.version} · {latest.approval_status}</p>}
    {approved&&<div><strong>Currently approved documents</strong><ul>{approved.template_ids.map(id=><li key={id}>{templates.find(row=>row.id===id)?.title||'Template '+id} · v{templates.find(row=>row.id===id)?.version||'—'}</li>)}</ul></div>}
    <h3>Choose document versions</h3>
    {!options.length&&!busy&&<p role="alert">No template versions match this product and language. Import approved wording in the template master, then have a different Admin approve it.</p>}
    <div className="catalog-check-list">{options.map(row=><label key={row.id}>
      <input type="checkbox" disabled={busy||row.approval_status!=='APPROVED'||!row.html_body?.trim()} checked={selected.includes(row.id)} onChange={e=>setSelected(current=>e.target.checked?[...current.filter(id=>templates.find(t=>t.id===id)?.doc_code!==row.doc_code),row.id]:current.filter(id=>id!==row.id))}/>
      <span>{row.title}<small>{row.doc_code} · v{row.version} · {row.product_code} · {row.approval_status}{row.condition_json?.insurance_elected?' · insurance opt-in only':row.condition_json?.insurance_offered?' · insurance offered':''}</small></span>
    </label>)}</div>
    <label>Change reason<input value={reason} onChange={e=>setReason(e.target.value)}/></label>
    <div className="button-row"><button className="accent" disabled={busy||!code||selected.length===0||reason.trim().length<5} onClick={save}>Save mapping draft</button>
      {latest?.approval_status==='DRAFT'&&<button className="secondary" disabled={busy||Number(latest.maker_id)===Number(session?.user_id??session?.employee_id)} onClick={approve}>Approve mapping v{latest.version}</button>}
    </div>
    <details><summary>Mapping revision history</summary><ul>{scope.map(row=><li key={row.id}>v{row.version} · {row.approval_status} · {row.template_ids.length} documents · {row.change_reason}</li>)}</ul></details>
  </section>;
}
