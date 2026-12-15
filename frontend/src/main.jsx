Warning: truncated output (original token count: 40681)
Total output lines: 1538

import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {formatApiError} from './apiError';
import logo from './assets/ayodhya-finance.webp';
import EmployeeAccess from './EmployeeAccess';
import OrgMasters from './OrgMasters';
import ProductMasters from './ProductMasters';
import PolicyMaster from './PolicyMaster';
import AuditApprovals from './AuditApprovals';
import MasterAdmin from './admin/MasterAdmin';
import ApplicationStage from './ApplicationStage';
import CreditWorkspace from './CreditWorkspace';
import CreditMyCases from './CreditMyCases.jsx';
import PostSanctionWorkspace from './PostSanctionWorkspace';
import PreOpsWorkspace from './PreOpsWorkspace.jsx';
import DeveloperTools from './DeveloperTools.jsx';
import ScreeningMaster from './ScreeningMaster.jsx';
import LoanNumberMaster from './LoanNumberMaster.jsx';
import AllocationOverview from './AllocationOverview.jsx';
import TechnicalErrorDetails from './TechnicalErrorDetails.jsx';
import AccordionSidebar, {SidebarIcon} from './AccordionSidebar';
import CaseStageNavigation from './CaseStageNavigation.jsx';
import {displayName, formatDate, formatIndianAmount} from './formatters';
import {getConfiguredMenuSubmenus, getConfiguredStageMenus} from './workflowNavigation';
import {applicationReadinessState} from './applicationReadiness';
import {buildDocumentCategoryOptions, defaultDocumentCategory} from './documentCategories';
import {defaultCaseDetailScreen, resolveCaseScreen} from './caseScreenRegistry.js';
import {validateBureauSection} from './bureauValidation.js';
import {canReadApplicationLeadQueue, isCreditAnalystOnly} from './creditAccess.js';
import {applicationSectionEditAccess} from './applicationSectionAccess.js';
import './style.css';
import './shell.css';

function PackStatus({packId}) {
  const [status,setStatus]=useState(null);
  useEffect(()=>{let active=true;request('/documents/packs/'+packId).then(value=>{if(active)setStatus(value);}).catch(()=>{});return()=>{active=false;};},[packId]);
  if(!status)return <small>Loading pack status…</small>;
  return <><small>{status.stamps?.length?`Stamp: ${status.stamps[0].status}`:'Stamp: pending'}</small>{status.signers?.length>0&&status.signers.map(signer=><small key={signer.id}>{displayName(signer.signer_role)} · {signer.status}</small>)}</>;
}

function DocumentPackPanel({documentPacks,insuranceStatus,busy,onGenerate,canGenerate,generationUnavailable=false,
  readiness,packFailure,onNavigate,onRefresh}) {
  return <section className="pack-management">
    <div className="section-title"><div><span className="eyebrow">SANCTION · POST-OPS</span><h3>Document pack, e-stamp &amp; e-sign</h3></div>{canGenerate?<button type="button" className="accent" onClick={onGenerate} disabled={busy||!readiness?.ready}>Generate pre-disbursal pack</button>:generationUnavailable&&<small className="muted-copy">Only Sanction or Operations staff can generate this pack.</small>}</div>
    {canGenerate&&readiness&&<div className={`pack-readiness ${readiness.ready?'is-ready':'is-missing'}`} aria-live="polite">
      {readiness.error?<p role="alert">Document readiness could not be checked. Generation is disabled.</p>:readiness.ready?<p>Ready to generate the pre-disbursal pack.</p>:<>
        <strong>{readiness.missing_count} {readiness.missing_count===1?'item':'items'} missing</strong>
        <button type="button" className="secondary pack-readiness-refresh" disabled={busy} onClick={onRefresh}>Refresh readiness</button>
        <ul>{readiness.items.map((item,index)=><li key={`${item.owner_stage}-${item.field}-${index}`}>
          <span>{item.label}{item.missing_fields?.length?`: ${item.missing_fields.join(', ')}`:''}{item.templates?.length?` · ${item.templates.join(', ')}`:''}</span>
          <a href={`#step-${encodeURIComponent(item.owner_stage)}-${encodeURIComponent(item.owner_step)}`} className="text-button"
            onClick={event=>{event.preventDefault();onNavigate?.(item);}}>Go to {item.owner_step}</a>
        </li>)}</ul>
      </>}
    </div>}
    {packFailure&&<div className="error-banner pack-generation-error" role="alert"><span>{packFailure.message}</span><TechnicalErrorDetails failure={packFailure}/></div>}
    {documentPacks.length===0?<p className="empty">No generated pack yet. Pack creation uses saved application data and approved templates.</p>:<div className="pack-list">{documentPacks.map(pack=><article className="pack-row" key={pack.id}><div><strong>Pack v{pack.version}</strong><small>{pack.stage?.replaceAll('_',' ')} · {pack.language} · {pack.page_count||0} pages · SHA-256 {pack.sha256?.slice(0,12)||'—'}</small></div><span className="status-pill">{pack.status}</span>{pack.storage_key&&<a href={'/api/documents/packs/'+pack.id+'/download'} target="_blank" rel="noopener">Download</a>}</article>)}</div>}
    <div className="pack-status-grid"><div><strong>E-stamp</strong>{documentPacks.length?documentPacks.slice(0,1).map(pack=><PackStatus key={pack.id} packId={pack.id}/>):<small>Waiting for pack</small>}</div><div><strong>Insurance</strong>{insuranceStatus.length?insuranceStatus.map((item,index)=><small key={index}>{item.election?.election==='OPT_OUT'?'Declined':item.election?.status||'Elected'}{item.submission?.status?' · '+item.submission.status:''}</small>):<small>No election recorded</small>}</div></div>
  </section>;
}

const retiredLoginFeeNames = new Set(['login fee', 'login_fee', 'login_fee_received']);
function isRetiredLoginFeeStep(step) {
  const values = typeof step === 'string' ? [step] : [step?.label, step?.code, step?.name];
  return values.some(value => retiredLoginFeeNames.has(String(value || '').trim().toLowerCase()));
}
function hasWorkflowStepLabel(step) {
  const label = typeof step === 'string' ? step : step?.label;
  return typeof label === 'string' && label.trim().length > 0;
}
function withoutRetiredLoginFee(stage) {
  return {
    ...stage,
    sub_stages: Array.isArray(stage.sub_stages) ? stage.sub_stages.filter(step => hasWorkflowStepLabel(step) && !isRetiredLoginFeeStep(step)) : stage.sub_stages,
    steps: Array.isArray(stage.steps) ? stage.steps.filter(step => hasWorkflowStepLabel(step) && !isRetiredLoginFeeStep(step)) : stage.steps,
  };
}

const EMPLOYMENT_FIELD_LABELS={
  employer_name:{label:'Employer name',aliases:['Employer name']},
  employer_type:{label:'Employer type',aliases:['Employer type']},
  designation:{label:'Designation',aliases:['Designation']},
  employment_since:{label:'Employed since',aliases:['Employed since','Current employment start date']},
  employee_id:{label:'Employee ID',aliases:['Employee ID']},
  employment_type:{label:'Employment type',aliases:['Employment type']},
  gross_salary:{label:'Gross monthly salary',aliases:['Gross monthly salary']},
  net_salary:{label:'Net salary',aliases:['Net salary','Net monthly salary']},
  other_income:{label:'Other monthly income',aliases:['Other monthly income']},
  monthly_obligations:{label:'Existing monthly obligations',aliases:['Existing monthly obligations']},
  salary_bank_name:{label:'Salary bank account bank name',aliases:['Salary bank account bank name','Salary account bank']},
  salary_account:{label:'Salary bank account available',aliases:['Salary bank account available','Salary bank account is required','Salary bank account']},
};
const REQUIRED_EMPLOYMENT_FIELDS=Object.keys(EMPLOYMENT_FIELD_LABELS).filter(key=>!['other_income','monthly_obligations'].includes(key));
function financialFieldErrors(message) {
  const text=String(message||'');
  const listed=text.match(/Complete required field\(s\):\s*(.*)$/i)?.[1];
  const labels=listed?listed.split(/,\s*/):Object.values(EMPLOYMENT_FIELD_LABELS)
    .filter(item=>item.aliases.some(alias=>text.toLowerCase().includes(alias.toLowerCase())))
    .map(item=>item.label);
  const errors={};
  for(const label of labels){
    const found=Object.entries(EMPLOYMENT_FIELD_LABELS).find(([,item])=>
      item.aliases.some(alias=>alias.toLowerCase()===label.trim().toLowerCase())||
      (!listed&&item.aliases.some(alias=>text.toLowerCase().includes(alias.toLowerCase()))));
    if(found)errors[found[0]]=listed?`${found[1].label} is required.`:text;
  }
  return errors;
}

