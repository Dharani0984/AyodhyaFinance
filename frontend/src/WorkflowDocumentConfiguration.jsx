import React,{useEffect,useMemo,useState} from 'react';

const stages=[['APPLICATION','Application','Customer documents are uploaded once and reused throughout the case.'],['PRE_OPS','Pre-Ops','Review the existing customer documents and KYC.'],['CREDIT','Credit','Request additional evidence through the case Query tab.'],['PRE_SANCTION','Pre-Sanction','Review applicable conditions and existing evidence.'],['SANCTION','Sanction','Generate the configured KFS and applicable insurance documents.'],['POST_OPS','Post-Ops','For earlier split-flow cases, generate the configured agreement and applicable guarantee.'],['QC','QC','Verify the existing evidence; do not regenerate signed documents.'],['DISBURSAL','Disbursal','Check clearance and independently approved payout.' ],['POST_DISBURSAL','Post-Disbursement','Generate unsigned customer documents after payout.']];
const supported=new Set(['SANCTION','POST_OPS','POST_DISBURSAL']);
const roles=['borrower','co_borrower','joint_life_co_borrower','guarantor','company'];
const label=x=>({'co_borrower':'Co-applicant','joint_life_co_borrower':'Joint-life co-applicant','BOTH':'Manual / Digital','NONE':'Not required','INSURANCE_OPTED':'Insurance opted','GUARANTOR_EXISTS':'Guarantor exists'}[x]||String(x).replaceAll('_',' ').toLowerCase().replace(/^./,c=>c.toUpperCase()));
const stageName=code=>stages.find(([value])=>value===code)?.[1]||code;
const usable=t=>t.approval_status==='APPROVED'&&t.condition_json?.active!==false&&(t.condition_json?.template_format==='PDF_FORM'?Boolean(t.condition_json.pdf_base64):Boolean(t.html_body?.trim()));

