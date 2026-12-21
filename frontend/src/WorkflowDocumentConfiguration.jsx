import React,{useEffect,useState} from 'react';
const stages=['APPLICATION','PRE_OPS','CREDIT','PRE_SANCTION','SANCTION','POST_OPS','QC','DISBURSAL','POST_DISBURSAL'];
const roles=['borrower','co_borrower','joint_life_co_borrower','guarantor','company'];
const label=x=>x.replaceAll('_',' ').toLowerCase().replace(/^./,c=>c.toUpperCase());
export default function WorkflowDocumentConfiguration({request,products=[],session}){
  const [index,setIndex]=useState(0),[language,setLanguage]=useState('EN'),[stage,setStage]=useState('SANCTION');
  const [rows,setRows]=useState([]),[rules,setRules]=useState([]),[templates,setTemplates]=useState([]);
  const [reason,setReason]=useState(''),[busy,setBusy]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const product=products[index]?.product_code,sub=products[index]?.sub_product_code||'STANDARD';
  const latest=rows[0];
  async function load(){
    if(!product){setBusy(false);return;}
    setBusy(true);setError('');
    try{
      const [config,master]=await Promise.all([request('/documents/workflow-configurations?'+new URLSearchParams({product_code:product,sub_product_code:sub,language})),request('/documents/templates?product_code='+encodeURIComponent(product))]);
      setRows(config.items||[]);setRules(config.items?.[0]?.rules||config.suggested_rules||[]);setTemplates(master.items||[]);
    }catch(e){setError(e.message);setRows([]);setRules([]);setTemplates([]);}
    finally{setBusy(false);}
  }
  useEffect(()=>{setReason('');setNotice('');load();},[product,sub,language]);
  const change=(i,key,value)=>setRules(old=>old.map((r,n)=>n===i?{...r,[key]:value}:r));
  async function save(approve=false){
    setBusy(true);setError('');setNotice('');
    try{
      if(approve)await request('/documents/workflow-configurations/'+latest.id+'/approve',{},'POST');
      else await request('/documents/workflow-configurations',{product_code:product,sub_product_code:sub,language,rules,change_reason:reason,expected_version:latest?.version||0},'POST');
      await load();setReason('');setNotice(approve?'Configuration approved.':'Draft saved. A different Admin must approve it.');
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const disabled=busy?'Please wait for configuration to load.':!product?'Select a product.':reason.trim().length<5?'Enter a change reason of at least five characters.':'';
  const approveDisabled=busy?'Please wait.':Number(latest?.maker_id)===Number(session?.employee_id??session?.user_id)?'A different Admin must approve this draft.':JSON.stringify(rules)!==JSON.stringify(latest?.rules)?'Save the edited configuration first.':rules.some(r=>!r.template_id)?'Select approved templates for every document.':'';
  return <section className="panel entry">
    <h2>Product and stage document configuration</h2>
    <p>Configure the new workflow here. Existing execution remains unchanged until Part B. Compliance must review KFS fields, APR, fees and approved legal wording.</p>
    <div className="form-grid">
      <label>Product / sub-product<select value={index} onChange={e=>setIndex(Number(e.target.value))}>{products.map((p,i)=><option value={i} key={i}>{p.product_name||p.product_code} / {p.sub_product_code||'STANDARD'}</option>)}</select></label>
      <label>Language<select value={language} onChange={e=>setLanguage(e.target.value)}><option value="EN">English</option><option value="TE">Telugu</option></select></label>
      <label>Stage<select value={stage} onChange={e=>setStage(e.target.value)}>{stages.map(s=><option key={s} value={s}>{label(s)} ({rules.filter(r=>r.generation_stage===s).length})</option>)}</select></label>
    </div>
    {error&&<p role="alert" className="policy-error">{error}</p>}{notice&&<p role="status">{notice}</p>}
    <p>{busy?'Loading configuration…':latest?'Revision '+latest.version+' · '+latest.approval_status:'Suggested configuration — not approved.'}</p>
    {rules.map((r,i)=>r.generation_stage===stage&&<fieldset key={i} className="form-grid panel" style={{minWidth:0}}>
      <legend>{r.name||'New document'}</legend>
      <label>Document name<input value={r.name} onChange={e=>change(i,'name',e.target.value)}/></label>
      <label>Approved template<select value={r.template_id||''} onChange={e=>change(i,'template_id',Number(e.target.value)||null)}><option value="">Choose approved template</option>{templates.filter(t=>t.language===language&&t.approval_status==='APPROVED'&&t.condition_json?.active!==false).map(t=><option key={t.id} value={t.id}>{t.title} · v{t.version}</option>)}</select></label>
      <label>Requirement<select value={r.requirement} onChange={e=>setRules(old=>old.map((x,n)=>i===n?{...x,requirement:e.target.value,condition:e.target.value==='CONDITIONAL'?'INSURANCE_OPTED':'ALWAYS'}:x))}>{['MANDATORY','OPTIONAL','CONDITIONAL'].map(v=><option key={v}>{v}</option>)}</select></label>
      {r.requirement==='CONDITIONAL'&&<label>Condition<select value={r.condition} onChange={e=>change(i,'condition',e.target.value)}>{['INSURANCE_OPTED','GUARANTOR_EXISTS'].map(v=><option key={v}>{v}</option>)}</select></label>}
      <label>Generation stage<select value={r.generation_stage} onChange={e=>change(i,'generation_stage',e.target.value)}>{stages.map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Verification stage<select value={r.verification_stage} onChange={e=>change(i,'verification_stage',e.target.value)}>{stages.map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Signing method<select value={r.signing_method} onChange={e=>setRules(old=>old.map((x,n)=>n===i?{...x,signing_method:e.target.value,signers:e.target.value==='NONE'?[]:x.signers}:x))}>{['NONE','MANUAL','DIGITAL','BOTH'].map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Display order<input type="number" min="1" value={r.order} onChange={e=>change(i,'order',Number(e.target.value))}/></label>
      <label><input type="checkbox" checked={r.estamp} onChange={e=>change(i,'estamp',e.target.checked)}/> eStamp required</label>
      <label><input type="checkbox" checked={r.per_guarantor} onChange={e=>change(i,'per_guarantor',e.target.checked)}/> One copy per guarantor</label>
      {r.signing_method!=='NONE'&&roles.map(role=><label key={role}><input type="checkbox" checked={r.signers.includes(role)} onChange={e=>change(i,'signers',e.target.checked?[...r.signers,role]:r.signers.filter(v=>v!==role))}/>{label(role)}</label>)}
      <button type="button" onClick={()=>setRules(old=>old.filter((_,n)=>n!==i))}>Remove document</button>
    </fieldset>)}
    <button type="button" onClick={()=>setRules(old=>[...old,{name:'New document',template_id:null,requirement:'MANDATORY',condition:'ALWAYS',generation_stage:stage,verification_stage:stage,signing_method:'NONE',estamp:false,signers:[],per_guarantor:false,order:10*(old.length+1)}])}>Add document</button>
    <label>Change reason<input value={reason} onChange={e=>setReason(e.target.value)}/></label>
    <div className="button-row"><button className="accent" disabled={!!disabled} title={disabled} onClick={()=>save()}>Save configuration draft</button>{latest?.approval_status==='DRAFT'&&<button disabled={!!approveDisabled} title={approveDisabled} onClick={()=>save(true)}>Approve configuration</button>}</div>
    {disabled&&<small>{disabled}</small>}{latest?.approval_status==='DRAFT'&&approveDisabled&&<small>{approveDisabled}</small>}
    <details><summary>Revision history</summary>{rows.map(r=><p key={r.id}>v{r.version} · {r.approval_status} · {r.change_reason}</p>)}</details>
  </section>;
}