async function request(path, payload, method = payload === undefined ? 'GET' : 'POST') {
  const requestId=globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const headers={'X-Request-ID':requestId};
  if (payload !== undefined) headers['Content-Type']='application/json';
  let response;
  try {
    response = await fetch('/api' + path, {
      method,
      headers,
      credentials:'include',
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
  } catch {
    const failure=new Error('Unable to reach the service. Check your connection and retry.');
    failure.requestId=requestId;
    throw failure;
  }
  const data = response.headers.get('content-type')?.includes('application/json')
    ? await response.json().catch(() => null) : null;
  if(response.status===401&&path!=='/login') window.dispatchEvent(new Event('ayodhya-session-expired'));
  if (!response.ok || data === null) {
    const serverDetail=data?.detail&&typeof data.detail==='object'?data.detail:{};
    const serverTechnicalDetails=serverDetail.technical_details||null;
    const referenceId=serverTechnicalDetails?.reference_id||serverDetail.reference_id||response.headers.get('X-Request-ID')||requestId;
    const technicalDetails=serverTechnicalDetails||(serverDetail.diagnostics?{
      reference_id:referenceId,request_path:path,exception_summary:'Document pack validation provenance',
      diagnostics:serverDetail.diagnostics}:null);
    const detailMessage=formatApiError(data);
    const message = response.status >= 500
      ? `Something went wrong while processing this request. Please retry. Reference: ${referenceId}`
      : detailMessage || (data === null
        ? 'Unable to reach the API. Check that FastAPI is running on port 8000.'
        : 'Check the entered values.');
    const failure=new Error(typeof message==='string'?message:'The request could not be completed.');
    failure.status=response.status;
    failure.requestId=referenceId;
    failure.requestPath=technicalDetails?.request_path||path;
    failure.field=serverDetail.field||null;
    failure.validationErrors=serverDetail.errors||serverDetail.missing_fields||[];
    failure.technicalDetails=technicalDetails;
    throw failure;
  }
  return data;
}

const businessDate = new Intl.DateTimeFormat('en-CA', {timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit'});
const dayLabel = new Intl.DateTimeFormat('en-IN', {timeZone: 'Asia/Kolkata', weekday: 'short'});
const iconPaths = {
  dashboard: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  register: 'M5 3h14v18H5z M8 8h8 M8 12h8 M8 16h5',
  access: 'M12 3l8 3v5c0 5-4 8-8 10-4-2-8-5-8-10V6z M8 12l3 3 5-6',
  checklist: 'M9 6h11 M9 12h11 M9 18h11 M3 6l1 1 2-2 M3 12l1 1 2-2 M3 18l1 1 2-2',
  products: 'M4 4h7v7H4z M13 4h7v7h-7z M4 13h7v7H4z M13 13h7v7h-7z',
  workflow: 'M4 5h16 M4 12h16 M4 19h16 M8 3v4 M16 10v4 M10 17v4',
  policies: 'M6 3h12v18H6z M9 8h6 M9 12h6 M9 16h4',
  organization: 'M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M10 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M20 8v6 M23 11h-6',
  calendar: 'M3 6h18v15H3z M7 3v6 M17 3v6 M3 11h18 M7 15h4',
  audit: 'M4 4h16v16H4z M8 8h8 M8 12h8 M8 16h5',
  developer_tools: 'M12 8v4l3 2 M4 4l3 1 2-2 3 1 1 3 3 1-1 3 2 2-2 3-3-1-2 2-3-1-1-3-3-1 1-3-2-2z',
};
function WorkspaceIcon({name}) {
  return <svg className="workspace-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={iconPaths[name]} /></svg>;
}
const ADMIN_ITEM_ICONS={
  Branches:'organization',Employees:'organization','Roles & permissions':'access',
  Products:'products',Charges:'register',Documents:'register',Policies:'policies',
  vendors:'organization',banks:'register',lenders:'register',states:'calendar',cities:'calendar',
  pincodes:'calendar',branch_serviceability:'calendar',reason_codes:'register',
  notification_templates:'checklist',holidays:'calendar',weekly_offs:'calendar',
  working_hours:'calendar',approvals:'checklist',audit:'audit',settings:'workflow',
  access:'access',workflow:'workflow','Excel import':'register',
  developer_tools:'developer_tools',negative_list:'audit',
};
function SettingsHub({groups,onSelect}) {
  return <section className="settings-hub-page">
    <div className="page-heading"><div><span className="eyebrow">ADMINISTRATION</span><h1>Settings</h1><p>Choose a configuration screen. Options are shown based on your permissions.</p></div></div>
    <div className="settings-hub-groups">{groups.map(group=><section className="panel settings-hub-group" key={group.title}>
      <h2>{group.title}</h2><div className="settings-hub-grid">{group.items.map(([label,target,, ,screen])=><button type="button" className="settings-hub-item" key={`${target}-${screen||label}`} title={label} aria-label={label} data-tooltip={label} onClick={()=>onSelect(target,screen)}>
        <WorkspaceIcon name={ADMIN_ITEM_ICONS[screen]||ADMIN_ITEM_ICONS[label]||'workflow'} /><span className="settings-hub-sr-only">{label}</span>
      </button>)}</div>
    </section>)}</div>
  </section>;
}

function Activity({cases}) {
  const today = Date.now();
  const counts = new Map();
  for (const record of cases) {
    if (!record.created_at) continue;
    const date = new Date(record.created_at + (/Z$|[+-]\d{2}:\d{2}$/.test(record.created_at) ? '' : 'Z'));
    if (Number.isNaN(date.getTime())) continue;
    const key = businessDate.format(date);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const days = Array.from({length: 7}, (_, index) => {
    const date = new Date(today - (6 - index) * 86400000);
    return {label: dayLabel.format(date), count: counts.get(businessDate.format(date)) || 0};
  });
  const peak = Math.max(1, ...days.map(day => day.count));
  return <section className="panel activity">
    <div className="widget-heading"><div><h2>Application activity</h2><small>Applications created · last 7 days (IST)</small></div><strong>{days.reduce((total, day) => total + day.count, 0)}</strong></div>
    <div className="activity-chart" aria-label="Applications created by day">
      {days.map(day => <div className="activity-day" key={day.label}>
        <div className="activity-bar-area"><div className="activity-bar" style={{height: day.count ? (day.count / peak * 80 + 12) + '%' : '3px'}}><span>{day.count}</span></div></div>
        <small>{day.label}</small>
      </div>)}
    </div>
  </section>;
}

function readEmployeeSession() {
  try {
    const employee = JSON.parse(localStorage.getItem('employee') || 'null');
    return employee && Array.isArray(employee.branches) ? employee : null;
  } catch {
    return null;
  }
}

function ProjectChecklist({items, canEdit, loading, savingKey, onSave}) {
  const [drafts, setDrafts] = useState({});
  const grouped = items.reduce((result, item) => {
    (result[item.area] ||= []).push(item);
    return result;
  }, {});
  const completed = items.filter(item => item.status === 'COMPLETED').length;
  const counts = Object.fromEntries(['PENDING','IN_PROGRESS','COMPLETED','BLOCKED'].map(status => [
    status, items.filter(item => item.status === status).length,
  ]));
  const statusLabel = {PENDING:'Pending', IN_PROGRESS:'In progress', COMPLETED:'Completed', BLOCKED:'Blocked'};
  return <section className="project-checklist-page">
    <div className="page-heading checklist-heading"><div><span className="eyebrow">AYODHYA FINANCE · PROJECT TRACKER</span><h1>Project completion checklist</h1><p>LOS, every product, LMS, Accounts, integrations and go-live readiness.</p></div><span className="checklist-permission">{canEdit ? 'Super Admin · editable' : 'Read only'}</span></div>
    <section className="panel checklist-overview">
      <div className="checklist-progress-copy"><strong>{completed} of {items.length} completed</strong><span>{items.length ? Math.round(completed / items.length * 100) : 0}% overall</span></div>
      <div className="checklist-progress"><span style={{width: `${items.length ? completed / items.length * 100 : 0}%`}} /></div>
      <div className="checklist-counts">{Object.entries(counts).map(([status,count])=><span key={status} className={`checklist-count ${status.toLowerCase()}`}><strong>{count}</strong>{statusLabel[status]}</span>)}</div>
    </section>
    {loading ? <section className="panel checklist-empty">Loading checklist…</section> : !items.length ? <section className="panel checklist-empty">Checklist is empty. Apply the LOS migration and run the seed command to load the project steps.</section> : Object.entries(grouped).map(([area, rows])=><section className="panel checklist-area" key={area}>
      <div className="checklist-area-heading"><div><span className="eyebrow">PROJECT AREA</span><h2>{area}</h2></div><span>{rows.filter(item=>item.status==='COMPLETED').length} / {rows.length} complete</span></div>
      <div className="checklist-items">{rows.map(item=>{
        const draft = drafts[item.checklist_key] || {status:item.status,owner:item.owner||'',notes:item.notes||''};
        const changed = draft.status !== item.status || draft.owner !== (item.owner||'') || draft.notes !== (item.notes||'');
        const patchDraft = values=>setDrafts(current=>({...current,[item.checklist_key]:{...draft,...values}}));
        return <article className={`checklist-item ${item.status.toLowerCase()}`} key={item.checklist_key}>
          <div className="checklist-item-copy"><div className="checklist-item-title"><h3>{item.title}</h3><span className={`checklist-status ${item.status.toLowerCase()}`}>{statusLabel[item.status]}</span>{item.is_blocking&&item.status!=='COMPLETED'&&<span className="blocking-tag">Blocks launch</span>}</div><p>{item.definition_of_done}</p>{item.updated_at&&<small>Updated {formatDate(item.updated_at)}</small>}</div>
          <div className="checklist-item-fields">
            <label>Status<select disabled={!canEdit} value={draft.status} onChange={event=>patchDraft({status:event.target.value})}>{Object.entries(statusLabel).map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></label>
            <label>Owner<input disabled={!canEdit} maxLength="120" value={draft.owner} placeholder="Assign owner" onChange={event=>patchDraft({owner:event.target.value})} /></label>
            <label className="checklist-notes">Notes<textarea disabled={!canEdit} maxLength="2000" value={draft.notes} placeholder="Dependency, evidence or next action" onChange={event=>patchDraft({notes:event.target.value})} /></label>
            {canEdit&&<button className="accent checklist-save" disabled={!changed||savingKey===item.checklist_key} onClick={()=>onSave(item,draft)}>{savingKey===item.checklist_key?'Saving…':'Save update'}</button>}
          </div>
        </article>;
      })}</div>
    </section>)}
  </section>;
}

function ProductSetup({request, setError}) {
  const [items, setItems] = useState([]);
  const [selected, setSelected] = useState(null);
  const [form, setForm] = useState(null);
  const [newProduct, setNewProduct] = useState({product_code:'',sub_product_code:''});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  async function reload(selectId) {
    setLoading(true);
    try {
      const result=await request('/product-versions');
      setItems(result.items||[]);
      const current=(result.items||[]).find(item=>item.id===(selectId||selected?.id));
      if(current) choose(current);
      else if(!selected&&result.items?.length) choose(result.items[0]);
    } catch(failure) {setError(failure.message);} finally {setLoading(false);}
  }
  function choose(item) {
    setSelected(item);
    const config=item.configuration||{};
    setForm({min_amount:config.min_amount??'',max_amount:config.max_amount??'',min_tenure_months:config.min_tenure_months??'',max_tenure_months:config.max_tenure_months??'',min_rate_pa:config.min_rate_pa??'',max_rate_pa:config.max_rate_pa??'',charges_policy_keys:(config.charges_policy_keys||[]).join(', '),
      required_sections:(config.required_sections||[]).join(', '),required_documents:(config.required_documents||[]).join(', '),
      fields_json:JSON.stringify(config.fields||[],null,2),policy_limits_pending:config.policy_limits_pending!==false,
      workflow_requirements_pending_business_approval:config.workflow_requirements_pending_business_approval!==false});
  }
  useEffect(()=>{reload();},[]);
  function configuration() {
    let fields;
    try {fields=JSON.parse(form.fields_json||'[]');} catch {throw new Error('Product fields JSON is invalid.');}
    return {...(selected.configuration||{}),min_amount:form.min_amount===''?null:Number(form.min_amount),
      max_amount:form.max_amount===''?null:Number(form.max_amount),min_tenure_months:form.min_tenure_months===''?null:Number(form.min_tenure_months),max_tenure_months:form.max_tenure_months===''?null:Number(form.max_tenure_months),min_rate_pa:form.min_rate_pa===''?null:Number(form.min_rate_pa),max_rate_pa:form.max_rate_pa===''?null:Number(form.max_rate_pa),charges_policy_keys:form.charges_policy_keys.split(',').map(x=>x.trim()).filter(Boolean),
      required_sections:form.required_sections.split(',').map(x=>x.trim()).filter(Boolean),
      required_documents:form.required_documents.split(',').map(x=>x.trim()).filter(Boolean),fields,
      policy_limits_pending:form.policy_limits_pending,
      workflow_requirements_pending_business_approval:form.workflow_requirements_pending_business_approval};
  }
  async function saveDraft(event) {
    event.preventDefault();setBusy(true);setError('');
    try {const result=await request('/product-versions/'+selected.id,{configuration:configuration()},'PUT');await reload(result.id);}
    catch(failure){setError(failure.message);}finally{setBusy(false);}
  }
  async function cloneDraft() {
    setBusy(true);setError('');
    try {const item=await request('/product-versions/'+selected.id+'/draft',{},'POST');await reload(item.id);}
    catch(failure){setError(failure.message);}finally{setBusy(false);}
  }
  async function addProduct(event) {
    event.preventDefault();setBusy(true);setError('');
    try {const item=await request('/product-versions',{...newProduct,configuration:{fields:[],required_sections:[],required_documents:[],policy_limits_pending:true,workflow_requirements_pending_business_approval:true}});setNewProduct({product_code:'',sub_product_code:''});await reload(item.id);}
    catch(failure){setError(failure.message);}finally{setBusy(false);}
  }
  async function publish() {
    setBusy(true);setError('');
    try {await request('/product-versions/'+selected.id+'/publish',{},'POST');await reload(selected.id);}
    catch(failure){setError(failure.message);}finally{setBusy(false);}
  }
  return <section className="product-setup-page">
    <div className="page-heading"><div><span className="eyebrow">SUPER ADMIN · LOS CATALOG</span><h1>Product setup</h1><p>Configure product policy and form rules. Publishing creates the version used for new applications.</p></div></div>
    <section className="panel product-setup-add"><h2>Add product / sub-product</h2><form className="product-add-form" onSubmit={addProduct}>
      <label>Product code<input required pattern="[A-Z][A-Z0-9_]*" value={newProduct.product_code} onChange={e=>setNewProduct({...newProduct,product_code:e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g,'')})} placeholder="E.G. LAP" /></label>
      <label>Sub-product code<input required pattern="[A-Z][A-Z0-9_]*" value={newProduct.sub_product_code} onChange={e=>setNewProduct({...newProduct,sub_product_code:e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g,'')})} placeholder="E.G. STANDARD" /></label>
      <button className="accent" disabled={busy}>Create draft</button>
    </form></section>
    <div className="product-setup-layout"><nav className="panel product-version-list" aria-label="Product versions">{loading?<p className="empty">Loading products…</p>:items.map(item=><button type="button" key={item.id} className={selected?.id===item.id?'selected':''} onClick={()=>choose(item)}><strong>{item.product_code} / {item.sub_product_code}</strong><span>Version {item.version} · {item.published_at?'Published':'Draft'}</span></button>)}</nav>
      {selected&&form&&<form className="panel product-policy-form" onSubmit={saveDraft}>
        <div className="section-title"><div><span className="eyebrow">{selected.product_code} / {selected.sub_product_code}</span><h2>Version {selected.version} policy and workflow</h2></div><span className={`status-pill ${selected.published_at?'':'status-draft'}`}>{selected.published_at?'Published':'Draft'}</span></div>
        <p className="integration-note">Use business-approved numbers only. Draft versions do not appear in new application intake until published.</p>
        <div className="form-grid product-limit-grid">
          <label>Minimum amount (₹)<input type="number" min="0.01" step="0.01" disabled={Boolean(selected.published_at)} value={form.min_amount} onChange={e=>setForm({...form,min_amount:e.target.value})} /></label>
          <label>Maximum amount (₹)<input type="number" min="0.01" step="0.01" disabled={Boolean(selected.published_at)} value={form.max_amount} onChange={e=>setForm({...form,max_amount:e.target.value})} /></label>
          <label>Minimum tenure (months)<input type="number" min="1" step="1" disabled={Boolean(selected.published_at)} value={form.min_tenure_months} onChange={e=>setForm({...form,min_tenure_months:e.target.value})} /></label>
          <label>Maximum tenure (months)<input type="number" min="1" step="1" disabled={Boolean(selected.published_at)} value={form.max_tenure_months} onChange={e=>setForm({...form,max_tenure_months:e.target.value})} /></label>
          <label>Minimum rate (% p.a.)<input type="number" min="0" step="0.01" disabled={Boolean(selected.published_at)} value={form.min_rate_pa} onChange={e=>setForm({...form,min_rate_pa:e.target.value})} /></label>
          <label>Maximum rate (% p.a.)<input type="number" min="0" step="0.01" disabled={Boolean(selected.published_at)} value={form.max_rate_pa} onChange={e=>setForm({...form,max_rate_pa:e.target.value})} /></label>
          <label>Required sections<input disabled={Boolean(selected.published_at)} value={form.required_sections} onChange={e=>setForm({...form,required_sections:e.target.value})} placeholder="borrower, loan_details" /></label>
          <label>Charge policy keys<input disabled={Boolean(selected.published_at)} value={form.charges_policy_keys} onChange={e=>setForm({...form,charges_policy_keys:e.target.value})} placeholder="processing_fee, documentation_charge" /></label>
          <label className="field-wide">Required document categories<input disabled={Boolean(selected.published_at)} value={form.required_documents} onChange={e=>setForm({...form,required_documents:e.target.value})} placeholder="borrower_identity, borrower_pan" /></label>
          <label className="field-wide">Dynamic form fields · JSON<textarea className="product-fields-json" spellCheck="false" disabled={Boolean(selected.published_at)} value={form.fields_json} onChange={e=>setForm({...form,fields_json:e.target.value})} /><small>Example: <code>{'[{"key":"property_type","label":"Property type","type":"select","options":["House","Shop"],"required":true}]'}</code></small></label>
        </div>
        {!selected.published_at&&<><label className="check-row"><input type="checkbox" checked={!form.policy_limits_pending} onChange={e=>setForm({...form,policy_limits_pending:!e.target.checked})} /> Business has approved these eligibility and pricing limits</label>
          <label className="check-row"><input type="checkbox" checked={!form.workflow_requirements_pending_business_approval} onChange={e=>setForm({...form,workflow_requirements_pending_business_approval:!e.target.checked})} /> Business has approved required sections and documents</label>
          <div className="button-row"><button className="accent" disabled={busy}>{busy?'Saving…':'Save draft'}</button><button type="button" className="secondary" disabled={busy} onClick={publish}>Publish approved version</button></div></>}
        {selected.published_at&&<button type="button" className="accent" disabled={busy} onClick={cloneDraft}>Create next draft version</button>}
      </form>}
    </div>
  </section>;
}

function WorkflowMaster({request,data,onSaved,setError,session}) {
  const [draft,setDraft]=useState(data?.configuration||null);
  const [selectedStage,setSelectedStage]=useState('Pre-Ops');
  const [selectedWorkflowProduct,setSelectedWorkflowProduct]=useState('');
  const [newMenuLabel,setNewMenuLabel]=useState('');
  const [submenuDrafts,setSubmenuDrafts]=useState({});
  const [saving,setSaving]=useState(false);
  useEffect(()=>{if(data?.configuration)setDraft(data.configuration);},[data?.configuration]);
  const productCodes=Object.keys(draft?.products||{}).sort();
  useEffect(()=>{if(productCodes.length&&!productCodes.includes(selectedWorkflowProduct))setSelectedWorkflowProduct(productCodes[0]);},[productCodes.join('|'),selectedWorkflowProduct]);
  const stages=(Array.isArray(draft?.stages)?draft.stages:[])
    .filter(item=>item&&typeof item==='object')
    .map((item,index)=>({
      ...item,
      sort_order:Number(item.sort_order)||index+1,
      menus:Array.isArray(item.menus)?item.menus:[],
      sub_stages:Array.isArray(item.sub_stages)?item.sub_stages:(Array.isArray(item.steps)?item.steps.map(step=>typeof step==='string'?step:step?.label).filter(Boolean):[]),
      outcome_substages:item.outcome_substages&&typeof item.outcome_substages==='object'?item.outcome_substages:{}
    }))
    .sort((a,b)=>a.sort_order-b.sort_order);
  const current=stages.find(item=>item.code===selectedStage)||stages[0];
  const catalog=[...(data?.menu_catalog||[]),...(draft?.custom_menus||[]).filter(item=>!(data?.menu_catalog||[]).some(entry=>entry.code===item.code)).map(item=>({...item,screen_key:'Custom',custom:true}))];
  const assigned=current?.menus||[];
  function replaceStage(next) {setDraft(old=>({...old,stages:old.stages.map(item=>item.code===current?.code?next:item)}));}
  function setNegativeListEnabled(enabled) {setDraft(old=>({...old,products:{...(old.products||{}),[selectedWorkflowProduct]:{...(old.products?.[selectedWorkflowProduct]||{}),negative_list_enabled:enabled}}}));}
  function setCreditWorkspaceEnabled(enabled) {setDraft(old=>({...old,products:{...(old.products||{}),[selectedWorkflowProduct]:{...(old.products?.[selectedWorkflowProduct]||{}),credit_workspace:{...(old.products?.[selectedWorkflowProduct]?.credit_workspace||{}),enabled}}}}));}
  function toggleMenu(entry,checked) {
    if(!current)return;
    let menus=assigned;
    const existing=assigned.some(item=>item.code===entry.code);
    if(checked&&existing) menus=assigned.map(item=>item.code===entry.code?{...item,active:true}:item);
    else if(checked) {
      const order=Math.max(0,...menus.map(item=>item.sort_order||0))+1;
      menus=[...menus,{...entry,sort_order:order,active:true,submenus:(entry.submenus||[]).map((child,index)=>({...child,sort_order:index+1,active:true}))}];
    } else menus=menus.filter(item=>item.code!==entry.code);
    replaceStage({...current,menus});
  }
  function updateMenu(code,changes) {replaceStage({...current,menus:assigned.map(item=>item.code===code?{...item,...changes}:item)});}
  function toggleSubmenu(menu,child,checked) {
    const children=menu.submenus||[];
    const next=checked?[...children,{...child,sort_order:Math.max(0,...children.map(item=>item.sort_order||0))+1,active:true}]:children.filter(item=>item.code!==child.code);
    updateMenu(menu.code,{submenus:next});
  }
  function createCustomMenu(event) {
    event.preventDefault();
    const label=newMenuLabel.trim();
    const slug=label.toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'').slice(0,25);
    if(!label||!slug){setError('Enter a menu name using English letters or numbers.');return;}
    const code='custom_'+slug;
    if([...(draft.custom_menus||[])].some(item=>item.code===code)){setError('A menu with this name already exists.');return;}
    const entry={code,label,screen_key:'Custom',custom:true};
    const menus=[...assigned,{...entry,sort_order:Math.max(0,...assigned.map(item=>item.sort_order||0))+1,active:true,submenus:[]}];
    setDraft(old=>({...old,custom_menus:[...(old.custom_menus||[]),{code,label}],stages:old.stages.map(item=>item.code===current?.code?{...item,menus}:item)}));
    setNewMenuLabel('');
  }
  function addCustomSubmenu(menu) {
    const label=(submenuDrafts[menu.code]||'').trim();
    const slug=label.toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'').slice(0,15);
    if(!slug){setError('Enter a sub-menu name using English letters or numbers.');return;}
    if((menu.submenus||[]).some(child=>child.code===slug)){setError('This sub-menu already exists in this stage.');return;}
    const children=[...(menu.submenus||[]),{code:slug,label,sort_order:(menu.submenus||[]).length+1,active:true,fields:[]}];
    updateMenu(menu.code,{submenus:children});setSubmenuDrafts({...submenuDrafts,[menu.code]:''});
  }
  function updateCustomSubmenu(menu,code,changes) {
    updateMenu(menu.code,{submenus:(menu.submenus||[]).map(child=>child.code===code?{...child,...changes}:child)});
  }
  function addCustomField(menu,submenu) {
    const label=window.prompt('New field label');if(!label?.trim())return;
    const slug=label.toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'').slice(0,40);
    if(!slug||(submenu.fields||[]).some(field=>field.key===slug)){setError('Enter a unique field label.');return;}
    updateCustomSubmenu(menu,submenu.code,{fields:[...(submenu.fields||[]),{key:slug,label:label.trim(),type:'text',required:false}]});
  }
  async function save(event) {
    event.preventDefault();setSaving(true);setError('');
    try {const result=await request('/workflow-master',{configuration:draft},'PUT');onSaved({...data,pending_versions:[...(data?.pending_versions||[]),result.pending].filter(Boolean)});}
    catch(failure){setError(failure.message);}finally{setSaving(false);}
  }
  async function decideWorkflowVersion(version, action) {
    setSaving(true);setError('');
    try {await request(`/workflow-master/versions/${version.id}/${action}`,{remarks:`${action==='approve'?'Approved':'Rejected'} workflow revision ${version.revision}`},'POST');onSaved(await request('/workflow-master'));}
    catch(failure){setError(failure.message);}finally{setSaving(false);}
  }
  if(!draft)return <section className="panel workflow-master-empty"><h2>Workflow master unavailable</h2><p>Apply the LOS database migration, then reload this page.</p></section>;
  return <section className="workflow-master-page">
    <div className="page-heading"><div><span className="eyebrow">SUPER ADMIN · LOS WORKFLOW</span><h1>Workflow master</h1><p>Assign menus and sub-menus to every stage. These saved assignments control the application navigation.</p></div><span className="checklist-permission">Revision {data?.revision||1}</span></div>
    <form onSubmit={save}>
      <section className="panel workflow-product-screening"><div><span className="eyebrow">PRODUCT CONFIGURATION</span><h2>Credit workspace and screening</h2><p>Changes are saved as a pending workflow revision. A different Super Admin must approve them before they take effect. Negative-list setting applies to new screening runs.</p>{(data?.pending_versions||[]).length>0&&<span className="status-pill">Pending approval · not active</span>}</div>
        <label>Product<select aria-label="Workflow product" value={selectedWorkflowProduct} onChange={event=>setSelectedWorkflowProduct(event.target.value)}>{productCodes.map(code=><option key={code} value={code}>{code}</option>)}</select></label>
        {selectedWorkflowProduct&&<label className="check-row"><input type="checkbox" checked={(draft?.products?.[selectedWorkflowProduct]?.negative_list_enabled??true)===true} onChange={event=>setNegativeListEnabled(event.target.checked)} /> Negative-list check enabled</label>}
        {selectedWorkflowProduct&&<label className="check-row"><input type="checkbox" checked={draft?.products?.[selectedWorkflowProduct]?.credit_workspace?.enabled===true} onChange={event=>setCreditWorkspaceEnabled(event.target.checked)} /> Credit workspace enabled for this product</label>}
      </section>
      {(data?.pending_versions||[]).length>0&&<section className="panel workflow-pending-approval"><h2>Workflow changes awaiting approval</h2>{data.pending_versions.map(version=><article key={version.id}><span>Revision {version.revision} · Maker {version.maker_id}</span>{session?.employee_id!==version.maker_id&&<button type="button" className="accent" disabled={saving} onClick={()=>decideWorkflowVersion(version,'approve')}>Approve</button>}<button type="button" className="secondary" disabled={saving||session?.employee_id===version.maker_id} onClick={()=>decideWorkflowVersion(version,'reject')}>Reject</button></article>)}</section>}
      <div className="panel workflow-master-stage-list" role="tablist" aria-label="Workflow stages">
        {stages.map(item=><button type="button" role="tab" aria-selected={(current?.code||selectedStage)===item.code} className={(current?.code||selectedStage)===item.code?'selected':''} key={item.code} onClick={()=>setSelectedStage(item.code)}><span>{item.label||item.code}</span><small>{(item.menus||[]).filter(menu=>menu?.active).length} menus</small></button>)}
      </div>
      {current&&<section className="panel workflow-master-editor">
        <div className="section-title"><div><span className="eyebrow">MAIN STAGE · {current.code}</span><h2>{current.label} menu assignment</h2></div><span className="status-pill">{current.sub_stages.length} workflow steps</span></div>
        <label className="workflow-stage-label">Stage display name<input maxLength="80" value={current.label} onChange={event=>replaceStage({...current,label:event.target.value})} /></label>
        <div className="workflow-stage-steps"><strong>Workflow sub-stages</strong><label>Sub-stages · one per line<textarea rows="5" maxLength="2000" value={current.sub_stages.join('\n')} onChange={event=>replaceStage({...current,sub_stages:event.target.value.split('\n').map(value=>value.trim()).filter(Boolean)})} placeholder="KYC Verification&#10;Document Scrutiny&#10;Query Clearance" /></label><label>New application / incoming stage starts at<select value={current.entry_substage} onChange={event=>replaceStage({...current,entry_substage:event.target.value})}>{current.sub_stages.map(label=><option key={label} value={label}>{label}</option>)}</select></label>
          {Object.entries(current.outcome_substages||{}).map(([outcome,value])=><label key={outcome}>{({declined:'Declined decision',rework:'Rework destination',completed:'Completed outcome'}[outcome]||outcome)}<select value={value} onChange={event=>replaceStage({...current,outcome_substages:{...current.outcome_substages,[outcome]:event.target.value}})}>{current.sub_stages.map(label=><option key={label} value={label}>{label}</option>)}</select></label>)}
          <small>Sub-stage order and names drive the ribbon sub-menu, application register filters, uploads, and configured workflow transitions. Existing applications cannot be stranded by removing a sub-stage they use.</small></div>
        <h3>Assign main menus</h3>
        <div className="workflow-create-menu"><label>Create custom main menu<input maxLength="80" value={newMenuLabel} onChange={event=>setNewMenuLabel(event.target.value)} placeholder="Example: Property Valuation" /></label><button type="button" className="secondary" onClick={cr…20681 tokens truncated… payload = Object.fromEntries(new FormData(event.currentTarget));
            setBusy(true); setError('');
            try { await request(base + '/cases/' + encodeURIComponent(number) + '/sanction-decision', payload); await load(); }
            catch (failure) {setError(failure.message);}
            finally {setBusy(false);}
          }}>
            <h2>Sanction decision</h2>
            <label>Decision<select id="approval-decision" name="decision"><option value="APPROVE">Approve</option><option value="DECLINE">Decline</option></select></label>
            <div className="form-grid">
              <label>Sanctioned amount<input name="sanctioned_amount" type="number" min="1" step="0.01" /></label>
              <label>Annual interest rate (%)<input name="annual_interest_rate" type="number" min="0.0001" max="100" step="0.0001" /></label>
              <label>Tenure (months)<input name="tenure_months" type="number" min="1" max="600" /></label>
            </div>
            <label>Decision remarks<textarea name="remarks" maxLength={500} required /></label>
            <button className="accent" disabled={busy}>Save decision</button>
          </form>}
        {review && isCurrentSubstage && session?.review_roles?.some(([id,role]) => id === branch && role === review[0]) &&
          <form className="panel entry" onSubmit={async event => {
            event.preventDefault();
            const payload = Object.fromEntries(new FormData(event.currentTarget));
            setBusy(true); setError('');
            try {
              await request(base + '/cases/' + encodeURIComponent(number) + '/reviews/' + review[1], payload);
              inspectStage(''); await load();
            } catch (failure) {setError(failure.message);}
            finally {setBusy(false);}
          }}>
            <label>Review remarks<textarea name="remarks" maxLength={500} required /></label>
            <button className="accent" disabled={busy}>{review[2]}</button>
          </form>}
        {isCurrentSubstage && detail.stage === 'Post-Ops' && session?.stage_roles?.some(([id,role]) => id === branch && role === 'POSTOPS') && <form className="panel entry" onSubmit={event=>{event.preventDefault();const values=Object.fromEntries(new FormData(event.currentTarget));values.confirmed=values.confirmed==='on';workflowAction('postops_complete', values);}}>
          <h2>Post-Ops clearance</h2><p className="muted-copy">Agreement, KFS and consent evidence must be uploaded and verified. Confirm eSign or attach approved manual signing proof.</p>
          <label>Clearance remarks<textarea name="remarks" minLength="2" maxLength="500" required /></label>
          <label className="check-row"><input type="checkbox" name="confirmed" required /> Customer eSign / approved manual signing evidence verified</label>
          <button className="accent" disabled={busy}>Complete Post-Ops</button>
        </form>}
        {isCurrentSubstage && detail.stage === 'Disbursal' && detail.status === 'Ready for Disbursement' && session?.stage_roles?.some(([id,role]) => id === branch && role === 'DISBURSEMENT') && <form className="panel entry" onSubmit={event=>{event.preventDefault();workflowAction('disburse',Object.fromEntries(new FormData(event.currentTarget)));}}>
          <h2>Disbursement request and payout</h2><div className="form-grid"><label>Net payout amount (₹)<input id="payout-amount" name="amount" type="number" min="0.01" max={detail.fee_breakup?.net_disbursal} step="0.01" defaultValue={detail.fee_breakup?.net_disbursal||''} readOnly required /></label><label>Bank transaction reference<input id="payout-reference" name="reference" maxLength="100" required /></label></div>
          <label>Disbursement remarks<textarea name="remarks" minLength="2" maxLength="500" required /></label><button className="accent" disabled={busy}>Submit payout for approval</button>
        </form>}
        {isCurrentSubstage && detail.stage === 'QC' && detail.status === 'Pending QC' && session?.stage_roles?.some(([id,role]) => id === branch && role === 'QC') && <div className="panel entry"><h2>Quality check</h2><div className="form-grid"><label>QC remarks<textarea id="qc-remarks" minLength="2" maxLength="500" defaultValue="" /></label><label>Failed Post-Ops step<select id="qc-failed-step" defaultValue={(productWorkflow.stages?.find(stage=>stage.code==='Post-Ops')?.steps||[])[0]?.label||''}>{(productWorkflow.stages?.find(stage=>stage.code==='Post-Ops')?.steps||[]).map(step=><option key={step.code} value={step.label}>{step.label}</option>)}</select></label></div><div className="button-row"><button className="accent" disabled={busy} onClick={()=>workflowAction('qc_complete',{remarks:document.getElementById('qc-remarks')?.value||''})}>Pass QC · Continue to Disbursal</button><button className="secondary" disabled={busy} onClick={()=>workflowAction('qc_rework',{remarks:document.getElementById('qc-remarks')?.value||'',failed_postops_step:document.getElementById('qc-failed-step')?.value||''})}>Return failed Post-Ops step for rework</button></div></div>}
        </>)}
        {detailTab === 'History' && <section className="panel register">
          <div className="register-head"><h2>Application history</h2></div>
          {history.length ? <div className="table-scroll"><table>
            <thead><tr><th>From stage / sub-stage</th><th>To stage / sub-stage</th><th>Status</th><th>Remarks</th><th>Employee ID</th><th>Time in stage</th></tr></thead>
            <tbody>{history.map(item => <tr key={item.id}><td>{item.from_stage}{item.from_sub_stage?` · ${item.from_sub_stage}`:''}<small>{item.from_status||''}</small></td><td>{item.to_stage}{item.to_sub_stage?` · ${item.to_sub_stage}`:''}<small>{item.to_status||''}</small></td><td>{item.from_status||'—'} → {item.to_status||'—'}</td><td>{item.remarks || '—'}</td><td>{item.actor_id}</td><td>{item.elapsed_seconds} s</td></tr>)}</tbody>
          </table></div> : <p className="empty">No stage movements recorded yet.</p>}
        </section>}
        {detailTabSection && (() => {
          const [code, fields] = sectionDefinitions[detailTabSection];
          const saved = sections[code]?.payload || {};
          const sectionAccess = applicationSectionEditAccess(code, detail, session?.role_codes || []);
          return <section className="panel entry">
            <div className="section-title"><div><span className="eyebrow">APPLICATION DETAILS</span><h2>{detailTabSection}</h2></div><span className="status-pill">{sections[code]?.completion_status || 'Not entered'}</span></div>
            {(detailTab === 'Bureau' || detailTab === 'Bank summary') && <p className="integration-note">{detailTab === 'Bureau' ? 'CIBIL provider API is not connected yet. Values below are manual underwriting notes and are not a bureau response.' : 'Bank statement analysis API is not connected yet. Values below are manual underwriting notes and are not an automated account summary.'}</p>}
            {detailTab==='Borrower' && <p className="muted-copy">{detail.customer_name} · {detail.customer_mobile || 'Mobile not recorded'} · {detail.customer_email || 'Email not recorded'}</p>}
            {!sectionAccess.editable && <p className="integration-note" role="status">{sectionAccess.reason}</p>}
            <form className={`form-grid section-fields ${detailTab==='PSR'?'psr-fields':''}`} noValidate={code==='bureau'} onSubmit={event=>saveSection(event,code)}>
              {fields.map(([key,label,type,choices])=>{
                const initial = code==='product_details' ? detail.product_fields?.[key] : key==='full_name'&&code==='borrower' ? detail.customer_name : key==='mobile'&&code==='borrower' ? detail.customer_mobile : key==='email'&&code==='borrower' ? detail.customer_email : key==='customer_type'&&code==='borrower' ? detail.customer_type : key==='requested_amount' ? detail.requested_amount : key==='tenure_months' ? detail.tenure_months : '';
                const value = sectionDraft[key] ?? saved[key] ?? initial ?? '';
                const bureauBounds=code==='bureau'?({score:{min:300,max:900,step:1},active_loans:{min:0,max:50,step:1},overdue_amount:{min:0,step:'0.01'},report_date:{max:new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,10)}}[key]||{}):{};
                const clearError=()=>setFieldErrors(current=>{const next={...current};delete next[key];return next;});
                const changeValue=next=>{setSectionDraft({...sectionDraft,[key]:next});clearError();};
                return <label className={type==='textarea'?'field-wide':''} key={key}>{label}{type==='textarea' ? <textarea id={'field-'+key} name={key} value={value} disabled={!sectionAccess.editable} minLength={code==='bureau'&&key==='analyst_notes'?10:undefined} aria-invalid={Boolean(fieldErrors[key])} onChange={event=>changeValue(event.target.value)} /> : type==='select' ? <select id={'field-'+key} name={key} value={value} disabled={!sectionAccess.editable} aria-invalid={Boolean(fieldErrors[key])} onChange={event=>changeValue(event.target.value)}><option value="">Choose</option>{choices.map(choice=><option key={choice}>{choice}</option>)}</select> : <input id={'field-'+key} name={key} type={type} value={value} disabled={!sectionAccess.editable} {...(type==='number'?{step:'any'}:{})} {...bureauBounds} aria-invalid={Boolean(fieldErrors[key])} onChange={event=>changeValue(event.target.value)} />}{fieldErrors[key]&&<small className="field-error" role="alert">{fieldErrors[key]}</small>}</label>;
              })}
              <div className="form-actions"><button type="submit" value="DRAFT" disabled={busy||!sectionAccess.editable}>Save draft</button><button className="accent" type="submit" value="COMPLETE" disabled={busy||!sectionAccess.editable}>Complete {detailTabSection}</button></div>
            </form>
          </section>;
        })()}
        {detailTab === 'Custom' && selectedDetailMenu && activeCustomSubmenu && (()=>{
          const code=`custom_${selectedDetailMenu.code.slice(7)}_${activeCustomSubmenu.code}`;
          const saved=sections[code]?.payload||{};
          const fields=activeCustomSubmenu.fields||[];
          return <section className="panel entry"><div className="section-title"><div><span className="eyebrow">{stageLabels[viewedStage]||viewedStage} · CUSTOM WORKFLOW</span><h2>{selectedDetailMenu.label} / {activeCustomSubmenu.label}</h2></div><span className="status-pill">{sections[code]?.completion_status||'Not entered'}</span></div>{viewedStage!==detail.stage&&<p className="integration-note">Read-only view: custom workflow data can be entered in the application’s current stage.</p>}{!fields.length&&<p className="muted-copy">No fields configured. Super Admin can add fields in Workflow master.</p>}<form className="form-grid section-fields" onSubmit={event=>saveSection(event,code)}>{fields.map(field=>{const value=sectionDraft[field.key]??saved[field.key]??'';return <label className={field.type==='textarea'?'field-wide':''} key={field.key}>{field.label}{field.type==='textarea'?<textarea name={field.key} required={field.required} disabled={viewedStage!==detail.stage} value={value} onChange={event=>setSectionDraft({...sectionDraft,[field.key]:event.target.value})}/>:<input name={field.key} type={field.type||'text'} required={field.required} disabled={viewedStage!==detail.stage} value={value} onChange={event=>setSectionDraft({...sectionDraft,[field.key]:event.target.value})}/>}</label>})}{fields.length>0&&<button className="accent" disabled={busy||viewedStage!==detail.stage}>Save {activeCustomSubmenu.label}</button>}</form></section>;
        })()}
        {detailTab === 'Financial' && (() => {
          const employmentCode='employment_income';const employmentFields=sectionDefinitions.Financial[1];
          const employmentAccess=applicationSectionEditAccess(employmentCode, detail, session?.role_codes || []);
          const employmentSaved=sections[employmentCode]?.payload||{};const product=detail.product_fields||{};
          const productAlias={employment_since:'employment_start_date',gross_salary:'gross_monthly_salary',net_salary:'net_monthly_salary',salary_bank_name:'salary_account_bank'};
          const loanFields=sectionDefinitions['Loan details'][1];const loanSaved=sections.loan_details?.payload||{};
          const loanAccess=applicationSectionEditAccess('loan_details', detail, session?.role_codes || []);
          return <>
            <section className="panel entry">
              <div className="section-title"><div><span className="eyebrow">APPLICATION DETAILS · FINANCIAL</span><h2>Employment &amp; Income</h2></div><span className="status-pill">{sections[employmentCode]?.completion_status||'Not entered'}</span></div>
              <p className="muted-copy">Enter the borrower’s employer and income details here. “Employer name” is employment information; it is separate from the sourcing SM / BM shown in the case header.</p>
              {!employmentAccess.editable && <p className="integration-note" role="status">{employmentAccess.reason}</p>}
              <form className="form-grid section-fields" noValidate onSubmit={event=>saveSection(event,employmentCode)}>
                {employmentFields.map(([key,label,type,choices])=>{
                  const initial=employmentSaved[key]??product[productAlias[key]||key]??(key==='employment_type'&&product.employment_type?'Salaried':'');
                  const value=sectionDraft[key]??initial??'';const fieldId='field-'+key;const fieldError=fieldErrors[key];
                  const mandatory=REQUIRED_EMPLOYMENT_FIELDS.includes(key);
                  const clearFieldError=()=>setFieldErrors(current=>{const next={...current};delete next[key];return next;});
                  return <label className={fieldError?'field-has-error':''} key={key} htmlFor={fieldId}>{label}{type==='select'?<select id={fieldId} name={key} required={mandatory} disabled={!employmentAccess.editable} aria-invalid={Boolean(fieldError)} aria-describedby={fieldError?`${fieldId}-error`:undefined} value={value} onChange={event=>{setSectionDraft({...sectionDraft,[key]:event.target.value});clearFieldError();}}><option value="">Choose</option>{(choices||[]).map(choice=><option key={choice} value={choice}>{choice}</option>)}</select>:<input id={fieldId} name={key} type={type} required={mandatory} disabled={!employmentAccess.editable} aria-invalid={Boolean(fieldError)} aria-describedby={fieldError?`${fieldId}-error`:undefined} min={type==='number'?'0':undefined} step={type==='number'?'any':undefined} value={value} onChange={event=>{setSectionDraft({...sectionDraft,[key]:event.target.value});clearFieldError();}}/>}{fieldError&&<small id={`${fieldId}-error`} className="field-error" role="alert">{fieldError}</small>}</label>;
                })}
                <div className="form-actions"><button type="submit" value="DRAFT" disabled={busy||!employmentAccess.editable}>Save draft</button><button className="accent" type="submit" value="COMPLETE" disabled={busy||!employmentAccess.editable}>Complete Employment &amp; Income</button></div>
              </form>
            </section>
            <section className="panel entry">
              <div className="section-title"><div><span className="eyebrow">APPLICATION DETAILS · FINANCIAL</span><h2>Loan details</h2></div><span className="status-pill">{sections.loan_details?.completion_status||'Not entered'}</span></div>
              {!loanAccess.editable && <p className="integration-note" role="status">{loanAccess.reason}</p>}
              <form className="form-grid section-fields" onSubmit={event=>saveSection(event,'loan_details')}>
                {loanFields.map(([key,label,type,choices])=>{const value=sectionDraft[key]??loanSaved[key]??(key==='requested_amount'?detail.requested_amount:key==='tenure_months'?detail.tenure_months:'');return <label key={key}>{label}{type==='select'?<select name={key} value={value} disabled={!loanAccess.editable} onChange={event=>setSectionDraft({...sectionDraft,[key]:event.target.value})}><option value="">Choose</option>{choices.map(choice=><option key={choice}>{choice}</option>)}</select>:<input name={key} type={type} disabled={!loanAccess.editable} min={type==='number'?'0':undefined} step={type==='number'?'any':undefined} value={value} onChange={event=>setSectionDraft({...sectionDraft,[key]:event.target.value})}/>}</label>})}
                <div className="form-actions"><button type="submit" value="DRAFT" disabled={busy||!loanAccess.editable}>Save draft</button><button className="accent" type="submit" value="COMPLETE" disabled={busy||!loanAccess.editable}>Complete Loan details</button></div>
              </form>
            </section>
          </>;
        })()}
        {detailTab === 'Query' && <section className="panel entry"><div className="section-title"><div><span className="eyebrow">APPLICATION CLARIFICATIONS</span><h2>Internal queries</h2></div></div>
          <form className="form-grid" onSubmit={async event=>{event.preventDefault();const form=event.currentTarget;const raw=Object.fromEntries(new FormData(form));const payload={...raw,linked_document_id:raw.linked_document_id?Number(raw.linked_document_id):null,due_at:raw.due_at?new Date(raw.due_at).toISOString():null,linked_field:raw.linked_field||null};setBusy(true);setError('');try{await request(base+'/cases/'+encodeURIComponent(number)+'/queries',payload);form.reset();await load();}catch(failure){setError(failure.message);}finally{setBusy(false);}}}>
            <label>Subject<input name="subject" minLength="2" maxLength="160" required /></label><label>Assign to role<select name="assigned_role"><option>SM</option><option>BM</option><option>PREOPS</option><option>CREDIT</option><option>PRESANCTION</option><option>SANCTION</option><option>POSTOPS</option><option>DISBURSEMENT</option><option>QC</option></select></label><label>Linked field<input name="linked_field" placeholder="field-employer_name" /></label><label>Linked document<select name="linked_document_id"><option value="">None</option>{documents.map(file=><option key={file.id} value={file.id}>{file.category} · {file.file_name}</option>)}</select></label><label>Due date<input name="due_at" type="datetime-local" required /></label><label className="field-wide">Query<textarea name="query_text" minLength="2" maxLength="2000" required /></label><button className="accent" disabled={busy}>Raise query</button>
          </form><div className="table-scroll"><table><thead><tr><th>Subject</th><th>Linked item</th><th>Assigned role</th><th>Due</th><th>Status</th><th>Response</th><th>Action</th></tr></thead><tbody>{queries.map(item=><tr key={item.id}><td>{item.subject}</td><td>{item.linked_field||item.linked_document_id||'—'}</td><td>{item.assigned_role}</td><td>{formatDate(item.due_at)}</td><td>{item.status}</td><td>{item.response_text||'—'}</td><td>{['OPEN','REOPENED'].includes(item.status)&&session?.entry_branches?.includes(branch)&&<button type="button" onClick={async()=>{const response_text=window.prompt('Enter query response');if(!response_text)return;try{await request(base+'/cases/'+encodeURIComponent(number)+'/queries/'+item.id+'/respond',{response_text});await load();}catch(failure){setError(failure.message);}}}>Respond</button>}{item.status==='RESPONDED'&&session?.preops_branches?.includes(branch)&&<button type="button" onClick={async()=>{try{await request(base+'/cases/'+encodeURIComponent(number)+'/queries/'+item.id+'/clear',{});await load();}catch(failure){setError(failure.message);}}}>Clear</button>}{['RESPONDED','CLEARED'].includes(item.status)&&session?.preops_branches?.includes(branch)&&<button type="button" onClick={async()=>{try{await request(base+'/cases/'+encodeURIComponent(number)+'/queries/'+item.id+'/reopen',{});await load();}catch(failure){setError(failure.message);}}}>Reopen</button>}</td></tr>)}</tbody></table></div>
        </section>}
        {detailTab === 'Rejected Docs' && <section className="panel register"><div className="section-title"><div><span className="eyebrow">DOCUMENT REVIEW</span><h2>Rejected documents</h2></div></div><div className="table-scroll"><table><thead><tr><th>File</th><th>Stage / sub-stage</th><th>Category</th><th>Reviewer note</th><th>Updated</th></tr></thead><tbody>{documents.filter(file=>file.review_status==='REJECTED').map(file=><tr key={file.id}><td>{file.file_name}</td><td>{file.stage} / {file.sub_stage}</td><td>{file.category}</td><td>{file.review_remarks||'Please upload a replacement.'}</td><td>{formatDate(file.reviewed_at)}</td></tr>)}</tbody></table></div>{!documents.some(file=>file.review_status==='REJECTED')&&<p className="empty">No rejected documents for this application.</p>}</section>}
        {detailTab === 'TAT' && <section className="panel register"><div className="section-title"><div><span className="eyebrow">TURNAROUND TIME</span><h2>Stage movement and TAT</h2></div></div><div className="table-scroll"><table><thead><tr><th>From stage</th><th>To stage</th><th>Elapsed</th><th>Actor ID</th><th>Remarks</th><th>Moved at</th></tr></thead><tbody>{history.map(item=><tr key={item.id}><td>{item.from_stage}</td><td>{item.to_stage}</td><td>{Math.floor(item.elapsed_seconds/86400)}d {Math.floor(item.elapsed_seconds%86400/3600)}h {Math.floor(item.elapsed_seconds%3600/60)}m</td><td>{item.actor_id}</td><td>{item.remarks||'—'}</td><td>{formatDate(item.created_at)}</td></tr>)}</tbody></table></div>{!history.length&&<p className="empty">TAT starts when the application moves from its current draft.</p>}</section>}
        {detailTab === 'PSR' && psrSubTab === 'log' && <section className="panel register"><div className="section-title"><div><span className="eyebrow">PSR VISIT HISTORY</span><h2>PSR log</h2></div></div><div className="table-scroll"><table><thead><tr><th>Sub-stage</th><th>File</th><th>Category</th><th>Uploaded at</th><th>Review status</th><th>Remarks</th></tr></thead><tbody>{documents.filter(file=>file.stage==='PSR').map(file=><tr key={file.id}><td>{file.sub_stage}</td><td>{file.file_name}</td><td>{file.category}</td><td>{formatDate(file.uploaded_at)}</td><td>{file.review_status}</td><td>{file.review_remarks||'—'}</td></tr>)}</tbody></table></div>{!documents.some(file=>file.stage==='PSR')&&<p className="empty">No PSR photos or documents have been logged yet.</p>}</section>}
        {(detailTab === 'Evidence' || detailTab === 'Documents' || detailTab === 'PSR' && psrSubTab === 'images') && <section className="panel register evidence-panel"><div className="section-title"><div><span className="eyebrow">{detailTab==='Evidence'?'QUERY':'DOCUMENTS & PHOTOS'}</span><h2>{detailTab==='Evidence'?'Query · Application evidence':detailTab==='PSR'?'PSR images':detailTab==='Documents'?'Application documents':'Application evidence'}</h2></div><div className="button-row"><span className="status-pill">{visibleEvidence.length} files</span>{detailTab==='Documents'&&<label className="document-filter">Document filter<select value={documentFilter} onChange={event=>setDocumentFilter(event.target.value)}><option value="ALL">All documents</option><option value="REJECTED">Rejected Docs</option></select></label>}</div></div>
          <form className="form-grid evidence-upload" onSubmit={uploadEvidence}>
            {detailTab==='PSR' ? <><input type="hidden" name="stage" value="PSR" /><input type="hidden" name="sub_stage" value={psrFormTab} /></> : <>
              <label>Workflow stage<select name="stage" value={activeDocumentStage} onChange={event=>{setDocumentStage(event.target.value);setDocumentSubstage('');}}><option>PSR</option>{stages.map(value=><option key={value}>{value}</option>)}<option>Guarantor</option></select></label>
              <label>Sub-stage<select name="sub_stage" value={documentSubstage || (activeDocumentStage===detail.stage?detail.sub_stage:documentSubstages[0])} onChange={event=>setDocumentSubstage(event.target.value)}>{documentSubstages.map(value=><option key={value}>{value}</option>)}</select></label>
            </>}
            <label>Document category<select id="document-category" name="category" defaultValue={documentCategoryDefault} required>
              {!documentCategoryDefault&&<option value="">Choose document category</option>}
              {documentCategoryOptions.some(option=>option.required)&&<optgroup label="Required for this product">{documentCategoryOptions.filter(option=>option.required).map(option=><option key={option.code} value={option.code}>{option.label}</option>)}</optgroup>}
              <optgroup label="Other document categories">{documentCategoryOptions.filter(option=>!option.required).map(option=><option key={option.code} value={option.code}>{option.label}</option>)}</optgroup>
            </select></label>
            <label>Choose image or PDF<input type="file" name="file" accept="application/pdf,image/jpeg,image/png,image/webp" required /></label><button className="accent" disabled={busy}>Upload evidence</button>
          </form>
          {detailTab==='Documents'&&<div className="document-workspace" style={{'--document-list-width':`${documentChecklistWidth}px`}}>
            <div className="document-checklist"><div className="document-checklist-head"><strong>Document checklist</strong><span>{visibleEvidence.length} files</span></div>{visibleEvidence.map(file=>{const url='/api'+base+'/cases/'+encodeURIComponent(number)+'/documents/'+file.id+'/download';const selected=String(previewDocument?.id)===String(file.id);return <article key={file.id} className={`document-checklist-row ${selected?'selected':''}`}>
              <button type="button" className="document-checklist-select" onClick={()=>setSelectedDocumentId(file.id)} title={file.file_name} aria-label={`Preview ${file.file_name}`}><span className="document-checkmark">{file.review_status==='VERIFIED'?'✓':'•'}</span><span className="document-checklist-name">{file.file_name}<small>{file.stage} · {file.sub_stage} · {file.category?.replaceAll('_',' ')}</small></span><span className="document-review-state">{displayName(file.review_status||'PENDING')}</span></button>
              <div className="document-checklist-actions"><a href={url} target="_blank" rel="noopener" aria-label={`Open ${file.file_name} in new tab`}>Open</a>{file.review_status==='PENDING'&&<><button type="button" className="document-verify-action" disabled={busy} onClick={()=>reviewEvidence(file.id,'VERIFIED')}>Verify</button><button type="button" className="document-reject-action" disabled={busy} onClick={()=>reviewEvidence(file.id,'REJECTED')}>Reject</button></>}</div>
            </article>})}{!visibleEvidence.length&&<p className="empty">No documents are available for this application.</p>}</div>
            <button type="button" className="document-splitter" aria-label="Resize document checklist" title="Drag to resize" onPointerDown={event=>event.currentTarget.setPointerCapture(event.pointerId)} onPointerMove={event=>{if(event.buttons!==1)return;const bounds=event.currentTarget.parentElement.getBoundingClientRect();const width=Math.max(260,Math.min(520,event.clientX-bounds.left));setDocumentChecklistWidth(width);try{localStorage.setItem(`ayodhya-document-list-width:${session?.employee_code||'guest'}`,String(width));}catch{}}}/>
            <div className="document-preview" aria-label="Document preview">{previewDocument?(()=>{const url='/api'+base+'/cases/'+encodeURIComponent(number)+'/documents/'+previewDocument.id+'/download';return <>{previewDocument.mime_type?.startsWith('image/')?<img src={url} alt={previewDocument.file_name} />:previewDocument.mime_type==='application/pdf'||previewDocument.file_name?.toLowerCase().endsWith('.pdf')?<iframe src={url} title={`Preview ${previewDocument.file_name}`} />:<div className="document-preview-empty"><strong>{previewDocument.file_name}</strong><p>Preview is unavailable for this file type.</p><a href={url} target="_blank" rel="noopener">Open document</a></div>}</>;})():<div className="document-preview-empty">Select a document to preview it.</div>}</div>
          </div>}
          {detailTab!=='Documents'&&<div className="table-scroll"><table><thead><tr><th>File / preview</th><th>Stage</th><th>Sub-stage</th><th>Category</th><th>Size</th><th>Review</th><th>Actions</th></tr></thead><tbody>{visibleEvidence.map(file=>{const url='/api'+base+'/cases/'+encodeURIComponent(number)+'/documents/'+file.id+'/download';return <tr key={file.id}><td>{file.mime_type?.startsWith('image/')&&<img className="evidence-thumb" src={url} alt={file.category.replaceAll('_',' ')} loading="lazy" />}<span>{file.file_name}</span></td><td>{file.stage}</td><td>{file.sub_stage}</td><td>{file.category}</td><td>{Math.ceil(file.size_bytes/1024)} KB</td><td>{file.review_status}</td><td><a href={url} target="_blank" rel="noopener">Open</a> {file.review_status==='PENDING'&&<><button type="button" onClick={()=>reviewEvidence(file.id,'VERIFIED')}>Verify</button><button type="button" onClick={()=>reviewEvidence(file.id,'REJECTED')}>Reject</button></>}</td></tr>})}</tbody></table></div>}
        </section>}
          </div>
        </div>
        </div>
      </> : <>
        <div className="page-heading"><div><span className="eyebrow">BRANCH {branch} · LOS WORKSPACE</span><h1>{creditAnalystOnly&&page==='dashboard'?'My Credit cases':page === 'register' ? 'Application register' : 'Loan origination'}</h1></div>{!creditAnalystOnly&&(session?.entry_branches?.includes(branch) ?? true) && <button className="accent" onClick={openEntry}><span aria-hidden="true">＋</span> Create application</button>}</div>
        {page === 'dashboard' && (creditAnalystOnly
          ? <div className="reference-dashboard"><CreditMyCases request={request} branch={branch} /></div>
          : <div className="reference-dashboard">
          <section className="dashboard-toolbar" aria-label="Dashboard filters">
            <div className="dashboard-filters">
              <label className="period-filter"><span className="sr-only">Date period</span><select aria-label="Date period" value={period} onChange={event=>{setPeriod(event.target.value);setStage('');}}>{periods.map(value=><option key={value}>{value}</option>)}</select></label>
              <label>Branch<select aria-label="Branch" value={branch} onChange={event=>setBranch(Number(event.target.value))}>{session?.branches.map(id=><option key={id} value={id}>Branch {id}</option>)}</select></label>
              <label>Product<select aria-label="Product" value={productFilter} onChange={event=>{setProductFilter(event.target.value);setStage('');}}><option value="">All Products</option>{[...new Set(dashboardMatchingCases.map(row=>row.product_code))].sort().map(value=><option key={value}>{value}</option>)}</select></label>
              <label>Sub product<select aria-label="Sub product" value={subProductFilter} onChange={event=>{setSubProductFilter(event.target.value);setStage('');}}><option value="">Select Sub Product</option>{[...new Set(dashboardMatchingCases.filter(row=>!productFilter||row.product_code===productFilter).map(row=>row.sub_product_code))].sort().map(value=><option key={value}>{value}</option>)}</select></label>
              <button className="accent" type="button" onClick={()=>setSearch('')}>Go</button>
            </div>
          </section>
          <section className="dashboard-stat-grid" aria-label="Application status metrics">
            {dashboardGroups.map((group,index)=><div className={'dashboard-stat-row row-'+group.length} key={index}>{group.map((card,cardIndex)=><article className="dashboard-stat" key={card.label}>
              <span className="dashboard-stat-icon" aria-hidden="true">{['◉','◌','▣','₹','⌂','▤','✓','↗','⌕','▧','♧','◷','×','◉'][index===0?cardIndex:index===1?4+cardIndex:9+cardIndex]}</span><span className="dashboard-stat-title">{card.label}</span>
              {['Today','This month','Last month'].map(choice=><button type="button" className="dashboard-stat-count" key={choice} onClick={()=>openDashboardMetric(card.label,choice)}><span>{choice==='This month'?'Current Month':choice==='Last month'?'Last Month':'Today'}</span><strong>{dashboardMetric(card.label,choice)}</strong></button>)}
            </article>)}</div>)}
          </section>
          <section className="dashboard-chart-grid" aria-label="Portfolio analytics">
            <article className="dashboard-widget"><h2>♧&nbsp; Current Performance</h2><div className="chart-switch"><button>Graph</button><button>Data</button></div><div className="bar-chart">{stages.slice(0,5).map((label,index)=><div key={label}><span style={{height:(stageCount(label)?Math.max(8,stageCount(label)*24):4)+'px'}}/><small>{label}</small></div>)}</div></article>
            <article className="dashboard-widget"><h2>♧&nbsp; Bureau Cleared</h2><div className="chart-switch"><button>Graph</button><button>Data</button></div><div className="empty-chart"><span>No bureau data available</span></div></article>
            <article className="dashboard-widget"><h2>♧&nbsp; Lending Partners</h2><div className="chart-switch"><button>Graph</button><button>Data</button></div><div className="empty-chart"><span>No partner data available</span></div></article>
          </section>
          <section className="dashboard-wide-widget"><h2>▤&nbsp; Cluster Performance</h2><div className="cluster-toolbar"><span>Branch {branch}</span><span>Current month</span><span>Last month</span></div><div className="cluster-summary"><strong>Branch total</strong><span>{dashboardRows.length} applications</span><span>—</span><span>—</span></div></section>
          <section className="dashboard-lower-grid">
            <article className="dashboard-table-widget"><h2>▤&nbsp; Approval Requests</h2><div className="table-scroll"><table><thead><tr><th>App ID</th><th>Loan Amount</th><th>Requested By</th><th>Requested Date</th><th>Requested To</th><th>Status</th></tr></thead><tbody>{dashboardRows.filter(row=>row.status!=='Draft'&&!row.is_application_stage_lead).slice(0,6).map(row=><tr key={row.id}><td><a href={caseLink(row)} target="_blank" rel="noopener">{row.application_number}</a></td><td>{formatIndianAmount(row.requested_amount)}</td><td>Employee {row.user_id}</td><td>{lastUpdated(row)}</td><td>{row.stage}</td><td>{row.status}</td></tr>)}</tbody></table></div>{!dashboardRows.some(row=>row.status!=='Draft'&&!row.is_application_stage_lead)&&<p className="empty">No approval requests</p>}</article>
            <article className="dashboard-table-widget"><h2>▤&nbsp; Queries</h2><div className="table-scroll"><table><thead><tr><th>Query ID</th><th>Application</th><th>Raised By</th><th>Query</th><th>Raised At</th></tr></thead><tbody><tr><td colSpan="5" className="no-query">No query records available</td></tr></tbody></table></div></article>
          </section>
        </div>)}
        {options && <form className="panel entry" onSubmit={createCase}><div className="register-head"><div><h2>New LOS application</h2><small>Borrower, sourcing and loan request are captured together in this application.</small></div><button type="button" onClick={() => setOptions(null)}>Cancel</button></div>
          <h3>Borrower details</h3><div className="form-grid">
            <label>Full name<input name="borrower_name" minLength="2" maxLength="200" required /></label>
            <label>Mobile number<input name="borrower_mobile" type="tel" maxLength="24" /></label>
            <label>Email address<input name="borrower_email" type="email" maxLength="254" /></label>
            <label>Borrower type<select name="customer_type"><option value="INDIVIDUAL">Individual</option><option value="BUSINESS">Business</option></select></label>
          </div><h3>Loan request</h3><div className="form-grid">
            <label>Product / sub-product<select name="product_version_id" value={selectedProduct} onChange={event=>setSelectedProduct(event.target.value)} required>{options.products.map(item => <option value={item.id} key={item.id}>{item.product_code} / {item.sub_product_code}</option>)}</select></label>
            <label>Amount requested (₹)<input type="number" name="amount" min={productFormConfig.min_amount||1} max={productFormConfig.max_amount} step="0.01" required /></label>
            <label>Tenure (months)<input type="number" name="tenure_months" min="1" max={productFormConfig.max_tenure_months} required /></label>
            <label>Purpose<input name="purpose" maxLength="255" /></label>
            <label>Visit latitude<input type="number" name="latitude" min="-90" max="90" step="0.000001" /></label>
            <label>Visit longitude<input type="number" name="longitude" min="-180" max="180" step="0.000001" /></label>
            {(productFormConfig.fields||[]).map(field=><label key={field.key}>{field.label}{field.type==='select'?<select name={'field:'+field.key}><option value="">Choose</option>{field.options.map(option=><option key={option}>{option}</option>)}</select>:<input name={'field:'+field.key} type={field.type==='number'?'number':'text'} />}</label>)}
          </div>
          <button className="accent" disabled={busy}>{busy ? 'Saving…' : 'Save draft'}</button>
        </form>}
        {page === 'register' && <section id="register" className="panel register">
          <div className="register-head"><div><h2>{registerMetric ? registerMetric + ' applications' : stage ? stage + ' applications' : 'Application register'}</h2><small>{period} · {visible.length} records</small></div><input className="search" type="search" aria-label="Search applications" placeholder="Search applications" value={search} onChange={event => setSearch(event.target.value)} /></div>
          <nav className="register-stage-filters" aria-label="Filter by stage"><button className={!stage?'selected':''} onClick={()=>{setStage('');setRegisterMetric('');setSubStageFilter('');}}>All <small>{dashboardMatchingCases.filter(row=>inPeriod(row,period)).length}</small></button>{stages.map(name=><button key={name} className={stage===name?'selected':''} onClick={()=>{setStage(name);setRegisterMetric('');setSubStageFilter('');}}>{name}<small>{dashboardMatchingCases.filter(row=>inPeriod(row,period)&&row.stage===name).length}</small></button>)}</nav>
          {stage && <nav className="register-substage-filters" aria-label={`${stage} sub-stage filter`}>{(stageSubstages[stage]||[]).map(name=><button key={name} className={subStageFilter===name?'selected':''} onClick={()=>setSubStageFilter(subStageFilter===name?'':name)}>{name}<small>{dashboardMatchingCases.filter(row=>inPeriod(row,period)&&row.stage===stage&&String(row.sub_stage||'').toLowerCase()===name.toLowerCase()).length}</small></button>)}</nav>}
          <div className="table-scroll"><table><thead><tr><th>Application ID</th><th>Loan number</th><th>Customer</th><th>Product</th><th>Stage</th><th>Sub-stage</th><th>Requested amount</th><th>Created</th><th>Status</th></tr></thead><tbody>{visible.map(row => <tr key={row._registerKey||'application-'+row.id}><td>{row.is_application_stage_lead?<a href={leadCaseLink(row)} target="_blank" rel="noopener">{row.application_number} <span aria-hidden="true">↗</span></a>:<a href={caseLink(row)} target="_blank" rel="noopener">{row.application_number} <span aria-hidden="true">↗</span></a>}</td><td>{row.loan_number?`${row.loan_number}${row.loan_number_status==='VOID'?' · VOID':''}`:'—'}</td><td>{row.customer_name||'—'}</td><td>{row.product_code}{row.sub_product_code?' / '+row.sub_product_code:''}</td><td><span className="status-pill">{row.stage}</span></td><td><strong className="substage-cell">{row.sub_stage}</strong></td><td>{formatIndianAmount(row.requested_amount)}</td><td>{lastUpdated(row)}</td><td>{row.status}</td></tr>)}</tbody></table></div>
          {!visible.length && <p className="empty">{search ? 'No matching applications.' : 'No applications in this queue.'}</p>}
        </section>}
      </>}
    </main></div>
  </>;
}

createRoot(document.getElementById('root')).render(<App />);