export default function WorkflowDocumentConfiguration({request,products=[],session,onTemplates,onCustomerDocuments}){
  const variants=useMemo(()=>[...products.filter(p=>p.is_active!==false).sort((a,b)=>Number(b.version||0)-Number(a.version||0)).reduce((map,p)=>{const k=p.product_code+'|'+(p.sub_product_code||'STANDARD');if(!map.has(k))map.set(k,p);return map;},new Map()).values()], [products]);
  const [scope,setScope]=useState(''),[language,setLanguage]=useState('EN');
  const [rows,setRows]=useState([]),[rules,setRules]=useState([]),[templates,setTemplates]=useState([]),[legacy,setLegacy]=useState([]),[approvalBlocker,setApprovalBlocker]=useState('');
  const [reason,setReason]=useState(''),[busy,setBusy]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState(''),[loaded,setLoaded]=useState('');
  const chosen=variants.find(p=>p.product_code+'|'+(p.sub_product_code||'STANDARD')===scope)||variants[0];
  const product=chosen?.product_code,sub=chosen?.sub_product_code||'STANDARD';
  const scopeKey=product+'|'+sub+'|'+language;
  const latest=rows[0],approved=rows.find(r=>r.approval_status==='APPROVED');
  const options=templates.filter(t=>t.language===language);
  const eligible=(t,r)=>usable(t)&&(!t.stage||t.stage===(r.generation_stage==='POST_DISBURSAL'?'POST_DISBURSAL':'PRE_DISBURSAL'));
  const templateText=t=>t.title+' · '+(t.doc_code||'')+' · v'+t.version+(t.product_code==='*'?' · Shared':'');
  async function fetchScope(){
    const [config,master]=await Promise.all([request('/documents/workflow-configurations?'+new URLSearchParams({product_code:product,sub_product_code:sub,language})),request('/documents/templates?product_code='+encodeURIComponent(product))]);
    return {config,master};
  }
  function apply({config,master}){
    setRows(config.items||[]);setRules(config.items?.[0]?.rules||config.suggested_rules||[]);
    setTemplates(master.items||[]);setLegacy(config.legacy_mappings||[]);setApprovalBlocker(config.approval_blocker||'');setLoaded(scopeKey);
  }
  useEffect(()=>{
    let active=true;setReason('');setNotice('');setError('');setLoaded('');setRows([]);setRules([]);setTemplates([]);setLegacy([]);setApprovalBlocker('');
    if(!product){setBusy(false);return;}
    setBusy(true);
    fetchScope().then(result=>{if(active)apply(result);}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setBusy(false);});
    return()=>{active=false;};
  },[product,sub,language]);
  async function refreshTemplates(){
    setBusy(true);setError('');setNotice('');
    try {const master=await request('/documents/templates?product_code='+encodeURIComponent(product));setTemplates(master.items||[]);setNotice('Template choices refreshed; unsaved rule edits are preserved.');}
    catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const change=(i,key,value)=>setRules(old=>old.map((r,n)=>n===i?{...r,[key]:value}:r));
  async function save(approve=false){
    setBusy(true);setError('');setNotice('');
    try{
      if(approve)await request('/documents/workflow-configurations/'+latest.id+'/approve',{},'POST');
      else await request('/documents/workflow-configurations',{product_code:product,sub_product_code:sub,language,rules,change_reason:reason,expected_version:latest?.version||0},'POST');
      apply(await fetchScope());setReason('');setNotice(approve?'Configuration approved. New generation uses the approved revision.':'Draft saved. A different authorized Admin must approve it.');
    }catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const editorDisabled=busy||loaded!==scopeKey;
  const invalidRules=rules.some(r=>!supported.has(r.generation_stage)||r.verification_stage!==r.generation_stage||!options.some(t=>t.id===r.template_id&&eligible(t,r)));
  const disabled=editorDisabled?'Wait for configuration to load or retry the failed load.':reason.trim().length<5?'Enter a change reason of at least five characters.':'';
  const approveDisabled=editorDisabled?'Wait for configuration to load.':Number(latest?.maker_id)===Number(session?.employee_id??session?.user_id)?'A different Admin must approve this draft.':JSON.stringify(rules)!==JSON.stringify(latest?.rules)?'Save the edited configuration first.':invalidRules?'Resolve missing/ineligible templates and unsupported stages before approval.':approvalBlocker;
  function add(stage){setRules(old=>[...old,{name:'New document',template_id:null,requirement:'MANDATORY',condition:'ALWAYS',generation_stage:stage,verification_stage:stage,signing_method:'NONE',estamp:false,signers:[],per_guarantor:false,order:Math.min(1000,Math.max(0,...old.map(r=>r.order))+10)}]);}

  return <section className="panel entry workflow-document-config">
    <div className="section-title"><div><h2>Product document configuration</h2><p>One approved configuration per product, sub-product and customer language. Issued and signed PDFs remain unchanged.</p></div>{onTemplates&&<button className="secondary" disabled={!product||busy} onClick={()=>onTemplates(product)}>Open template library</button>}</div>
    {product==='PERSONAL_EMPLOYEE'&&<p className="muted-copy">These rules support earlier split Sanction / Post-Ops cases and configured post-disbursement outputs. The consolidated manual Sanction pack uses its fixed approved template sources, actual signer and stamp checks; it does not generate another agreement in Post-Ops.</p>}
    <div className="workflow-config-scope">
      <label>Product / sub-product<select disabled={busy} value={product?product+'|'+sub:''} onChange={e=>setScope(e.target.value)}>{variants.map(p=><option value={p.product_code+'|'+(p.sub_product_code||'STANDARD')} key={p.product_code+'|'+(p.sub_product_code||'STANDARD')}>{p.product_name||p.product_code} / {p.sub_product_code||'STANDARD'}</option>)}</select></label>
      <label>Language<select disabled={busy} value={language} onChange={e=>setLanguage(e.target.value)}><option value="EN">English</option><option value="TE">Telugu</option></select></label>
    </div>
    {error&&<p role="alert" className="policy-error">{error}</p>}{notice&&<p role="status" className="catalog-notice">{notice}</p>}
    <div className="workflow-config-status"><strong>{busy?'Loading configuration…':latest?'Latest revision '+latest.version+' · '+latest.approval_status:'Suggested configuration — not approved'}</strong><span>{approved?'Effective approved revision '+approved.version:'No approved workflow configuration yet.'}</span><span>{rules.filter(r=>!options.some(t=>t.id===r.template_id&&eligible(t,r))).length} documents need an approved template</span></div>
    {editorDisabled&&!busy&&<button onClick={()=>{setBusy(true);setError('');fetchScope().then(apply).catch(e=>setError(e.message)).finally(()=>setBusy(false));}}>Retry configuration</button>}
    {stages.map(([stage,title,description])=><section key={stage} className="workflow-config-stage" aria-label={title+' document configuration'}>
      <div className="workflow-config-stage-heading"><div><h3>{title}</h3><p>{description}</p></div><span>{rules.filter(r=>r.generation_stage===stage).length} generated document rules</span></div>
      {!supported.has(stage)&&<p className="muted-copy">{stage==='APPLICATION'?'Customer document requirements are maintained separately from reusable generated templates.': 'No new generated PDF execution is supported in this stage. Reuse the case document repository.'} {stage==='APPLICATION'&&onCustomerDocuments&&<button className="secondary" disabled={busy} onClick={()=>onCustomerDocuments(chosen)}>Manage customer document checklist</button>}</p>}
      {rules.map((r,i)=>r.generation_stage===stage&&<fieldset disabled={editorDisabled} key={i} className="workflow-config-rule">
        <legend>{r.name||'New document'}</legend>
        {!supported.has(stage)&&<p role="alert">This generation stage is not supported. Move or remove this rule before approval.</p>}
        <div className="workflow-config-fields">
          <label>Document name<input value={r.name} onChange={e=>change(i,'name',e.target.value)}/></label>
          <label>Approved template<select value={r.template_id||''} onChange={e=>change(i,'template_id',Number(e.target.value)||null)}><option value="">Choose approved template</option>{r.template_id&&!options.some(t=>t.id===r.template_id&&eligible(t,r))&&<option value={r.template_id} disabled>Existing template #{r.template_id} — unavailable for new approval</option>}{options.filter(t=>eligible(t,r)).map(t=><option key={t.id} value={t.id}>{templateText(t)}</option>)}</select>{!r.template_id&&<small>Choose an existing approved template; use template master to review drafts.</small>}</label>
          <label>Requirement<select value={r.requirement} onChange={e=>setRules(old=>old.map((x,n)=>i===n?{...x,requirement:e.target.value,condition:e.target.value==='CONDITIONAL'?'INSURANCE_OPTED':'ALWAYS'}:x))}>{['MANDATORY','OPTIONAL','CONDITIONAL'].map(v=><option key={v} value={v}>{label(v)}</option>)}</select></label>
          {r.requirement==='CONDITIONAL'&&<label>Condition<select value={r.condition} onChange={e=>change(i,'condition',e.target.value)}>{['INSURANCE_OPTED','GUARANTOR_EXISTS'].map(v=><option key={v} value={v}>{label(v)}</option>)}</select></label>}
          <label>Generation stage<select value={r.generation_stage} onChange={e=>setRules(old=>old.map((x,n)=>i===n?{...x,generation_stage:e.target.value,verification_stage:e.target.value}:x))}>{stages.filter(([v])=>supported.has(v)||v===stage).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
          <label>Verification stage<select value={r.verification_stage} onChange={e=>change(i,'verification_stage',e.target.value)}>{[...new Set([stage,r.verification_stage])].map(v=><option key={v} value={v}>{stageName(v)}</option>)}</select></label>
          <label>Signing method<select value={r.signing_method} onChange={e=>setRules(old=>old.map((x,n)=>n===i?{...x,signing_method:e.target.value,signers:e.target.value==='NONE'?[]:x.signers,estamp:e.target.value==='NONE'?false:x.estamp}:x))}>{(stage==='POST_DISBURSAL'?['NONE']:['NONE','MANUAL','DIGITAL','BOTH']).map(v=><option key={v} value={v}>{label(v)}</option>)}</select></label>
          <label>Display order<input type="number" min="1" max="1000" value={r.order} onChange={e=>change(i,'order',Number(e.target.value))}/></label>
        </div>
        <div className="workflow-config-checks"><label><input type="checkbox" checked={r.estamp} disabled={r.signing_method==='NONE'} onChange={e=>change(i,'estamp',e.target.checked)}/> eStamp required</label><label><input type="checkbox" checked={r.per_guarantor} onChange={e=>change(i,'per_guarantor',e.target.checked)}/> One copy per guarantor</label></div>
        {r.signing_method!=='NONE'&&<div className="workflow-config-checks"><strong>Required signers</strong>{roles.map(role=><label key={role}><input type="checkbox" checked={r.signers.includes(role)} onChange={e=>change(i,'signers',e.target.checked?[...r.signers,role]:r.signers.filter(v=>v!==role))}/>{label(role)}</label>)}</div>}
        <button type="button" className="secondary" onClick={()=>setRules(old=>old.filter((_,n)=>n!==i))}>Remove document</button>
      </fieldset>)}
      {supported.has(stage)&&<button type="button" className="secondary" disabled={editorDisabled} title={editorDisabled?'Wait for configuration to load.':''} onClick={()=>add(stage)}>Add {title} document</button>}
    </section>)}
    <button type="button" className="secondary" disabled={editorDisabled} onClick={refreshTemplates}>Refresh template choices</button><details><summary>Existing template versions ({options.length})</summary><ul>{options.map(t=><li key={t.id}>{templateText(t)} · {t.approval_status}{usable(t)?' · available':' · not selectable'}</li>)}</ul></details>
    {legacy.length>0&&<details><summary>Earlier execution mappings (read-only)</summary><p>These records are retained. They are not copied into approved workflow configurations automatically. Review the exact template versions before choosing them above.</p>{legacy.map(m=><p key={m.id}>{stageName(m.execution_stage)} · v{m.version} · {m.approval_status} — {m.template_ids.map(id=>{const t=templates.find(row=>row.id===id);return t?templateText(t):'Template #'+id;}).join(', ')}</p>)}</details>}
    <p className="muted-copy">Compliance must verify approved legal wording, KFS fields, APR and fees. Do not select an unrelated template simply to pass readiness.</p>
    <label>Change reason<input disabled={editorDisabled} value={reason} onChange={e=>setReason(e.target.value)}/></label>
    <div className="button-row"><button className="accent" disabled={!!disabled} title={disabled} onClick={()=>save()}>Save configuration draft</button>{latest?.approval_status==='DRAFT'&&<button disabled={!!approveDisabled} title={approveDisabled} onClick={()=>save(true)}>Approve configuration</button>}</div>
    {disabled&&<small>{disabled}</small>}{latest?.approval_status==='DRAFT'&&approveDisabled&&<small>{approveDisabled}</small>}
    <details><summary>Revision history</summary>{rows.map(r=><p key={r.id}>v{r.version} · {r.approval_status} · {r.change_reason}</p>)}</details>
  </section>;
}
