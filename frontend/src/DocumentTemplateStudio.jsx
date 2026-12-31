import {GuardedAction} from './WorkflowUI';
import React, {useEffect, useMemo, useRef, useState} from 'react';
import {DataTable,StatusChip,DiffViewer,useModalFocus,useDraftBaseline,useDiscardGuard} from './admin/SharedComponents';

const FIELDS = [
  ['application.application_number','Application number','Application'],
  ['application.loan_account_number','Loan account number','Application'],
  ['application.execution_state','Execution state','Application'],
  ['branch.name','Branch name','Application'],
  ['product.name','Product name','Application'],
  ['borrower.full_name','Borrower name','Application'],
  ['borrower.pan','Borrower PAN','Application'],
  ['borrower.date_of_birth','Borrower date of birth','Application'],
  ['borrower.mobile_number','Borrower mobile','Application'],
  ['borrower.email_address','Borrower email','Application'],
  ['borrower.current_address','Borrower address','Application'],
  ['nominee.name','Nominee name','Application'],
  ['nominee.date_of_birth','Nominee date of birth','Application'],
  ['nominee.relationship','Nominee relationship','Application'],
  ['nominee.mobile','Nominee mobile','Application'],
  ['nominee.address','Nominee address','Application'],
  ['co_borrower.full_name','Co-borrower name','Application'],
  ['guarantor.full_name','Guarantor name','Application'],
  ['approved_credit.amount','Approved loan amount','Credit'],
  ['approved_credit.tenure_months','Approved tenure in months','Credit'],
  ['approved_credit.annual_interest_rate','Approved interest rate','Credit'],
  ['approved_credit.emi','EMI','Credit'],
  ['fee_breakup.total_fees','Total fees','Credit'],
  ['schedule.apr_pct','APR','Credit'],
  ['schedule.emi','Schedule EMI','Credit'],
  ['insurance.election','Insurance election','Insurance'],
  ['insurance.premium_total','Insurance premium','Insurance'],
  ['insurance.sum_assured','Insurance sum assured','Insurance'],
  ['insurance.cover_term_months','Insurance cover term','Insurance'],
  ['insurance.nominee.name','Insurance nominee name','Insurance'],
  ['insurance.nominee.date_of_birth','Insurance nominee date of birth','Insurance'],
  ['insurance.nominee.relationship','Insurance nominee relationship','Insurance'],
  ['insurance.nominee.mobile','Insurance nominee mobile','Insurance'],
  ['insurance.nominee.address','Insurance nominee address','Insurance'],
];

const hasContent = row => Boolean(row.condition_json?.template_format==='PDF_FORM'?row.condition_json.pdf_base64:String(row.html_body||'').trim());
const workflowStage = row => row.stage==='POST_DISBURSAL'?'POST_DISBURSAL':row.execution_stage||
  row.condition_json?.execution_stage||(['ABFPL/PL/LD-01','ABFPL/PL/LD-02'].includes(row.doc_code)?'SANCTION':
  ['ABFPL/PL/LD-10','ABFPL/PL/LD-14'].includes(row.doc_code)?'POST_OPS':'UNASSIGNED');
const stageLabel = value => ({SANCTION:'Sanction',POST_OPS:'Post-Ops',UNASSIGNED:'Not assigned',POST_DISBURSAL:'Post-disbursal'})[value]||'Invalid assignment';
const blankTemplate = (productCode='PERSONAL_EMPLOYEE') => ({
  id:null,doc_code:'',title:'',product_code:productCode,stage:'PRE_DISBURSAL',language:'EN',
  signers:'borrower',required:true,customer_facing:true,include_in_pack:true,
  condition_json:'{}',pdf_base64:'',pdf_field_map:'{}',template_format:'HTML',active:true,execution_stage:'',sort_order:'10',required_fields:'[]',html_body:'',
  change_reason:'Configure product document template',
});
const parseJson = (value,label) => {
  try {return JSON.parse(value||'{}');}
  catch {throw new Error(`${label} must be valid JSON.`);}
};
const previewHtml = body => {
  const samples=Object.fromEntries(FIELDS.map(([key,label])=>[key,`[${label}]`]));
  return String(body||'').replace(/{{\s*([a-zA-Z0-9_.-]+)\s*}}/g,(match,key)=>samples[key]||`[Missing value: ${key}]`);
};

export default function DocumentTemplateStudio({request,products=[],session,initialProductCode='*',independentApproval=false}) {
  const [rows,setRows]=useState([]);const [productCode,setProductCode]=useState(initialProductCode||'*');
  const [editor,setEditor]=useState(null);const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  const [caseId,setCaseId]=useState(''),[preview,setPreview]=useState(null);
  const [customPath,setCustomPath]=useState('credit.');
  const bodyRef=useRef(null);const fileGeneration=useRef(0);
  const productCodes=useMemo(()=>['*',...new Set(products.filter(row=>row.is_active!==false).map(row=>row.product_code).filter(Boolean))],[products]);
  const isAdmin=Boolean(session?.access_admin||session?.role_codes?.some(role=>['ADMIN','SUPER_ADMIN'].includes(role)));
  const direct=!independentApproval&&Boolean(session?.role_codes?.some(role=>['ADMIN','SUPER_ADMIN'].includes(role)));
  const [history,setHistory]=useState(null);
  const historyRef=useModalFocus(direct&&Boolean(history),()=>setHistory(null));
  const draft=useDraftBaseline(editor);
  const {close}=useDiscardGuard({open:Boolean(editor),dirty:draft.dirty,busy,onClose:()=>{fileGeneration.current++;setEditor(null);}});
  const editorRef=useModalFocus(Boolean(editor),close);
  const currentRows=useMemo(()=>{
    if(!direct)return rows;
    const identities=new Map();
    for(const row of rows){
      const key=[row.doc_code,row.product_code,row.language].join('|');
      const old=identities.get(key);
      const approved=row.approval_status==='APPROVED', oldApproved=old?.approval_status==='APPROVED';
      if(!old||(approved!==oldApproved?approved:Number(row.version)>Number(old.version)))identities.set(key,row);
    }
    return [...identities.values()].map(row=>({...row,status:row.approval_status==='APPROVED'&&row.condition_json?.active!==false?'ACTIVE':'INACTIVE',approval_status:undefined}));
  },[rows,direct]);
  function showHistory(row){
    setHistory(rows.filter(item=>['doc_code','product_code','language'].every(key=>item[key]===row[key])).sort((a,b)=>b.version-a.version));
  }
  function historyValue(row){
    if(!row)return null;
    const {draft_revision,condition_json,...record}=row;
    const {pdf_base64,...condition}=condition_json||{};
    return {...record,condition_json:{...condition,...(pdf_base64?{pdf_file:'Stored fillable PDF'}:{})}};
  }
  async function reload(code=productCode) {
    const result=await request(`/documents/templates${code==='*'?'':`?product_code=${encodeURIComponent(code)}`}`);
    setRows(result.items||[]);
  }
  useEffect(()=>{reload().catch(failure=>setError(failure.message));},[productCode]);
  function openEditor(row=null, editCurrent=false) {
    fileGeneration.current++;
    setError('');setNotice('');setHistory(null);
    if(!row){const next=blankTemplate(productCode==='*'?(productCodes[1]||'PERSONAL_EMPLOYEE'):productCode);draft.markClean(next);setEditor(next);return;}
    const next={...row,template_format:row.condition_json?.template_format||'HTML',pdf_base64:row.condition_json?.pdf_base64||'',pdf_field_map:JSON.stringify(row.condition_json?.pdf_field_map||{},null,2),active:row.condition_json?.active!==false,execution_stage:workflowStage(row),id:editCurrent?row.id:null,signers:(row.signers||[]).join(', '),condition_json:JSON.stringify(Object.fromEntries(Object.entries(row.condition_json||{}).filter(([key])=>!['pdf_base64','pdf_field_map','template_format','active'].includes(key))),null,2),
      required_fields:JSON.stringify(row.required_fields||[],null,2),sort_order:String(row.sort_order||10),
      change_reason:direct?'':editCurrent?'Update current draft wording':`Create new version from ${row.doc_code} v${row.version}`};draft.markClean(next);setEditor(next);
  }
  function insertField(key) {
    const target=bodyRef.current;
    const token=`{{${key}}}`;
    if(!target){setEditor(current=>({...current,html_body:`${current.html_body}${token}`}));return;}
    const start=target.selectionStart,end=target.selectionEnd;
    const next=`${editor.html_body.slice(0,start)}${token}${editor.html_body.slice(end)}`;
    setEditor(current=>({...current,html_body:next}));
    requestAnimationFrame(()=>{target.focus();target.setSelectionRange(start+token.length,start+token.length);});
  }
  function insertCustomField() {
    const requiredFields=parseJson(editor.required_fields,'Required fields');
    if(!Array.isArray(requiredFields))throw new Error('Required fields must be a JSON array of variable names.');
    if(!requiredFields.includes(customPath))setEditor(current=>({...current,
      required_fields:JSON.stringify([...requiredFields,customPath],null,2)}));
    insertField(customPath);
  }
  async function save(event) {
    event.preventDefault();setBusy(true);setError('');setNotice('');
    try {
      const signers=editor.signers.split(',').map(value=>value.trim()).filter(Boolean);
      let requiredFields=parseJson(editor.required_fields,'Required fields');
      const condition=parseJson(editor.condition_json,'Condition');
      if(!condition||Array.isArray(condition)||typeof condition!=='object')throw new Error('Condition must be a JSON object.');
      if(editor.stage==='PRE_DISBURSAL'&&editor.product_code!=='PERSONAL_EMPLOYEE')condition.execution_stage=editor.execution_stage||workflowStage({...editor,execution_stage:undefined,condition_json:condition});
      else if(editor.stage==='PRE_DISBURSAL'&&editor.product_code==='PERSONAL_EMPLOYEE')condition.execution_stage=condition.execution_stage||'UNASSIGNED';
      else delete condition.execution_stage;
      const pair=['ABFPL/PL/LD-01','ABFPL/PL/LD-02'].includes(editor.doc_code.trim());
      if(condition.execution_stage==='SANCTION'&&!pair)throw new Error('Only the Sanction Order (LD-01) and KFS (LD-02) can be assigned to Sanction.');
      if(condition.execution_stage==='POST_OPS'&&pair)throw new Error('Sanction Order and KFS cannot be assigned to Post-Ops.');
      if(!Array.isArray(requiredFields))throw new Error('Required fields must be a JSON array of variable names.');
      if(editor.active===false)condition.active=false;else delete condition.active;
      if(editor.template_format==='PDF_FORM'){
        condition.template_format='PDF_FORM';
        if(!editor.pdf_base64)throw new Error('Choose a fillable PDF file.');
        condition.pdf_base64=editor.pdf_base64;
        condition.pdf_field_map=parseJson(editor.pdf_field_map,'PDF field mapping');
      }else if(!editor.html_body.trim())throw new Error('Paste the approved HTML document content before saving.');
      const customFields=[...editor.html_body.matchAll(/{{\s*((?:preops|credit)\.[a-zA-Z0-9_.-]+)\s*}}/g)].map(match=>match[1]);
      requiredFields=[...new Set([...requiredFields,...customFields])];
      const payload={doc_code:editor.doc_code.trim(),title:editor.title.trim(),product_code:editor.product_code.trim(),stage:editor.stage,
        language:editor.language,signers,required:Boolean(editor.required),customer_facing:Boolean(editor.customer_facing),
        include_in_pack:Boolean(editor.include_in_pack),condition_json:condition,sort_order:Number(editor.sort_order),
        required_fields:requiredFields,html_body:condition.template_format==='PDF_FORM'?'':editor.html_body,change_reason:editor.change_reason.trim()};
      const editing=Boolean(editor.id);
      if(editing)await request(`/documents/templates/${editor.id}${direct?'?direct=true':''}`,{...payload,expected_revision:editor.draft_revision},'PUT');
      else await request('/documents/templates'+(direct?'?direct=true':''),payload,'POST');
      fileGeneration.current++;setEditor(null);setNotice(direct?'Saved current template. Existing issued files and assigned template references are unchanged.':editing?`Draft v${editor.version} updated. A different Admin must approve it before PDF generation.`:'Draft template saved. A different Admin must approve it before it can appear in a PDF pack.');
      await reload();
    } catch(failure) {setError(failure.message);} finally {setBusy(false);}
  }
  async function approve(row) {
    setBusy(true);setError('');setNotice('');
    try {await request(`/documents/templates/${row.id}/approve`,{expected_revision:row.draft_revision},'POST');setNotice(`${row.title} v${row.version} approved.`);await reload();}
    catch(failure) {setError(failure.message);} finally {setBusy(false);}
  }
  async function previewCase(row){
    setBusy(true);setError('');setPreview(null);
    try{const result=await request('/documents/templates/'+row.id+'/preview?application_id='+encodeURIComponent(caseId));setPreview(result);}
    catch(e){setError(e.message);}finally{setBusy(false);}
  }
  const codeChoices=productCodes.filter(code=>code!=='*');
  return <section className="document-template-studio">
    <section className="panel document-template-intro">
      <div><span className="eyebrow">DOCUMENT TEMPLATE MASTER</span><h2>Document templates</h2>
        <p>Upload approved HTML wording or a fillable PDF. Use Generated PDF rules for configured execution and historical split-flow cases. The fixed consolidated Sanction pack selects approved source templates by document code and language. Earlier issued documents and assignments remain unchanged.</p></div>
      <label>Product filter<select value={productCode} onChange={event=>setProductCode(event.target.value)}>{productCodes.map(code=><option key={code} value={code}>{code==='*'?'All products':code}</option>)}</select></label>
      <GuardedAction className="accent" type="button" disabled={!isAdmin} reason={'Administrator access is required.'} title={!isAdmin?'Only administrators may create templates':undefined} onClick={()=>openEditor()}>New template</GuardedAction>
    </section>
    {error&&<p className="policy-error" role="alert">{error}</p>}{notice&&<p className="catalog-notice" role="status">{notice}</p>}
    <section className="panel entry"><h3>Data dictionary</h3><details><summary>Available standard data keys and sample values</summary><div className="table-scroll"><table><thead><tr><th>Placeholder</th><th>Source</th><th>Sample</th></tr></thead><tbody>{FIELDS.map(([key,name,source])=><tr key={key}><td><code>{key}</code></td><td>{source}</td><td>{name==='Borrower name'?'Example Borrower':name.includes('amount')?'200000':name==='APR'?'30.5':'Example '+name.toLowerCase()}</td></tr>)}</tbody></table></div></details><label>Real case internal ID<input type="number" min="1" value={caseId} onChange={e=>setCaseId(e.target.value)}/></label>{preview?.missing_fields?.length>0&&<div role="alert">{preview.readiness.map(r=><p key={r.owner_step}>{r.owner_stage} / {r.owner_step}: {r.missing_fields.join(', ')}</p>)}</div>}{preview?.pdf_base64&&<iframe title="Real case preview" style={{width:'100%',height:500}} src={'data:application/pdf;base64,'+preview.pdf_base64}/>}</section>
    <section className="panel document-template-help"><strong>Dynamic values</strong><span>Use the exact token shown, for example <code>{'{{borrower.full_name}}'}</code>. Values are read from the saved application, Credit decision and insurance election. A missing mandatory value blocks generation and is reported by field name.</span></section>
    <section className="panel catalog-table"><div className="section-title"><div><h2>{currentRows.length} {direct?'templates':'template versions'}</h2></div><small>{direct?"Save approved wording as the current master. Existing files and explicit product mappings remain unchanged.":"Edit drafts in place; approved versions remain unchanged. Drafts never enter a generated pack."}</small></div>
      <DataTable rows={currentRows} currentOnly={direct} facets={[{key:"language",label:"Language"},{key:"stage",label:"Stage"}]} initialSortKey="sort_order" columns={[
        {key:'title',label:'Document',render:row=><><strong>{row.title}</strong><small>{row.doc_code} · {row.product_code} · {row.stage?.replaceAll('_',' ')}</small></>},
        {key:'execution_stage',label:'Legacy assignment',render:row=><>{stageLabel(workflowStage(row))}{!row.include_in_pack&&row.include_in_pack!==undefined?' · Excluded':''}{row.effective_for_product===true&&<small>Current for selected product</small>}{row.effective_for_product===false&&row.approval_status==='APPROVED'&&<small>Historical / overridden</small>}</>},
        {key:'language',label:'Language'},
        ...(!direct?[{key:'version',label:'Version',render:row=>`v${row.version}`}]:[]),
        {key:direct?'status':'approval_status',label:'Status',render:row=><StatusChip value={direct?row.status:row.approval_status}/>},
        {key:'actions',label:'Actions',render:row=><span className="document-template-actions"><GuardedAction type="button" disabled={busy||!caseId||!isAdmin} reason={busy?'An action is in progress.':!isAdmin?'Administrator access is required.':'Enter a real case internal ID first.'} title={!caseId?'Enter a real case internal ID first':busy?'Please wait':''} onClick={()=>previewCase(row)}>Preview with a real case</GuardedAction>{direct&&<><button type="button" className="secondary" onClick={()=>openEditor(row,true)}>Edit</button><button type="button" className="secondary" onClick={()=>showHistory(row)}>History</button></>}{!direct&&isAdmin&&row.approval_status==='DRAFT'&&<GuardedAction type="button" className="secondary" disabled={busy} reason={'An action is in progress.'} onClick={()=>openEditor(row,true)}>Edit draft</GuardedAction>}{!direct&&<GuardedAction type="button" className="secondary" disabled={busy||!isAdmin} reason={busy?'An action is in progress.':'Administrator access is required.'} onClick={()=>openEditor(row)}>New version</GuardedAction>}{!direct&&isAdmin&&row.approval_status==='DRAFT'&&<><GuardedAction type="button" className="accent" disabled={busy||!hasContent(row)||Number(row.maker_id)===Number(session?.employee_id)} reason={busy?'An action is in progress.':!hasContent(row)?'Import the approved legal content first.':'A different authorized Admin must approve this template.'} title={!hasContent(row)?'Import the approved HTML wording using Edit draft first':Number(row.maker_id)===Number(session?.employee_id)?'A different Admin must approve this template':''} onClick={()=>approve(row)}>Approve</GuardedAction>{!hasContent(row)&&<small role="note">Import approved HTML wording before approval using Edit draft.</small>}</>}</span>},
      ]} pageSize={10} emptyText="No HTML templates are configured for this product yet."/>
    </section>
    {direct&&history&&<div className="master-editor-backdrop"><section className="panel master-editor-modal" ref={historyRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Template history"><div className="section-title"><h2>Template history</h2><button type="button" className="secondary" data-modal-initial-focus onClick={()=>setHistory(null)}>Close</button></div>{history.map((row,index)=><article key={row.id}><strong>{row.approved_at||row.created_at||'Date unavailable'} · Employee {row.checker_id||row.maker_id||'System'}</strong><p>{row.change_reason}</p><DiffViewer oldValue={historyValue(history[index+1])} newValue={historyValue(row)}/></article>)}</section></div>}
    {editor&&<div className="master-editor-backdrop document-template-backdrop" role="presentation" onMouseDown={event=>event.target===event.currentTarget&&close()}>
      <form className="panel document-template-editor" ref={editorRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="template-editor-title" onSubmit={save} onMouseDown={event=>event.stopPropagation()}>
        <div className="section-title"><div><span className="eyebrow">{direct?'DOCUMENT TEMPLATE':editor.id?`EDIT DRAFT · v${editor.version}`:'NEW VERSION · MAKER-CHECKER'}</span><h2 id="template-editor-title">{editor.id?(direct?'Edit '+editor.title:`Edit ${editor.title} · v${editor.version}`):'Configure HTML template'}</h2></div><GuardedAction type="button" className="secondary" data-modal-initial-focus disabled={busy} reason="Wait for the current action to finish before closing." onClick={close}>Close</GuardedAction></div>
        {(error||notice)&&<p className={error?'policy-error':'catalog-notice'} role={error?'alert':'status'}>{error||notice}</p>}
        <div className="document-template-fields">
          <label>Template format<select value={editor.template_format||'HTML'} onChange={e=>setEditor({...editor,template_format:e.target.value})}><option value="HTML">HTML</option><option value="PDF_FORM">Fillable PDF</option></select></label>
          <label><input type="checkbox" checked={editor.active!==false} onChange={e=>setEditor({...editor,active:e.target.checked})}/> Active</label>
          <label>Document code<input readOnly={Boolean(editor.id)} required minLength="5" maxLength="48" pattern="[A-Za-z0-9/_-]+" value={editor.doc_code} onChange={event=>setEditor({...editor,doc_code:event.target.value})} placeholder="ABFPL/PL/LD-01"/></label>
          <label>Document title<input required minLength="2" maxLength="180" value={editor.title} onChange={event=>setEditor({...editor,title:event.target.value})} placeholder="Sanction Letter"/></label>
          <label>Product<select disabled={Boolean(editor.id)} value={editor.product_code} onChange={event=>setEditor({...editor,product_code:event.target.value})}>{codeChoices.map(code=><option key={code}>{code}</option>)}<option value="*">All products</option></select></label>
          <label>Stage<select value={editor.stage} onChange={event=>setEditor({...editor,stage:event.target.value})}><option value="PRE_DISBURSAL">Pre-disbursal</option><option value="POST_DISBURSAL">Post-disbursal</option></select></label>
          {editor.stage==='PRE_DISBURSAL'&&editor.product_code!=='PERSONAL_EMPLOYEE'&&<label>Legacy workflow assignment<select value={editor.execution_stage||workflowStage({...editor,condition_json:{}})} onChange={event=>setEditor({...editor,execution_stage:event.target.value})}><option value="UNASSIGNED">Not assigned to workflow</option><option value="SANCTION">Sanction Order + KFS</option><option value="POST_OPS">Post-Ops · Agreement generation</option></select><small>Only approved, included documents in the selected customer language are generated.</small></label>}
          <label>Language<select disabled={Boolean(editor.id)} value={editor.language} onChange={event=>setEditor({...editor,language:event.target.value})}><option value="EN">English</option><option value="TE">Telugu</option></select></label>
          <label>Order in PDF<input required type="number" min="1" value={editor.sort_order} onChange={event=>setEditor({...editor,sort_order:event.target.value})}/></label>
          {editor.product_code==='PERSONAL_EMPLOYEE'&&<p className="document-template-wide">Signing, mandatory/conditional requirements and stage assignment are controlled in Documents → Generated PDF rules, not this template.</p>}
          {editor.product_code!=='PERSONAL_EMPLOYEE'&&<><label>Signer roles<input value={editor.signers} onChange={event=>setEditor({...editor,signers:event.target.value})} placeholder="borrower, guarantor, company"/><small>Comma-separated: borrower, co_borrower, guarantor, company</small></label>
          <label>Condition JSON<input value={editor.condition_json} onChange={event=>setEditor({...editor,condition_json:event.target.value})} placeholder="{}"/><small>Optional condition, e.g. insurance_elected (opt-in only) or insurance_offered (offer/election form).</small></label></>}
          <label className="document-template-wide">Required fields JSON<input value={editor.required_fields} onChange={event=>setEditor({...editor,required_fields:event.target.value})} placeholder={'["borrower.full_name"]'}/></label>
          {editor.template_format==='PDF_FORM'?<><label className="document-template-wide">Fillable PDF (max 3 MB)<input type="file" accept="application/pdf" onChange={async e=>{const file=e.target.files?.[0];if(!file)return;if(file.size>3*1024*1024){setError('Choose a PDF no larger than 3 MB.');return;}const generation=++fileGeneration.current;const reader=new FileReader();reader.onload=()=>{if(generation===fileGeneration.current)setEditor(current=>current?({...current,pdf_base64:String(reader.result).split(',')[1]}):current);};reader.onerror=()=>{if(generation===fileGeneration.current)setError('Could not read the PDF.');};reader.readAsDataURL(file);}}/><small>{editor.pdf_base64?'PDF selected.':'Select approved fillable PDF.'}</small></label><label className="document-template-wide">PDF field mapping<textarea rows="8" value={editor.pdf_field_map} onChange={e=>setEditor({...editor,pdf_field_map:e.target.value})}/><small>Exact PDF field names mapped to saved data keys. Checkboxes and radio choices require the original PDF export value (for example /On). Leave signatures, consent and fields for manual completion as null.</small></label></>:<>
          <div className="document-template-wide document-variable-picker"><strong>Insert dynamic value</strong><div>{FIELDS.map(([key,label,source])=><button key={key} type="button" className="secondary" title={`${source} · {{${key}}}`} onClick={()=>insertField(key)}>{label}</button>)}</div><label className="document-custom-variable">Add a custom Pre-Ops/Credit field path<input value={customPath} onChange={event=>setCustomPath(event.target.value)} placeholder="credit.employer_reference"/><GuardedAction type="button" className="secondary" disabled={!/^(preops|credit)\.[A-Za-z0-9_.-]+$/.test(customPath)} reason={'Enter a field path beginning with preops. or credit.'} onClick={()=>{try{insertCustomField();}catch(failure){setError(failure.message);}}}>Insert and collect this field</GuardedAction><small>Fields under <code>preops.*</code> appear in Pre-Ops; <code>credit.*</code> appear in Credit. They are required and saved against the application.</small></label></div>
          <label className="document-template-wide">Import HTML file<input type="file" accept=".html,.htm,text/html" onChange={async event=>{const file=event.target.files?.[0];if(!file)return;const generation=++fileGeneration.current;try{const body=await file.text();if(generation===fileGeneration.current){setEditor(current=>current?({...current,html_body:body}):current);setError('');}}catch{if(generation===fileGeneration.current)setError('Could not read the selected HTML file.');}event.target.value='';}}/><small>Choose a locally saved .html or .htm template. Uploading a PDF or Word sample is not supported here.</small></label>
          <label className="document-template-wide">HTML body<textarea ref={bodyRef} required rows="14" spellCheck="false" value={editor.html_body} onChange={event=>setEditor({...editor,html_body:event.target.value})} placeholder="Paste the approved document HTML here. Insert placeholders from the list above."/></label>
          <div className="document-template-wide"><strong>Preview with sample values</strong><iframe className="document-template-preview" title="Template preview" sandbox="" srcDoc={previewHtml(editor.html_body)}/></div>
          </>}
          <label>Change reason<input required minLength="5" maxLength="500" value={editor.change_reason} onChange={event=>setEditor({...editor,change_reason:event.target.value})}/></label>
          {editor.product_code!=='PERSONAL_EMPLOYEE'&&<><label className="document-template-check"><input type="checkbox" checked={editor.required} onChange={event=>setEditor({...editor,required:event.target.checked})}/> Required document</label>
          <label className="document-template-check"><input type="checkbox" checked={editor.customer_facing} onChange={event=>setEditor({...editor,customer_facing:event.target.checked})}/> Customer-facing</label>
          <label className="document-template-check"><input type="checkbox" checked={editor.include_in_pack} onChange={event=>setEditor({...editor,include_in_pack:event.target.checked})}/> Include in PDF pack</label></>}
        </div>
        <div className="button-row"><GuardedAction className="accent" disabled={busy||!isAdmin} reason={busy?'An action is in progress.':'Administrator access is required.'}>{busy?'Saving…':direct||editor.id?'Save changes':'Save draft version'}</GuardedAction><small>{direct?'Use only business-approved legal wording. Existing product mappings must be updated explicitly.':'Approval by a different Admin is required before PDF generation.'}</small></div>
      </form>
    </div>}
  </section>;
}
