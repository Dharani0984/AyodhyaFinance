import {salaryAccountChoice, salaryAccountSaveValue} from './salaryAccount.js';
import StageMovePanel from './StageMovePanel.jsx';
import CaseQueryPopup from './CaseQueryPopup.jsx';
import {queryRoles,queryRoleLabel} from './queryRoles.js';
import CaseHistoryPopup from './CaseHistoryPopup.jsx';
import QueryFormDialog from './QueryFormDialog.jsx';
import CaseInfoPopup from './CaseInfoPopup.jsx';
import CaseCorrectionRequest,{correctionSections} from './CaseCorrectionRequest.jsx';
import CaseDocumentList from './CaseDocumentList.jsx';
import CaseIdentityDetails from './CaseIdentityDetails.jsx';
import {bankSelectionFields,chooseBankAccount,isSelected,validBankSelection,sortBankAccounts} from './bankAccountSelection.js';
import {requiresCustomerEditOtp,useCustomerEditOtp} from './CustomerEditOtp.jsx';
import {ReceiptText,Eye} from 'lucide-react';
import {caseStageAccess, caseRolesForBranch, commonCaseTabs, resolveStageTab, caseViewOnly} from './caseStageAccess.js';
import CaseStepTabs,{CaseQueryActions} from './CaseStepTabs.jsx';
import CaseDocumentPolicy from './CaseDocumentPolicy';
import {CurrentWorkflowPosition, FeedbackProvider, GuardedAction, LoadState, useToast} from './WorkflowUI.jsx';
import {DraftNavigationProvider,useWorkspaceNavigation} from './DraftNavigation';
import {useDiscardGuard,useDraftBaseline,useModalFocus} from './admin/SharedComponents';
import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {request} from './apiClient';
import logo from './assets/ayodhya-finance.webp';
import LoginScreen from './LoginScreen.jsx';
import EmployeeAccess from './EmployeeAccess';
import OrgMasters from './OrgMasters';
import ProductMasters from './ProductMasters';
import PolicyMaster from './PolicyMaster';
import AuditApprovals from './AuditApprovals';
import MasterAdmin from './admin/MasterAdmin';
import ApplicationStage from './ApplicationStage';
import CreditWorkspace from './CreditWorkspace';
import CreditMyCases from './CreditMyCases.jsx';
import DashboardWorkspace from './DashboardWorkspace.jsx';
import {mergeDashboardRows,matchesDashboardMetric} from './dashboardMetrics.js';
import PostSanctionWorkspace from './PostSanctionWorkspace';
import PreOpsWorkspace from './PreOpsWorkspace.jsx';
import DeveloperTools from './DeveloperTools.jsx';
import ScreeningMaster from './ScreeningMaster.jsx';
import LoanNumberMaster from './LoanNumberMaster.jsx';
import AllocationOverview from './AllocationOverview.jsx';
import TechnicalErrorDetails from './TechnicalErrorDetails.jsx';
import AccordionSidebar, {SidebarIcon} from './AccordionSidebar';
import CaseStageNavigation from './CaseStageNavigation.jsx';
import {displayName, formatDate, formatDateTime, formatIndianAmount} from './formatters';
import {getConfiguredMenuSubmenus, getConfiguredStageMenus} from './workflowNavigation';
import {applicationReadinessState, intakeWorkspaceSearch} from './applicationReadiness';
import {filterApplicationNavigation} from './applicationRoleNavigation';
import {uploadAndResetForm} from './applicationUploads';
import {applicationErrorToast, mapApplicationFieldErrors} from './applicationFieldErrors';
import {buildDocumentCategoryOptions, defaultDocumentCategory} from './documentCategories';
import {defaultCaseDetailScreen, resolveCaseScreen} from './caseScreenRegistry.js';
import {validateBureauSection} from './bureauValidation.js';
import {canReadApplicationLeadQueue, isCreditAnalystOnly} from './creditAccess.js';
import {applicationSectionEditAccess} from './applicationSectionAccess.js';
import {normalizeApplicationParties} from './applicationNominee.js';
import {DocumentPartyFilter,DocumentPartySelect,documentPartyOptions,evidenceForParty,evidencePartyLabel} from './DocumentPartyControls';
import './style.css';
import './shell.css';
import './case-workspace.css';
import EnterpriseNavbar from './EnterpriseNavbar.jsx';
import ReadinessPanel from './ReadinessPanel.jsx';
import {Coins, Landmark, Tag, UserRound, FileText, MessageSquare, ClipboardCheck, Users, Wallet, ShieldCheck, ScrollText} from 'lucide-react';
import './enterprise-theme.css';

function PackStatus({packId}) {
  const [status,setStatus]=useState(null);
  useEffect(()=>{let active=true;request('/documents/packs/'+packId).then(value=>{if(active)setStatus(value);}).catch(()=>{});return()=>{active=false;};},[packId]);
  if(!status)return <small>Loading pack status…</small>;
  return <><small>{status.stamps?.length?`Stamp: ${status.stamps[0].status}`:'Stamp: pending'}</small>{status.signers?.length>0&&status.signers.map(signer=><small key={signer.id}>{displayName(signer.signer_role)} · {signer.status}</small>)}</>;
}

function DocumentPackPanel({documentPacks,insuranceStatus,busy,onGenerate,canGenerate,generationUnavailable=false,
  readiness,packFailure,onNavigate,onRefresh}) {
  if (readiness && (typeof readiness.ready !== 'boolean' || !Array.isArray(readiness.items))) {
    readiness = {ready:false,error:true,items:[]};
  }
  return <section className="pack-management">
    <div className="section-title"><div><span className="eyebrow">SANCTION · POST-OPS</span><h3>Document pack, e-stamp &amp; e-sign</h3></div>{canGenerate?<button type="button" className="accent" onClick={onGenerate} disabled={busy||!readiness?.ready}>Generate pre-disbursal pack</button>:generationUnavailable&&<small className="muted-copy">Only Sanction or Operations staff can generate this pack.</small>}</div>
    {canGenerate&&readiness&&<div className={`pack-readiness ${readiness.ready?'is-ready':'is-missing'}`} aria-live="polite">
      {readiness.error?<p role="alert">Document readiness could not be checked. Generation is disabled. <button type="button" onClick={onRefresh}>Retry</button></p>:readiness.ready?<p>Ready to generate the pre-disbursal pack.</p>:<>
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
  const baseline=useDraftBaseline(draft);
  const hasUnaddedText=Boolean(newMenuLabel.trim()||Object.values(submenuDrafts).some(value=>value.trim()));
  const resetDraft=()=>{setDraft(data?.configuration||null);baseline.markClean(data?.configuration||null);setNewMenuLabel('');setSubmenuDrafts({});};
  const guard=useDiscardGuard({open:Boolean(draft),dirty:baseline.dirty||hasUnaddedText,busy:saving,onClose:resetDraft});
  useEffect(()=>{if(data?.configuration){setDraft(data.configuration);baseline.markClean(data.configuration);}},[data?.configuration]);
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
    event.preventDefault();if(saving)return;setSaving(true);setError('');
    try {const result=await request('/workflow-master',{configuration:draft},'PUT');baseline.markClean(draft);onSaved({...data,pending_versions:[...(data?.pending_versions||[]),result.pending].filter(Boolean)});}
    catch(failure){setError(failure.message);}finally{setSaving(false);}
  }
  async function decideWorkflowVersion(version, action) {
    if(!guard.allowDiscard())return;
    setSaving(true);setError('');
    try {await request(`/workflow-master/versions/${version.id}/${action}`,{remarks:`${action==='approve'?'Approved':'Rejected'} workflow revision ${version.revision}`},'POST');onSaved(await request('/workflow-master'));setNewMenuLabel('');setSubmenuDrafts({});}
    catch(failure){setError(failure.message);}finally{setSaving(false);}
  }
  if(!draft)return <section className="panel workflow-master-empty"><h2>Workflow master unavailable</h2><p>Apply the LOS database migration, then reload this page.</p></section>;
  return <section className="workflow-master-page">
    <div className="page-heading"><div><span className="eyebrow">SUPER ADMIN · LOS WORKFLOW</span><h1>Workflow master</h1><p>Assign menus and sub-menus to every stage. These saved assignments control the application navigation.</p></div><span className="checklist-permission">Revision {data?.revision||1}</span></div>
    {saving&&<p role="status">Saving workflow changes. Please wait.</p>}
    <form onSubmit={save} inert={saving||undefined} aria-busy={saving}>
      <section className="panel workflow-product-screening"><div><span className="eyebrow">PRODUCT CONFIGURATION</span><h2>Credit workspace and screening</h2><p>Changes are saved as a pending workflow revision. A different Super Admin must approve them before they take effect. Negative-list setting applies to new screening runs.</p>{(data?.pending_versions||[]).length>0&&<span className="status-pill">Pending approval · not active</span>}</div>
        <label>Product<select aria-label="Workflow product" value={selectedWorkflowProduct} onChange={event=>setSelectedWorkflowProduct(event.target.value)}>{productCodes.map(code=><option key={code} value={code}>{code}</option>)}</select></label>
        {selectedWorkflowProduct&&<label className="check-row"><input type="checkbox" checked={(draft?.products?.[selectedWorkflowProduct]?.negative_list_enabled??true)===true} onChange={event=>setNegativeListEnabled(event.target.checked)} /> Negative-list check enabled</label>}
        {selectedWorkflowProduct&&<label className="check-row"><input type="checkbox" checked={draft?.products?.[selectedWorkflowProduct]?.credit_workspace?.enabled===true} onChange={event=>setCreditWorkspaceEnabled(event.target.checked)} /> Credit workspace enabled for this product</label>}
      </section>
      {(data?.pending_versions||[]).length>0&&<section className="panel workflow-pending-approval"><h2>Workflow changes awaiting approval</h2>{data.pending_versions.map(version=><article key={version.id}><span>Revision {version.revision} · Maker {version.maker_id}</span>{session?.employee_id!==version.maker_id&&<GuardedAction type="button" className="accent" disabled={saving} reason="Wait for the current action to finish." onClick={()=>decideWorkflowVersion(version,'approve')}>Approve</GuardedAction>}<GuardedAction type="button" className="secondary" disabled={saving||session?.employee_id===version.maker_id} reason={saving?"Wait for the current action to finish.":"A different Super Admin must review this revision."} onClick={()=>decideWorkflowVersion(version,'reject')}>Reject</GuardedAction></article>)}</section>}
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
        <div className="workflow-create-menu"><label>Create custom main menu<input maxLength="80" value={newMenuLabel} onChange={event=>setNewMenuLabel(event.target.value)} placeholder="Example: Property Valuation" /></label><button type="button" className="secondary" onClick={createCustomMenu}>Create and assign to {current.label}</button></div>
        <div className="workflow-menu-catalog">{catalog.map(entry=>{
          const menu=assigned.find(item=>item.code===entry.code);
          return <article className={`workflow-menu-card ${menu?'assigned':''}`} key={entry.code}>
            <label className="workflow-menu-toggle"><input type="checkbox" checked={Boolean(menu?.active)} disabled={entry.screen_key==='Stage'} onChange={event=>toggleMenu(entry,event.target.checked)} /><span><strong>{entry.label}</strong><small>{entry.screen_key==='Stage'?'Required workflow navigation':menu?'Assigned to '+current.label:'Available menu'}</small></span></label>
            {menu&&<div className="workflow-menu-settings"><label>Menu label<input maxLength="80" value={menu.label} onChange={event=>updateMenu(menu.code,{label:event.target.value})} /></label><label>Display order<input type="number" min="1" value={menu.sort_order} onChange={event=>updateMenu(menu.code,{sort_order:Number(event.target.value)||1})} /></label>
              {entry.custom&&<div className="workflow-submenu-settings"><strong>Custom sub-menus and fields</strong>
                {(menu.submenus||[]).map(child=><div className="workflow-custom-submenu" key={child.code}>
                  <div className="workflow-custom-submenu-head"><label>Sub-menu label<input maxLength="80" value={child.label} onChange={event=>updateCustomSubmenu(menu,child.code,{label:event.target.value})} /></label><button type="button" className="secondary" onClick={()=>updateMenu(menu.code,{submenus:menu.submenus.filter(item=>item.code!==child.code)})}>Remove</button></div>
                  {(child.fields||[]).map(field=><div className="workflow-custom-field" key={field.key}><input aria-label="Field label" maxLength="100" value={field.label} onChange={event=>updateCustomSubmenu(menu,child.code,{fields:child.fields.map(item=>item.key===field.key?{...item,label:event.target.value}:item)})} /><select aria-label="Field type" value={field.type||'text'} onChange={event=>updateCustomSubmenu(menu,child.code,{fields:child.fields.map(item=>item.key===field.key?{...item,type:event.target.value}:item)})}><option value="text">Text</option><option value="number">Number</option><option value="date">Date</option><option value="textarea">Long text</option></select><label><input type="checkbox" checked={Boolean(field.required)} onChange={event=>updateCustomSubmenu(menu,child.code,{fields:child.fields.map(item=>item.key===field.key?{...item,required:event.target.checked}:item)})} /> Required</label><button type="button" className="secondary" onClick={()=>updateCustomSubmenu(menu,child.code,{fields:child.fields.filter(item=>item.key!==field.key)})}>×</button></div>)}
                  <button type="button" className="secondary" onClick={()=>addCustomField(menu,child)}>Add field</button>
                </div>)}
                <div className="workflow-create-menu"><label>Add sub-menu<input maxLength="80" value={submenuDrafts[menu.code]||''} onChange={event=>setSubmenuDrafts({...submenuDrafts,[menu.code]:event.target.value})} placeholder="Example: Valuation Report" /></label><button type="button" className="secondary" onClick={()=>addCustomSubmenu(menu)}>Add sub-menu</button></div>
              </div>}
              {entry.submenus?.length>0&&<div className="workflow-submenu-settings"><strong>{entry.label} sub-menus</strong>{entry.submenus.map(child=>{
                const selected=(menu.submenus||[]).find(item=>item.code===child.code);
                const required=['business','residence','address'].includes(child.code);
                return <div className="workflow-submenu-row" key={child.code}><label className="workflow-menu-toggle"><input type="checkbox" checked={Boolean(selected?.active)} disabled={required} onChange={event=>toggleSubmenu(menu,child,event.target.checked)} /><span>{child.label}{required&&<small>Required</small>}</span></label>{selected&&<input aria-label={`${child.label} display label`} maxLength="80" value={selected.label} onChange={event=>updateMenu(menu.code,{submenus:menu.submenus.map(item=>item.code===child.code?{...item,label:event.target.value}:item)})} />}</div>;
              })}</div>}
            </div>}
          </article>;
        })}</div>
        <div className="workflow-master-actions"><GuardedAction className="accent" disabled={saving} reason="Wait for the current action to finish.">{saving?'Saving…':'Save workflow master'}</GuardedAction></div>
      </section>}
    </form>
  </section>;
}

function rowsOf(result) {
  if (Array.isArray(result)) return result;
  if (Array.isArray(result?.items)) return result.items;
  throw new Error('The server returned an incomplete list. Please retry.');
}

function workspaceBranch(session, preferred) {
  const ids=session?.branches||[];
  return ids.find(id=>Number(id)===Number(preferred))??ids[0];
}

function replaceBranchRoute(branch, preserveCase=false) {
  const params=preserveCase?new URLSearchParams(location.search):new URLSearchParams();
  if(branch)params.set('branch',String(branch));else params.delete('branch');
  window.history.replaceState({},'',location.pathname+(params.size?'?'+params.toString():''));
}

function App() {
  // Cached profile is only a hint to restore a server-authenticated session.
  // Do not mount protected workspaces using stale roles or branch IDs.
  const [session, setSession] = useState(null);
  const [restoringSession,setRestoringSession]=useState(()=>Boolean(readEmployeeSession()));
  const [authNotice,setAuthNotice]=useState('');
  const [sidebarCollapsed,setSidebarCollapsed]=useState(()=>{
    const user=readEmployeeSession()?.employee_code||'guest';
    const initialQuery=new URLSearchParams(location.search); const initialCase=Boolean(initialQuery.get('application_lead')||initialQuery.get('case')||initialQuery.get('application'));
    try { const saved=localStorage.getItem(`ayodhya-sidebar:${user}:${initialCase?'case':'workspace'}`); return saved==null?initialCase:saved==='true'; }
    catch { return initialCase; }
  });
  const [mobileDrawerOpen,setMobileDrawerOpen]=useState(false);
  const [mobileToolsOpen,setMobileToolsOpen]=useState(false);
  const [mobileViewport,setMobileViewport]=useState(()=>window.matchMedia('(max-width: 680px)').matches);
  const mobileNavOpen=Boolean(session&&mobileViewport&&mobileDrawerOpen);
  const mobileToolsVisible=Boolean(session&&mobileViewport&&mobileToolsOpen);
  const mobileOverlayOpen=mobileNavOpen||mobileToolsVisible;
  const mobileNavTrigger=useRef(null),wasMobileNavOpen=useRef(false);
  const mobileToolsTrigger=useRef(null),desktopSearch=useRef(null),wasMobileToolsOpen=useRef(false);
  const closeMobileTools=()=>setMobileToolsOpen(false);
  const mobileToolsRef=useModalFocus(mobileToolsVisible,closeMobileTools);
  const closeMobileNavigation=()=>setMobileDrawerOpen(false);
  const mobileNavRef=useModalFocus(mobileNavOpen,closeMobileNavigation);
  useEffect(()=>{
    const query=window.matchMedia('(max-width: 680px)');
    const sync=()=>{setMobileViewport(query.matches);if(!query.matches){setMobileDrawerOpen(false);setMobileToolsOpen(false);}};
    sync();query.addEventListener('change',sync);
    return()=>query.removeEventListener('change',sync);
  },[]);
  useEffect(()=>{if(!session){setMobileDrawerOpen(false);setMobileToolsOpen(false);}},[session]);
  useEffect(()=>{
    if(wasMobileNavOpen.current&&!mobileNavOpen&&session){
      if(mobileViewport)mobileNavTrigger.current?.focus();
      else mobileNavRef.current?.querySelector('.sidebar-collapse-toggle')?.focus();
    }
    wasMobileNavOpen.current=mobileNavOpen;
  },[mobileNavOpen,mobileViewport,session,mobileNavRef]);
  useEffect(()=>{
    if(wasMobileToolsOpen.current&&!mobileToolsVisible&&session){
      (mobileViewport?mobileToolsTrigger:desktopSearch).current?.focus();
    }
    wasMobileToolsOpen.current=mobileToolsVisible;
  },[mobileToolsVisible,mobileViewport,session]);
  const [globalSearch,setGlobalSearch]=useState('');
  const [ribbonContext,setRibbonContext]=useState(null);
  const [copiedApplicationId,setCopiedApplicationId]=useState(false);
  const toggleSidebar=()=>setSidebarCollapsed(value=>{
    const next=!value;
    try { localStorage.setItem(`ayodhya-sidebar:${session?.employee_code||'guest'}:${isCaseDetailPage?'case':'workspace'}`,String(next)); } catch { /* storage can be disabled */ }
    return next;
  });
  const [globalBranchFilter,setGlobalBranchFilter]=useState("");
  const [moveNotices,setMoveNotices]=useState([]);
  const [branch, setBranch] = useState(() => workspaceBranch(session,new URLSearchParams(location.search).get('branch')));
  const [cases, setCases] = useState([]);
  const [applicationLeads,setApplicationLeads]=useState([]);
  const [listState,setListState]=useState({branch:null,status:"loading"});
  const listRequestRef=useRef(0);
  const [options, setOptions] = useState(null);
  const [detail, setDetail] = useState(null);
  const [history, setHistory] = useState([]);
  const [sections, setSections] = useState({});
  const [readinessResult,setReadinessResult]=useState(null);
  const [readinessError,setReadinessError]=useState('');
  const [documents, setDocuments] = useState([]);
  const [documentPacks,setDocumentPacks]=useState([]);
  const [packReadiness,setPackReadiness]=useState(null);
  const [packFailure,setPackFailure]=useState(null);
  const [insuranceStatus,setInsuranceStatus]=useState([]);
  const [queries, setQueries] = useState([]);
  const [sectionDraft, setSectionDraft] = useState({});
  const [fieldErrors,setFieldErrors]=useState({});
  const [selectedProduct, setSelectedProduct] = useState('');
  const [documentStage, setDocumentStage] = useState('');
  const [documentSubstage, setDocumentSubstage] = useState('');
  const notify=useToast();
  const allowDraftNavigation=useWorkspaceNavigation();
  const canLeaveDraft=()=>allowDraftNavigation(()=>notify('warning','Wait for the current save or review action to finish before leaving.'));
  const setError=React.useCallback(text=>notify('error',text),[notify]);
  const [loadError,setLoadError]=useState(false);
  const setAppNotice=React.useCallback(text=>notify('success',text),[notify]);
  const [period, setPeriod] = useState('Select Period');
  const [inspectedStage, inspectStage] = useState('');
  const [stage, setStage] = useState('');
  const [subStageFilter, setSubStageFilter] = useState('');
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState(()=>new URLSearchParams(location.search).has('application_lead')&&Number(new URLSearchParams(location.search).get('branch'))===Number(branch)?'application_stage':'dashboard');
  const [registerMetric,setRegisterMetric]=useState('');
  const [adminScreen,setAdminScreen]=useState('Branches');
  const [workflowData,setWorkflowData]=useState({configuration:null,menu_catalog:[],revision:0,can_edit:false});
  const [testingToolsAvailable,setTestingToolsAvailable]=useState(false);
  const [requestedDetailTab, setDetailTab] = useState('');
  const [queryPopup,setQueryPopup]=useState(false);
  const [correctionCase,setCorrectionCase]=useState(null);
  const [directEdit,setDirectEdit]=useState(null);
  const correctionProof=useRef(null),stageMovePanelRef=useRef(null);
  const [historyPopup,setHistoryPopup]=useState(false);
  const [queryActionError,setQueryActionError]=useState('');
  const [queryRevision,setQueryRevision]=useState(0);
  async function refreshAfterQuery(){await load();setQueryRevision(value=>value+1);}
  function openQueries(){if(!queries.some(item=>item.status!=='CLEARED')){stageMovePanelRef.current?.open('Stage');return;}setQueryActionError('');setQueryPopup(true);}
  const [documentFilter, setDocumentFilter] = useState('ALL');
  const [documentPartyFilter,setDocumentPartyFilter]=useState('ALL');
  const [psrSubTab, setPsrSubTab] = useState('business');
  const [customSubTab, setCustomSubTab] = useState('');
  const [selectedCustomMenu,setSelectedCustomMenu]=useState('');
  const [viewedSubstage, setViewedSubstage] = useState('');
  const [productFilter, setProductFilter] = useState('');
  const [subProductFilter, setSubProductFilter] = useState('');
  const [checklistItems, setChecklistItems] = useState([]);
  const [checklistCanEdit, setChecklistCanEdit] = useState(false);
  const [checklistLoading, setChecklistLoading] = useState(false);
  const [checklistSaving, setChecklistSaving] = useState('');
  const [sourcingEmployees,setSourcingEmployees]=useState([]);
  const [sourcingChange,setSourcingChange]=useState({employee_id:'',reason:''});
  const [sourcingNotice,setSourcingNotice]=useState('');
  const [sourcingLoadError,setSourcingLoadError]=useState('');
  const requestedBranch = new URLSearchParams(location.search).get('branch');
  const number = (!requestedBranch||Number(requestedBranch)===Number(branch))?new URLSearchParams(location.search).get('case'):null;
  const customerEditOtp=useCustomerEditOtp(number);
  const base = '/branches/' + branch;
  const canManageSourcing=Boolean(session?.access_admin||(session?.role_codes||[]).some(role=>['BM','ADMIN','SUPER_ADMIN'].includes(role)));
  useEffect(()=>{
    if(!session)return;
    let live=true;
    const read=()=>request('/los/stage-move/notifications').then(result=>{if(live)setMoveNotices(result.items||[]);}).catch(()=>{});
    read();const timer=setInterval(read,30000);return ()=>{live=false;clearInterval(timer);};
  },[session?.employee_id]);
  const creditAnalystOnly=isCreditAnalystOnly(session);
  async function load() {
    setLoadError(false);
    const listRequest=++listRequestRef.current;
    const isCanonicalList=!number;
    if (!session || !branch) return;
    if(isCanonicalList)setListState({branch,status:"loading"});
    try {
      if (number) {
        const path = base + '/cases/' + encodeURIComponent(number);
        const [record, movements] = await Promise.all([request(path), request(path + '/history')]);
        if(record.product_configuration_unavailable){
          setDetail(record);setHistory(rowsOf(movements));setSections({});setDocuments([]);setQueries([]);
          setReadinessResult(null);setReadinessError(record.product_configuration_message);
          return;
        }
        const [savedSections, files, openQueries, stageHeader, staff, readiness] = await Promise.all([
          request(path + '/sections').catch(()=>[]), request(path + '/documents').catch(()=>[]),
          request(path + '/queries').catch(()=>[]),
          request('/los/application/case-header?branch_id='+branch+'&application_number='+encodeURIComponent(number)).catch(()=>null),
          canManageSourcing ? request('/los/application/branches/'+branch+'/sourcing-employees').catch(failure=>({items:[],error:failure.message})) : Promise.resolve({items:[]}),
          request(path + '/readiness').then(response=>({response})).catch(failure=>({error:failure.message}))
        ]);
        // Register and direct case links must use the same intake workspace as lead conversion.
        // Unlinked legacy cases and cases already handed off to operations retain their existing workspace.
        const intakeSearch=intakeWorkspaceSearch(record,stageHeader,branch);
        if(intakeSearch && new URLSearchParams(location.search).get('case')===number){
          window.history.replaceState({},'',location.pathname+intakeSearch);
          setPage('application_stage');
          return;
        }
        setReadinessResult(readiness.response||null);
        setReadinessError(readiness.error||readiness.response?.error||'');
        const employeeItems=(staff.items||[]).map(item=>({...item,name:item.name||item.full_name,
          emp_code:item.emp_code||item.employee_code,role:item.role||item.role_code}));
        const creatorId=stageHeader?.created_by??record.user_id;
        const createdByEmployee=employeeItems.find(item=>Number(item.id)===Number(creatorId));
        const sourcedById=stageHeader?.sourcing_employee_id??record.sourced_by_user_id;
        const sourcedByEmployee=employeeItems.find(item=>Number(item.id)===Number(sourcedById));
        const enrichedRecord={...record,...(stageHeader||{}),
          application_stage_case_id:stageHeader?.application_stage_case_id||null,
          created_by:creatorId,
          created_by_name:stageHeader?.created_by_name||createdByEmployee?.name||record.created_by_name||(creatorId?'Employee '+creatorId:null),
          created_at:stageHeader?.created_at||record.created_at,
          source:stageHeader?.source||record.source||record.product_fields?.source||'Not recorded',
          source_name_code:stageHeader?.source_name_code||record.source_name_code||record.product_fields?.source_name_code||null,
          sourcing_employee_id:sourcedById||null,
          sourcing_employee_name_snapshot:stageHeader?.sourcing_employee_name_snapshot||sourcedByEmployee?.name||record.sourcing_employee_name_snapshot||null,
          sourcing_employee_code_snapshot:stageHeader?.sourcing_employee_code_snapshot||sourcedByEmployee?.emp_code||record.sourcing_employee_code_snapshot||null,
          sourcing_employee_role_snapshot:stageHeader?.sourcing_employee_role_snapshot||sourcedByEmployee?.role||record.sourcing_employee_role_snapshot||null};
        if(detail && detail.id===enrichedRecord.id &&
          (detail.stage!==enrichedRecord.stage || detail.sub_stage!==enrichedRecord.sub_stage)){
          inspectStage('');
          setViewedSubstage('');
          setDetailTab('Stage');
        }
        setDetail(enrichedRecord);
        if(canManageSourcing){
          const activeStaff=employeeItems.filter(item=>Number(item.branch_id)===Number(branch)
            &&['SM','BM'].includes(String(item.role||'').toUpperCase()));
          setSourcingEmployees(activeStaff);
          setSourcingLoadError(staff.error||'');
        } else {setSourcingEmployees([]);setSourcingLoadError('');}
        setHistory(rowsOf(movements));
        setSections(Object.fromEntries(rowsOf(savedSections).map(item => [item.section_code, item])));
        setDocuments(rowsOf(files));
        setQueries(rowsOf(openQueries));
      }
      else {
        const canonicalCases=session.global_los_visibility
          ? (await Promise.all(session.branches.map(id=>request('/branches/'+id+'/cases')))).flatMap(rowsOf)
          : await request(base + '/cases');
        const leads=[];
        if(canReadApplicationLeadQueue(session)){
          let currentPage=1,total=0;
          do {
            const result=await request(`/los/application/leads?${session.global_los_visibility?'':'branch_id='+branch+'&'}page=${currentPage}&page_size=100`);
            leads.push(...(result.items||[]));total=result.total||0;currentPage+=1;
          } while(leads.length<total);
        }
        if(listRequest!==listRequestRef.current)return;
        setCases(rowsOf(canonicalCases));
        setApplicationLeads(leads);
        setListState({branch,status:"ready"});
      }
     } catch (failure) {
      if(isCanonicalList){if(listRequest!==listRequestRef.current)return;setListState({branch,status:"error"});}
      if(failure.status===403 && (!number||failure.message==='Branch is inactive or outside its effective dates')){
        try {
          const fresh=await request('/session');
          if(Array.isArray(fresh.branches)&&!fresh.branches.includes(branch)){
            const next=workspaceBranch(fresh,branch);
            localStorage.setItem('employee',JSON.stringify(fresh));
            replaceBranchRoute(next);setBranch(next);setSession(fresh);setPage('dashboard');setRibbonContext(null);
            notify('error',next?'The previous branch is no longer available. Switched to your active branch.':'No active branch is assigned. Contact your administrator.');
            return;
          }
        }catch{/* retain the original denial; never bypass access */}
      }
      setLoadError(true);setError(failure.message);
    }
  }
  useEffect(() => {
    if(!session)return;
    if(requestedBranch&&Number(requestedBranch)!==Number(branch)){
      replaceBranchRoute(branch);
      setPage('dashboard');
      notify('error','The requested branch is not available to your login. Choose an active branch.');
    }
  },[session,branch]);
  useEffect(() => {
    setOptions(null); setCases([]); setApplicationLeads([]); setDetail(null); setError('');setReadinessResult(null);setReadinessError('');
    load();
  }, [session, branch, page, number]);
  useEffect(()=>{
    const expire=()=>{
      localStorage.removeItem('employee');
      setSession(null);setBranch(undefined);setPage('dashboard');setRibbonContext(null);
      setAuthNotice('Your session expired or is no longer valid. Please sign in again.');
    };
    window.addEventListener('ayodhya-session-expired',expire);
    return()=>window.removeEventListener('ayodhya-session-expired',expire);
  },[]);
  useEffect(()=>{
    if(!restoringSession)return;
    let active=true;
    request('/session').then(fresh=>{
      if(!active)return;
      if(!Array.isArray(fresh.branches)||!fresh.employee_id)throw new Error('Invalid session response.');
      const params=new URLSearchParams(location.search);
      const next=workspaceBranch(fresh,params.get('branch'));
      const validLink=Boolean(next&&Number(params.get('branch'))===Number(next));
      localStorage.setItem('employee',JSON.stringify(fresh));
      replaceBranchRoute(next,validLink);
      setBranch(next);
      setPage(validLink&&params.has('application_lead')?'application_stage':'dashboard');
      setSession(fresh);
    }).catch(failure=>{
      if(!active)return;
      localStorage.removeItem('employee');
      if(failure.status!==401)setAuthNotice('Unable to restore your session. Please sign in again.');
    }).finally(()=>{if(active)setRestoringSession(false);});
    return()=>{active=false;};
  },[restoringSession]);
  useEffect(()=>{
    if(!session||!detail?.id||detail.product_configuration_unavailable)return;
    let active=true;
    Promise.all([
      request('/documents/applications/'+detail.id+'/packs').catch(()=>({items:[]})),
      request('/insurance/applications/'+detail.id+'/status').catch(()=>({items:[]})),
    ]).then(([packs,insurance])=>{if(active){setDocumentPacks(packs.items||[]);setInsuranceStatus(insurance.items||[]);}});
    return()=>{active=false;};
  },[session,detail?.id,detail?.stage,detail?.sub_stage,detail?.product_configuration_unavailable]);
  useEffect(()=>{
    if(!session||!detail?.id||detail.product_configuration_unavailable)return;
    const allowed=(session.role_codes||[]).some(role=>['SANCTION','OPS','POSTOPS','POST_OPS','ADMIN','SUPER_ADMIN'].includes(role));
    if(!allowed){setPackReadiness(null);return;}
    let active=true;
    request('/documents/applications/'+detail.id+'/packs/readiness').then(result=>{
      if(active)setPackReadiness(result);
    }).catch(failure=>{
      if(active)setPackReadiness({ready:false,missing_count:0,items:[],error:failure.message});
    });
    return()=>{active=false;};
  },[session,detail?.id,detail?.stage,detail?.sub_stage,detail?.product_configuration_unavailable]);
  async function generateDocumentPack(){
    if(!detail?.id)return;
    setBusy(true);setError('');setPackFailure(null);
    try{
      await request('/documents/applications/'+detail.id+'/packs/generate',{language:'EN',stage:'PRE_DISBURSAL'});
      const [packs,readiness]=await Promise.all([
        request('/documents/applications/'+detail.id+'/packs'),
        request('/documents/applications/'+detail.id+'/packs/readiness'),
      ]);
      setDocumentPacks(packs.items||[]);setPackReadiness(readiness);
    }catch(failure){
      if(failure.status===422)failure.message='Pack generation is blocked by document validation. Complete the missing items below, then refresh readiness.';
      setPackFailure(failure);
      try{setPackReadiness(await request('/documents/applications/'+detail.id+'/packs/readiness'));}catch{}
    }
    finally{setBusy(false);}
  }
  async function refreshPackReadiness(){
    if(!detail?.id)return;
    setPackReadiness(null);
    try{setPackReadiness(await request('/documents/applications/'+detail.id+'/packs/readiness'));}
    catch(failure){setPackReadiness({ready:false,missing_count:0,items:[],error:failure.message});}
  }
  function goToPackReadinessItem(item){
    if(!item?.owner_stage)return;
    inspectStage(item.owner_stage);setViewedSubstage(item.owner_step||'');setDetailTab('Stage');
    setDocumentStage(item.owner_stage);setDocumentSubstage(item.owner_step||'');
  }
  useEffect(() => {
    if(!session)return;
    let active=true;
    request('/workflow-master').then(data=>{if(active)setWorkflowData(data);}).catch(failure=>{if(active)setError(failure.message);});
    return()=>{active=false;};
  },[session]);
  useEffect(()=>{
    if(!(session?.role_codes||[]).includes('SUPER_ADMIN')){setTestingToolsAvailable(false);return;}
    let active=true;
    request('/integration/mock-control').then(value=>{if(active)setTestingToolsAvailable(value?.available===true);})
      .catch(()=>{if(active)setTestingToolsAvailable(false);});
    return()=>{active=false;};
  },[session]);
  useEffect(() => {
    if (page !== 'checklist' || !session) return;
    setChecklistLoading(true);
    request('/project-checklist').then(data=>{
      setChecklistItems(data.items || []);
      setChecklistCanEdit(Boolean(data.can_edit));
    }).catch(failure=>setError(failure.message)).finally(()=>setChecklistLoading(false));
  }, [page, session]);
  async function saveChecklistItem(item, draft) {
    setChecklistSaving(item.checklist_key); setError('');
    try {
      const updated = await request('/project-checklist/'+encodeURIComponent(item.checklist_key), draft, 'PATCH');
      setChecklistItems(current=>current.map(row=>row.checklist_key===item.checklist_key?updated:row));
    } catch (failure) {setError(failure.message);} finally {setChecklistSaving('');}
  }
  useEffect(() => {setQueryPopup(false);setHistoryPopup(false);setDirectEdit(null);correctionProof.current=null;inspectStage('');setViewedSubstage('');setDetailTab('');setPsrSubTab('business');setCustomSubTab('');setSelectedCustomMenu('');}, [number,branch]);

  async function signIn(event) {
    event.preventDefault(); setAuthNotice(''); setError(''); setBusy(true);
    try {
      const data = await request('/login', Object.fromEntries(new FormData(event.currentTarget)));
      localStorage.setItem('employee', JSON.stringify(data));
      const params=new URLSearchParams(location.search);
      const next=workspaceBranch(data,params.get('branch')||branch);
      const validLink=Boolean(next&&Number(params.get('branch'))===Number(next));
      replaceBranchRoute(next,validLink);
      setPage(validLink&&params.has('application_lead')?'application_stage':'dashboard');
      setBranch(next); setSession(data);
    } catch (failure) {setAuthNotice(failure.message);} finally {setBusy(false);}
  }
  async function enterViewAs(nextSession) {
    localStorage.setItem('employee', JSON.stringify(nextSession));
    setSession(nextSession);
    replaceBranchRoute(nextSession.branches?.[0]);setBranch(nextSession.branches?.[0]);
    selectAdminPage('dashboard');
  }
  async function exitViewAs() {
    setBusy(true);setError('');
    try {
      const original=await request('/view-as/exit',{},'POST');
      localStorage.setItem('employee',JSON.stringify(original));
      setSession(original);replaceBranchRoute(original.branches?.[0]);setBranch(original.branches?.[0]);selectAdminPage('dashboard');
    } catch(failure) {setError(failure.message||'Could not exit user view. Retry.');}
    finally {setBusy(false);}
  }
  async function createCase(event) {
    event.preventDefault(); setError(''); setBusy(true);
    try {
      const values = Object.fromEntries(new FormData(event.currentTarget));
      const product_fields = {};
      for (const [key, value] of Object.entries(values)) if (key.startsWith('field:') && value !== '') product_fields[key.slice(6)] = value;
      const payload = {...values, customer_id: values.customer_id || null, product_version_id: Number(values.product_version_id),
        amount: values.amount, tenure_months: Number(values.tenure_months), latitude: values.latitude || null,
        longitude: values.longitude || null, product_fields};
      delete payload['field:'];
      for (const key of Object.keys(payload)) if (key.startsWith('field:')) delete payload[key];
      await request(base + '/cases', payload);
      setOptions(null); await load();
    } catch (failure) {setError(failure.message);} finally {setBusy(false);}
  }
  async function submitCase() {
    setError('');
    if(!canSubmitFromReadiness){setError('Application readiness is unavailable or incomplete. Complete the listed requirements before submission.');return;}
    const missing=salesReadiness.filter(item=>!item.done);
    if(missing.length){
      const item=missing[0];
      if(item.tab==='Financial'){
        const errors=financialFieldErrors(`${item.label} is required`);
        if(Object.keys(errors).length){setFieldErrors(errors);setError('');setDetailTab('Financial');window.setTimeout(()=>document.getElementById(`field-${Object.keys(errors)[0]}`)?.focus(),100);return;}
      }
      setError(`Application readiness · ${item.tab} tab · ${item.label} is required`);goToReadinessItem(item);return;
    }
    try {await request(base + '/cases/' + encodeURIComponent(number) + '/submit', {}); await load();}
    catch (failure) {
      // Keep the server rule authoritative, but take the user to the exact
      // employment field when a legacy or stale case still fails validation.
      if (/Financial tab/i.test(failure.message)) {
        const errors=financialFieldErrors(failure.message);
        if(Object.keys(errors).length){setFieldErrors(errors);setError('');setDetailTab('Financial');window.setTimeout(()=>document.getElementById(`field-${Object.keys(errors)[0]}`)?.focus(),100);}
        else {setError(failure.message);setDetailTab('Financial');}
      } else setError(failure.message);
    }
  }
  function goToReadinessItem(item) {
    setDetailTab(item.tab);
    if(item.field?.startsWith('field-')){
      const key=item.field.slice(6);
      setFieldErrors(current=>({...current,[key]:item.error||`${item.label} is required`}));
    }
    window.setTimeout(()=>{const target=item.field?document.getElementById(item.field):null;const disclosure=target?.closest('details.customer-extra-details');if(disclosure)disclosure.open=true;target?.focus();target?.scrollIntoView({behavior:'smooth',block:'center'});},80);
  }
  async function saveSourcingChange(event) {
    event.preventDefault();setBusy(true);setError('');setSourcingNotice('');
    try {
      await request(base+'/cases/'+encodeURIComponent(number)+'/sourcing',{employee_id:Number(sourcingChange.employee_id),reason:sourcingChange.reason},'PUT');
      setSourcingChange({employee_id:'',reason:''});setSourcingNotice('Sourcing officer assigned.');await load();
    } catch(failure) {setError(failure.message);} finally {setBusy(false);}
  }
  const fallbackStages = ['Application','Pre-Ops','Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'];
  const fallbackSubstages = {
    Application:['Lead Registration','Application Entry','Documents Upload','PSR Upload','Sales Submission'],
    'Pre-Ops':['Document Scrutiny','KYC Verification','Screening (dedupe, bureau, CERSAI)','Query Clearance'],
    Credit:['Credit Allocation','CAM (Credit Appraisal Memo)','Deviations','Recommendation','Credit Approval'],
    'Pre-Sanction':['Conditions Review'],
    Sanction:['Sanction Decision','Sanction Order + KFS','Customer Acceptance'],
    'Post-Ops':['Agreement Generation','Agreement Verification','eSign','eNACH Mandate','Security Creation','Pre-disbursement Clearance'],
    QC:['QC Checklist','Rework','QC Approval'],
    Disbursal:['Bank Verification (penny-drop)','Disbursement Request','Disbursement Approval','Payout (UTR)']
  };
  const configuredStages=workflowData.configuration?.stages||[];
  const stageDefinitions=configuredStages.length?configuredStages.map(withoutRetiredLoginFee).slice().sort((a,b)=>a.sort_order-b.sort_order):[];
  const stages=stageDefinitions.length?stageDefinitions.filter(item=>item.active).map(item=>item.code):fallbackStages;
  const stageSubstages=stageDefinitions.length?Object.fromEntries(stageDefinitions.map(item=>[item.code,item.sub_stages])):fallbackSubstages;
  const stageLabels=Object.fromEntries(stageDefinitions.map(item=>[item.code,item.label]));
  const openWorkflowStage = stageName => {
    inspectStage(stageName);
    setViewedSubstage(stageName === effectiveCaseStage ? currentCaseSubstage : stageDefinitions.find(item=>item.code===stageName)?.entry_substage || stageDefinitions.find(item=>item.code===stageName)?.steps?.[0]?.label || stageSubstages[stageName]?.[0] || '');
    setSectionDraft({});setFieldErrors({});
    const entry=stageName===effectiveCaseStage?currentCaseSubstage:stageSubstages[stageName]?.[0];
    const preferred=stageName==='Application'?({'Application Entry':'Borrower','Documents Upload':'Documents','PSR Upload':'PSR'})[entry]||'Stage':'Stage';
    setDetailTab(resolveStageTab(preferred,caseStageAccess(stageName,caseRolesForBranch(session,detail?.branch_id??branch),Boolean(detail?.stage_move_open&&stageName===detail?.stage))));
  };
  const review = {
    Credit: ['CREDIT', 'credit-recommendation', 'Recommend for Pre-Sanction'],
    'Pre-Sanction': ['PRESANCTION', 'conditions-review', 'Send for sanction decision'],
    Sanction: ['SANCTION', 'sanction-decision', 'Record sanction decision']
  }[detail?.stage];
  const today = businessDate.format(new Date());
  const lastMonth = new Date(today.slice(0, 7) + '-01T12:00:00Z');
  lastMonth.setUTCMonth(lastMonth.getUTCMonth() - 1);
  const periods = ['Select Period', 'Today', 'This month', 'Last month'];
  function inPeriod(row, choice) {
    if (!choice || choice === 'Select Period' || choice === 'All dates') return true;
    if (!row.created_at) return false;
    const date = new Date(row.created_at + (/Z$|[+-]\d{2}:\d{2}$/.test(row.created_at) ? '' : 'Z'));
    if (Number.isNaN(date.getTime())) return false;
    const day = businessDate.format(date);
    if (choice === 'Today') return day === today;
    return day.slice(0, 7) === (choice === 'This month' ? today : businessDate.format(lastMonth)).slice(0, 7);
  }
  const rawProductWorkflow=workflowData.configuration?.products?.[detail?.product_code]||{};
  const productWorkflow={...rawProductWorkflow,stages:(rawProductWorkflow.stages||[]).map(withoutRetiredLoginFee)};
  const rawCurrentSubstage=String(detail?.sub_stage||'').trim();
  const currentCaseSubstage=isRetiredLoginFeeStep(detail?.sub_stage)||(!rawCurrentSubstage&&(detail?.stage||detail?.current_stage||detail?.stage_code||'Application')==='Application')
    ?'Sales Submission':rawCurrentSubstage;
  const caseWorkflowStages=(productWorkflow.stages?.length?productWorkflow.stages:stageDefinitions)
    .filter(item=>item.active!==false).slice().sort((a,b)=>a.sort_order-b.sort_order);
  const rawCaseStage=detail?.stage||detail?.current_stage||detail?.stage_code;
  const matchingCaseStage=caseWorkflowStages.find(item=>(item.steps||[]).some(step=>
      step.label===currentCaseSubstage||step.code===currentCaseSubstage)
    ||(item.sub_stages||[]).some(step=>(typeof step==='string'?step:step?.label)===currentCaseSubstage));
  const effectiveCaseStage=caseWorkflowStages.some(item=>item.code===rawCaseStage)
    ? rawCaseStage
    : matchingCaseStage?.code||caseWorkflowStages.find(item=>item.code?.toLowerCase()==='application')?.code
      ||caseWorkflowStages[0]?.code||rawCaseStage||'Application';
  const inspectedIndex=caseWorkflowStages.findIndex(item=>item.code===inspectedStage);
  const viewedStage = inspectedIndex>=0 && inspectedIndex<=caseWorkflowStages.findIndex(item=>item.code===effectiveCaseStage) ? inspectedStage : effectiveCaseStage;
  const caseNavigationRoles=caseRolesForBranch(session,detail?.branch_id??branch);
  const viewedStageAccess=caseStageAccess(viewedStage,caseNavigationRoles,Boolean(detail?.stage_move_open&&viewedStage===detail?.stage));
  const detailTab=resolveStageTab(requestedDetailTab|| (viewedStage==='Application'?'Borrower':'Stage'),viewedStageAccess);
  const stageHistory=history.filter(item=>item.from_stage===viewedStage||item.to_stage===viewedStage);
  const currentStageConfig=(productWorkflow.stages||[]).find(item=>item.code===viewedStage)
    || stageDefinitions.find(item=>item.code===viewedStage) || null;
  const configuredStageMenus=getConfiguredStageMenus(currentStageConfig);
  const stageMasterMenus=getConfiguredStageMenus(stageDefinitions.find(item=>item.code===viewedStage));
  const employmentRequired=(detail?.configuration?.fields||[]).some(field=>field?.key==='employer_name'&&field.required);
  const visibleStageMenus=viewedStageAccess.data?[...configuredStageMenus]:[];
  if(viewedStageAccess.data&&!visibleStageMenus.some(menu=>menu.screen_key==='Financial')&&viewedStage==='Application'&&employmentRequired){
    const financialMenu=stageMasterMenus.find(menu=>menu.screen_key==='Financial');
    if(financialMenu)visibleStageMenus.push(financialMenu);
  }
  const selectedDetailMenu=visibleStageMenus.find(item=>item.screen_key==='Custom'
    ? detailTab==='Custom'&&item.code===selectedCustomMenu
    : item.screen_key===detailTab);
  const visibleCustomSubmenus=selectedDetailMenu?.screen_key==='Custom'
    ? getConfiguredMenuSubmenus(selectedDetailMenu) : [];
  const activeCustomSubmenu=visibleCustomSubmenus.find(item=>item.code===customSubTab)||visibleCustomSubmenus[0]||null;
  const selectedMenuSubmenu=selectedDetailMenu&&getConfiguredMenuSubmenus(selectedDetailMenu).find(item=>
    selectedDetailMenu.screen_key==='PSR'?item.code===psrSubTab:selectedDetailMenu.screen_key==='Custom'?item.code===customSubTab:false);
  const caseSectionActiveId=detailTab==='Documents'&&!visibleStageMenus.some(menu=>menu.screen_key==='Documents')?'case-documents':detailTab==='Query'&&!visibleStageMenus.some(menu=>menu.screen_key==='Query')?'case-query':selectedDetailMenu
    ? selectedMenuSubmenu?`case-menu-${selectedDetailMenu.code}-${selectedMenuSubmenu.code}`:`case-menu-${selectedDetailMenu.code}`
    : 'applications';
  const caseSectionChildren=visibleStageMenus.flatMap(menu=>{
    const screen=menu.screen_key;
    if(screen==='Query'&&!queries.length)return [];
    const children=getConfiguredMenuSubmenus(menu);
    const icon=menu.icon||({Borrower:'employees',Guarantor:'employees',PSR:'checklist',Bureau:'audit',
      'Bank summary':'banks',Financial:'fees',Documents:'documents',Agreement:'documents',
      Disbursal:'charges',QC:'checklist',TAT:'calendar',Stage:'workflow',Custom:'register'})[screen]||'register';
    const selectMenu=submenu=>()=>{
      const registeredScreen=resolveCaseScreen(screen);
      if(!registeredScreen){setError(`Workflow tab “${menu.label}” has no registered case screen.`);return;}
      if(registeredScreen==='Query'){openQueries();return;}
      setDetailTab(registeredScreen);
      setSelectedCustomMenu(screen==='Custom'?menu.code:'');
      if(screen==='PSR'&&submenu)setPsrSubTab(submenu.code);
      if(screen==='Custom'&&submenu)setCustomSubTab(submenu.code);
    };
    if(children.length) return children.map(submenu=>({
      id:`case-menu-${menu.code}-${submenu.code}`,
      label:`${menu.label} · ${submenu.label}`,
      icon:submenu.icon||icon,
      onSelect:selectMenu(submenu),
    }));
    return [{id:`case-menu-${menu.code}`,label:screen==='Query'?menu.label+' ('+queries.filter(q=>q.status!=='CLEARED').length+')':menu.label,icon,onSelect:selectMenu(null)}];
  });
  if(viewedStageAccess.data&&!visibleStageMenus.some(menu=>menu.screen_key==='Documents')){
    caseSectionChildren.push({id:'case-documents',label:'Documents',icon:'documents',onSelect:()=>setDetailTab('Documents')});
  }
  if(queries.length&&!visibleStageMenus.some(menu=>menu.screen_key==='Query')){
    caseSectionChildren.push({id:'case-query',label:'Query ('+queries.filter(q=>q.status!=='CLEARED').length+')',icon:'query',onSelect:openQueries});
  }
  useEffect(()=>{
    if(!number||!detail||!viewedStageAccess.data)return;
    if([...commonCaseTabs,'Evidence','Query','Stage'].includes(detailTab))return;
    if(!detailTab && defaultCaseDetailScreen(viewedStage)==='Stage'){setDetailTab('Stage');return;}
    if(!visibleStageMenus.length){
      if(viewedStage!=='Application' && (!detailTab||detailTab==='Borrower'))setDetailTab('Stage');
      return;
    }
    const configured=visibleStageMenus.find(item=>item.screen_key==='Custom'
      ?detailTab==='Custom'&&item.code===selectedCustomMenu
      :item.screen_key===detailTab);
    if(configured)return;
    const first=visibleStageMenus[0];
    const firstSubmenu=getConfiguredMenuSubmenus(first)[0];
    const defaultScreen=defaultCaseDetailScreen(viewedStage,first?.screen_key);
    setDetailTab((defaultScreen||first.screen_key)==='Query'?'Borrower':defaultScreen||first.screen_key);
    setSelectedCustomMenu(first.screen_key==='Custom'?first.code:'');
    if(firstSubmenu&&first.screen_key==='PSR')setPsrSubTab(firstSubmenu.code);
    if(firstSubmenu&&first.screen_key==='Custom')setCustomSubTab(firstSubmenu.code);
  },[number,detail?.product_code,viewedStage,detailTab,selectedCustomMenu,visibleStageMenus.length]);
  const configuredSteps=(currentStageConfig?.steps||[]).filter(step=>!Array.isArray(step.applicable_products)||step.applicable_products.includes(detail?.product_code));
  const stepDefinitions=configuredSteps.length
    ? configuredSteps.slice().sort((a,b)=>a.sort_order-b.sort_order)
    : (stageSubstages[viewedStage]||[]).map((label,index)=>({code:label.toLowerCase().replaceAll(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,''),label,sort_order:index+1,owner_role:'OPS',mandatory:true,parallel:false}));
  const currentStepIndex=stepDefinitions.findIndex(step=>step.label===detail?.sub_stage);
  const stagePosition=stages.indexOf(viewedStage);
  const currentStagePosition=stages.indexOf(detail?.stage);
  const getStepStatus=(step,index)=>{
    if(stagePosition<currentStagePosition)return 'Completed';
    if(stagePosition>currentStagePosition)return 'Pending';
    if(index<currentStepIndex)return 'Completed';
    if(detail?.status==='Rework Required'&&index===currentStepIndex)return 'Rework';
    if(queries.some(item=>item.status==='OPEN')&&index===currentStepIndex)return 'Query Raised';
    if(index===currentStepIndex)return 'In Progress';
    return 'Pending';
  };
  const selectWorkflowStep=step=>{
    setViewedSubstage(step.label);setDetailTab(step.label==='PSR Upload'?'PSR':'Stage');
    setDocumentStage(viewedStage);setDocumentSubstage(step.label);
  };
  const notificationItems=[
    ...moveNotices.map(item=>({key:"move-"+item.id,title:"Stage Move",detail:item.message,time:item.created_at,moveNotice:item})),
    ...queries.filter(item=>item.status==='OPEN').map(item=>({key:'query-'+item.id,title:'Open query · '+item.subject,detail:'Assigned to '+item.assigned_role,time:item.created_at})),
    ...documents.filter(item=>item.review_status==='REJECTED').map(item=>({key:'document-'+item.id,title:'Document rejected · '+item.file_name,detail:item.review_remarks||item.stage+' / '+item.sub_stage,time:item.reviewed_at||item.uploaded_at})),
  ].sort((a,b)=>String(b.time||'').localeCompare(String(a.time||'')));
  const applicationAudit=[
    ...history.map(item=>({key:'movement-'+item.id,time:item.created_at,actor:'Employee '+item.actor_id,action:`Moved ${item.from_stage}${item.from_sub_stage?' / '+item.from_sub_stage:''} → ${item.to_stage}${item.to_sub_stage?' / '+item.to_sub_stage:''}`,detail:item.remarks||`${item.from_status||''} → ${item.to_status||''}`})),
    ...Object.entries(sections).filter(([,item])=>item.updated_at).map(([code,item])=>({key:'section-'+code,time:item.updated_at,actor:'Employee '+item.updated_by,action:'Saved section · '+code.replaceAll('_',' '),detail:item.completion_status})),
    ...documents.flatMap(item=>[{key:'upload-'+item.id,time:item.uploaded_at,actor:'Employee '+item.uploaded_by,action:'Uploaded · '+item.file_name,detail:item.stage+' / '+item.sub_stage},...(item.reviewed_at?[{key:'review-'+item.id,time:item.reviewed_at,actor:'Employee '+item.reviewed_by,action:'Document '+item.review_status.toLowerCase()+' · '+item.file_name,detail:item.review_remarks||item.category}]:[])]),
  ].sort((a,b)=>String(b.time||'').localeCompare(String(a.time||'')));
  const activeSubstage = viewedStage && detail
    ? (isRetiredLoginFeeStep(viewedSubstage)?'Sales Submission':viewedSubstage) || (viewedStage === effectiveCaseStage ? currentCaseSubstage : stageSubstages[viewedStage]?.[0])
    : '';
  const isCurrentSubstage = Boolean(detail && viewedStage === effectiveCaseStage &&
    activeSubstage?.toLowerCase() === currentCaseSubstage?.toLowerCase());
  const canSubmitApplication = (session?.entry_branches?.includes(branch) ?? true) || session?.access_admin ||
    (session?.role_codes||[]).some(role=>['ADMIN','SUPER_ADMIN'].includes(role));
  const showSalesSubmissionAction = String(effectiveCaseStage||'').trim().toLowerCase()==='application' &&
    String(activeSubstage||'').trim().toLowerCase()==='sales submission' && canSubmitApplication;
  const readinessState=applicationReadinessState(readinessResult,readinessError);
  const salesReadiness = readinessState.items;
  const canSubmitFromReadiness=readinessState.canSubmit;
  const summaryProductName=detail?.product_name||detail?.product_code||detail?.product_configuration?.product_name||detail?.product_fields?.product_name||'Not recorded';
  const summaryAmount=detail?.requested_amount??detail?.amount??detail?.product_fields?.requested_amount;
  const summaryTenure=detail?.tenure_months??detail?.product_fields?.tenure_months;
  const allDashboardRows=mergeDashboardRows(cases,applicationLeads);
  const dashboardMatchingCases=allDashboardRows.filter(row=>(!session?.global_los_visibility||!globalBranchFilter||Number(row.branch_id)===Number(globalBranchFilter))).filter(row=>(!productFilter||row.product_code===productFilter)&&(!subProductFilter||row.sub_product_code===subProductFilter));
  const visible=dashboardMatchingCases.filter(row=>inPeriod(row,period)).filter(row=>(!stage||row.stage===stage)&&
    matchesDashboardMetric(row,registerMetric)&&(!subStageFilter||row.sub_stage===subStageFilter)&&
    [row.application_number,row.id,row.loan_number,row.customer_code,row.customer_name,row.product_code,row.stage,row.sub_stage].some(value=>String(value||'').toLowerCase().includes(search.trim().toLowerCase())));
  const openDashboardMetric=(label,choice)=>{
    const target=stages.find(name=>name===label)||(['Pre-Sanction Credit'].includes(label)?'Pre-Sanction':'');
    setPeriod(choice);setStage(target);setSubStageFilter('');setRegisterMetric(label);setSearch('');setPage('register');
  };
  const lastUpdated = row => formatDate(row.created_at);
  const caseLink = row => '?branch=' + (row.branch_id||branch) + '&case=' + encodeURIComponent(row.application_number);
  const leadCaseLink = row => '?branch=' + (row.branch_id||branch) + '&application_lead=' + encodeURIComponent(row.id);
  const permissionSet=new Set(session?.permissions||[]);
  const allowed=(permission,fallback=false)=>permissionSet.has('*')||permissionSet.has(permission)||Boolean(fallback);
  const adminNavGroups=[
    {title:'Workspace',items:[['Dashboard','dashboard',null,true],{label:'Application',icon:'application_stage',children:[['Application register','register',null,true],['Project checklist','checklist',null,true],['Lead registration','application_stage',null,true]]}]},
    ...(session?.access_admin?[{title:'Organisation',items:[['Branches','organization','org.branch.read',false,'Branches'],['Employees','organization','org.employee.read',false,'Employees'],['Teams','organization','org.employee.manage',false,'Teams'],['Roles & Permissions','organization','org.role.read',false,'Roles & permissions']]}]:[]),
    ...((session?.access_admin||session?.policy_admin)?[{title:'Products',items:[['Products','products','product.read',session?.access_admin||session?.policy_admin,'Products'],['Charges','products','charge.read',session?.access_admin||session?.policy_admin,'Charges'],['Documents','products','document.read',session?.access_admin||session?.policy_admin,'Documents'],['Policies','policies','policy.read',session?.policy_admin,'Policies'],['Loan number formats','loan_number_master','los.workflow.manage',session?.role_codes?.includes('SUPER_ADMIN'),'loan_number_master']]}]:[]),
    ...(session?.access_admin?[{title:'Vendors & Partners',items:[['Vendors','support_master','masters.vendor.read',true,'vendors'],['Banks','support_master','masters.bank.read',true,'banks'],['Lenders','support_master','masters.lender.read',true,'lenders']]},
      {title:'Geography',items:[['States','support_master','masters.geography.read',true,'states'],['Cities','support_master','masters.geography.read',true,'cities'],['Pincodes','support_master','masters.geography.read',true,'pincodes'],['Branch serviceability','support_master','masters.geography.read',true,'branch_serviceability']]},
      {title:'Support',items:[['Reason Codes','support_master','masters.reason.read',true,'reason_codes'],['Notification Templates','support_master','notification.template.read',true,'notification_templates'],['Holiday Calendar','support_master','masters.calendar.read',true,'holidays'],['Weekly Offs','support_master','masters.calendar.read',true,'weekly_offs'],['Working Hours','support_master','masters.calendar.read',true,'working_hours']]},
      {title:'Screening',items:[['Negative list','support_master','masters.screening.read',true,'negative_list']]},
      {title:'Governance',items:[['Pending Approvals','audit','approval.read',session?.can_check_approvals,'approvals'],['Audit Log','audit','audit.read',session?.policy_admin||session?.can_check_approvals,'audit']]},
      {title:'Settings',items:[['Settings','settings','settings.read',true,'settings'],['Employee access','access','org.employee.manage',true,'access'],['Workflow master','workflow','los.workflow.manage',true,'workflow'],['Bulk upload','organization','org.bulk.manage',true,'Excel import']]}]:[]),
    ...(testingToolsAvailable&&session?.role_codes?.includes('SUPER_ADMIN')?[{title:'Developer tools',items:[['Developer tools','developer_tools',null,true,'developer_tools']]}]:[])
  ].map(group=>({...group,items:group.items.filter(item=>Array.isArray(item)?(!item[2]||allowed(item[2],item[3])):item.children.some(([, ,permission,fallback])=>!permission||allowed(permission,fallback)))})).filter(group=>group.items.length);
  const settingsGroups=adminNavGroups.filter(group=>group.title!=='Workspace'&&group.title!=='Screening');
  const selectAdminPage=(target,screen)=>{if((target!==page||(screen&&screen!==adminScreen))&&!canLeaveDraft())return false;if(screen)setAdminScreen(screen);setPage(target);setOptions(null);setStage('');setRegisterMetric('');setPeriod('All dates');setSearch('');return true;};

  const navRecord = row => Array.isArray(row)
    ? {label:row[0],target:row[1],permission:row[2],fallback:row[3],screen:row[4]}
    : row;
  const navChild = row => {
    const item=navRecord(row);
    return {id:`${item.target}-${item.screen||item.label}`,label:item.label,icon:ADMIN_ITEM_ICONS[item.screen]||ADMIN_ITEM_ICONS[item.label]||item.target,
      onSelect:()=>{if(!selectAdminPage(item.target,item.screen))return false;setProductFilter('');setSubProductFilter('');return true;}};
  };
  const groupItems=(...titles)=>adminNavGroups.filter(group=>titles.includes(group.title)).flatMap(group=>group.items.map(navChild));
  const workspaceApplication=(adminNavGroups.find(group=>group.title==='Workspace')?.items||[]).find(item=>!Array.isArray(item));
  const workspaceApplicationChildren=(workspaceApplication?.children||[]).map(navChild);
  const globalNavItems=[
    {id:'dashboard',label:'Dashboard',icon:'dashboard',onSelect:()=>selectAdminPage('dashboard')},
    ...((session?.role_codes?.some(role=>['ADMIN','SUPER_ADMIN'].includes(role))||session?.allocation_manager)?[{id:'allocation',label:'Allocation',icon:'allocation',onSelect:()=>selectAdminPage('allocation')}]:[]),
    ...(!creditAnalystOnly?[{id:'leads',label:'Leads',icon:'leads',onSelect:()=>selectAdminPage('application_stage')}]:[]),
    {id:'applications',label:'Applications',icon:'applications',children:page==='application_stage'&&ribbonContext?.stageChip
      ? [{id:'application-stage-register',label:'Application register',icon:'register',onSelect:()=>openWorkspacePage('register')}]
      : number&&detail
        ? [...caseSectionChildren,{id:'application-register',label:'Application register',icon:'register',onSelect:()=>{if(!canLeaveDraft())return false;setPage('register');setDetailTab('');return true;}}]
      : workspaceApplicationChildren.filter(item=>item.id!=='application_stage')},
    {id:'masters',label:'Masters',icon:'masters',children:groupItems('Organisation','Products','Vendors & Partners','Geography','Support','Screening')},
    {id:'reports',label:'Reports',icon:'reports',onSelect:()=>selectAdminPage('register')},
    {id:'governance',label:'Governance',icon:'governance',children:groupItems('Governance')},
    {id:'settings',label:'Settings',icon:'settings',children:[{id:'settings_hub-settings_hub',label:'Settings home',icon:'settings',onSelect:()=>selectAdminPage('settings_hub')},...groupItems('Settings','Developer tools')]},
  ];
  const isCaseDetailPage=Boolean((page!=='organization'&&number&&detail)||(page==='application_stage'&&ribbonContext?.stageChip));
  const canReturnCase=Boolean((session?.role_codes||[]).some(role=>role==='SUPER_ADMIN'||role==='TEAM_MANAGER'||role.endsWith('_MANAGER'))||session?.allocation_manager);
  useEffect(()=>{
    try { const key=`ayodhya-sidebar:${session?.employee_code||'guest'}:${isCaseDetailPage?'case':'workspace'}`; const saved=localStorage.getItem(key); setSidebarCollapsed(saved==null?isCaseDetailPage:saved==='true'); }
    catch { setSidebarCollapsed(isCaseDetailPage); }
  },[session?.employee_code,isCaseDetailPage]);
  // Applications holds the configured case screens (including Financial).
  // Keep it visible in the case workspace so required fields remain reachable.
  const visibleGlobalNavItems=filterApplicationNavigation(globalNavItems, session?.role_codes||[], {
    allocationManager:session?.allocation_manager, accessAdmin:session?.access_admin,
    policyAdmin:session?.policy_admin, testingToolsAvailable,
  });
  const caseStageIndex=caseWorkflowStages.findIndex(item=>item.code===effectiveCaseStage);
  const caseWorkflowItems=caseWorkflowStages.map((stageItem,index)=>{
    const current=index===caseStageIndex;
    const locked=index>caseStageIndex;
    const access=caseStageAccess(stageItem.code,caseNavigationRoles,Boolean(detail?.stage_move_open&&stageItem.code===detail?.stage));
    const stepRows=(stageItem.steps||[]).filter(step=>!Array.isArray(step.applicable_products)||step.applicable_products.includes(detail?.product_code)).slice().sort((a,b)=>a.sort_order-b.sort_order);
    const stepStatus=(step)=>stageItem.code==='Pre-Ops'
      ? detail?.preops_step_state?.[step.label]
      : detail?.step_state?.[step.label];
    const completed=stepRows.length>0&&stepRows.every(step=>stepStatus(step)==='Completed');
    return {id:`stage-${stageItem.code}`,label:stageItem.label||stageItem.code,icon:'stage',number:stageItem.sort_order||index+1,
      status:current?'current':locked?'locked':completed?'completed':'rework',
      selected:viewedStage===stageItem.code,navigationDisabled:!access.navigate,disabledReason:locked?'Complete the earlier workflow stages first.':!access.navigate?'This stage is not available to your role.':undefined,
      onToggle:()=>openWorkflowStage(stageItem.code),
      children:stepRows.map((step,stepIndex)=>{
        const storedStatus=stepStatus(step);
        const status=storedStatus==='Needs Redo'?'Needs Redo':storedStatus==='Completed'?'Completed':storedStatus==='Pending Review'?'Pending Review':locked?'Pending':
          (current&&step.label===currentCaseSubstage?'In Progress':index<caseStageIndex?'Not verified':'Pending');
        const targetTab=stageItem.code==='Credit'?'Stage':({'Application Entry':'Borrower','Documents Upload':'Documents','PSR Upload':'PSR','Sales Submission':'Stage'})[step.label]||'Stage';
        return {id:`step-${stageItem.code}-${step.code||stepIndex}`,label:step.label,status,locked:locked||!access.operations,disabledReason:locked?'Complete earlier stages first.':!access.operations?'This step is not available to your role.':undefined,
          active:current&&step.label===currentCaseSubstage,
          onSelect:()=>{if(locked||!access.operations)return;setSectionDraft({});setFieldErrors({});setViewedSubstage(step.label);inspectStage(stageItem.code);setDetailTab(targetTab);setDocumentStage(stageItem.code);setDocumentSubstage(step.label);}};
      })};
  });
  caseWorkflowItems.push({id:'application-history',label:'Application history',icon:'history',dialog:true,active:historyPopup,onSelect:()=>setHistoryPopup(true)});
  const activeGlobalNavId=page==='organization'?'masters':page==='dashboard'?'dashboard':page==='application_stage'?(ribbonContext?.stageChip?'applications':'leads'):number&&detail?caseSectionActiveId:page==='register'?'register-register':page==='checklist'?'checklist-checklist':
    page==='allocation'?'allocation':['products','policies','organization','support_master','loan_number_master'].includes(page)?'masters':page==='audit'?'governance':
    page==='settings_hub'?'settings_hub-settings_hub':['settings','access','workflow','developer_tools'].includes(page)?'settings':null;
  const globalTitle=page==='application_stage'&&ribbonContext?.title?ribbonContext.title:number&&detail&&isCaseDetailPage
    ?`Applications  ›  ${detail.application_number||number}  ›  ${activeSubstage||detail.sub_stage||'Application details'}`
    :({dashboard:'Dashboard',allocation:'Allocation',register:'Applications',application_stage:'Leads',checklist:'Project checklist',settings_hub:'Settings',settings:'Settings',workflow:'Settings › Workflow master',developer_tools:'Settings › Developer tools',products:'Masters › Products',loan_number_master:'Masters › Loan number formats',policies:'Masters › Policies',organization:`Masters › ${adminScreen}`,support_master:`Masters › ${adminScreen==='negative_list'?'Screening':adminScreen}`,access:'Settings › Employee access',audit:`Governance › ${adminScreen}`})[page]||'Ayodhya Finance';

  const goGlobalSearch=event=>{
    event?.preventDefault?.();
    if(!globalSearch.trim()||!canLeaveDraft())return false;
    replaceBranchRoute(branch);setRibbonContext(null);setDetailTab('');setOptions(null);
    setSearch(globalSearch.trim());setPage('register');setRegisterMetric('');setStage('');
    setPeriod('All dates');setSubStageFilter('');setProductFilter('');setSubProductFilter('');
    return true;
  };

  const switchWorkspaceBranch=value=>{
    const next=Number(value);
    if(next===Number(branch)||!session?.branches?.includes(next)||!canLeaveDraft())return false;
    replaceBranchRoute(next);setBranch(next);setRibbonContext(null);return true;
  };
  const branchChoices=()=>session?.branches.map(id=><option key={id} value={id}>{session?.branch_options?.find(item=>item.id===id)?.name||`Branch ${id}`}</option>);

  async function signOut() {
    if(!canLeaveDraft())return;
    try {
      await request('/logout', {});
      localStorage.removeItem('employee');
      setSession(null);
      setBranch(undefined);
    } catch (failure) {setError(failure.message);}
  }

  async function openEntry() {
    setError('');
    try {const data=await request(base + '/entry-options'); setOptions(data); setSelectedProduct(String(data.products[0]?.id || ''));}
    catch (failure) {setError(failure.message);}
  }

  const directStageRoles={'Pre-Sanction':['PRESANCTION'],Sanction:['SANCTION'],'Post-Ops':['POSTOPS'],'QC':['QC'],'Disbursal':['DISBURSEMENT']};
  const directCorrectionStage=Boolean(directStageRoles[detail?.stage]);
  const canDirectCorrection=Boolean(detail?.can_request_data_change&&directStageRoles[detail?.stage]?.some(role=>caseNavigationRoles.includes(role)));
  const editingCurrent=Boolean(canDirectCorrection&&directEdit?.number===number&&directEdit.stage===detail?.stage&&directEdit.step===detail?.sub_stage);
  function directFor(code) {
    return editingCurrent&&(directEdit.code===code&&!(code==='employment_income'&&detailTab==='Bank accounts')||directEdit.code==='bank_accounts'&&code==='employment_income'&&detailTab==='Bank accounts');
  }
  function viewedApplicationAccess(code) {
    if(directFor(code))return {editable:true,reason:''};
    if(directCorrectionStage) return {editable:false,reason:'Request a change to edit with customer OTP.'};
    return applicationSectionEditAccess(code,detail,caseNavigationRoles,session?.employee_id);
  }
  function correctionControls(code, access) {
    return access.editable && !directFor(code) && !["agreement","disbursement","qc","deviation"].includes(code) ? <label className="field-wide">Reason for change<input name="change_reason" minLength={3} maxLength={500} required={detail.stage!=="Application"||Boolean(Object.keys(sections[code]?.payload||{}).length)}/>{fieldErrors.change_reason&&<small className="field-error" role="alert">{fieldErrors.change_reason}</small>}</label> : null;
  }
  function requestCorrection(code) {
    if(!correctionAvailable || ['agreement','disbursement','qc','deviation'].includes(code)) return null;
    return <button type="button" className="secondary" aria-haspopup="dialog" onClick={()=>openCorrectionRequest(code)}>Edit with customer OTP</button>;
  }
  async function correctionOtp(code,payload){
    if(directFor(code)&&correctionProof.current)return {customer_otp:correctionProof.current};
    if(!directFor(code)&&!requiresCustomerEditOtp(detail,code,sections[code]?.payload||{},payload)) return {};
    if(detail.customer_edit_otp_mode!=='TEST') throw new Error('Customer OTP verification is not configured.');
    const otp=await customerEditOtp.ask();
    return otp===null?null:{customer_otp:otp};
  }
  function correctionSaveFields(code,reason){
    return directFor(code)?{correction_intent:true,change_reason:directEdit.reason}:{change_reason:reason};
  }
  function finishDirectCorrection(code){
    if(directFor(code)){correctionProof.current=null;setDirectEdit(null);inspectStage('');setViewedSubstage('');setDetailTab('Stage');notify('success','Correction saved. The workflow was updated for fresh review.');}
  }
  async function saveSection(event, code) {
    event.preventDefault(); setError('');
    const form=event.currentTarget;
    const payload = Object.fromEntries(new FormData(form));
    const change_reason=payload.change_reason; delete payload.change_reason;
    const completion_status=event.nativeEvent.submitter?.value||'COMPLETE';
    if(code==='bureau'){
      const errors=validateBureauSection(payload,completion_status);
      setFieldErrors(errors);
      if(Object.keys(errors).length){
        window.setTimeout(()=>document.getElementById(`field-${Object.keys(errors)[0]}`)?.focus(),80);
        return;
      }
    }
    if(code==='employment_income'){
      payload.salary_account=salaryAccountSaveValue(payload.salary_account,sections[code]?.payload?.salary_account);
      setFieldErrors({});
      if(completion_status==='COMPLETE'){
        const missing=REQUIRED_EMPLOYMENT_FIELDS.filter(key=>!String(payload[key]??'').trim());
        if(missing.length){
          const errors=Object.fromEntries(missing.map(key=>[key,`${EMPLOYMENT_FIELD_LABELS[key].label} is required.`]));
          setFieldErrors(errors);
          window.setTimeout(()=>document.getElementById(`field-${missing[0]}`)?.focus(),100);
          return;
        }
        if(salaryAccountChoice(payload.salary_account)!=='Yes'){
          setFieldErrors({salary_account:'A salary bank account must be available to complete this section.'});
          window.setTimeout(()=>document.getElementById('field-salary_account')?.focus(),100);
          return;
        }
      }
    }
    setBusy(true);
    try {
      const otp=await correctionOtp(code,payload);if(otp===null)return;
      await request(base + '/cases/' + encodeURIComponent(number) + '/sections/' + code,
        {payload, completion_status, ...correctionSaveFields(code,change_reason),...otp}, 'PUT');
      finishDirectCorrection(code);await load(); setSectionDraft({});
    } catch (failure) {
      const mapped=mapApplicationFieldErrors(failure);
      const errors=code==='employment_income'?financialFieldErrors(failure.message):{};
      const combined={...mapped,...errors};
      if(Object.keys(combined).length){setFieldErrors(combined);setError(applicationErrorToast(combined));window.setTimeout(()=>form.querySelector(`[name="${CSS.escape(Object.keys(combined)[0])}"]`)?.focus()||document.getElementById(`field-${Object.keys(combined)[0]}`)?.focus(),100);}
      else setError(failure.message);
    } finally {setBusy(false);}
  }

  async function uploadEvidence(event) {
    event.preventDefault(); setBusy(true); setError(''); setFieldErrors({});
    const form = event.currentTarget;
    try {
      const body=new FormData(form);
      if(directFor('customer_documents')||detail?.document_correction_otp_required&&['Application','Pre-Ops','Credit','PSR','Guarantor'].includes(body.get('stage'))){
        const otp=await correctionOtp('customer_documents',{document_upload:true});if(otp===null)return;
        if(otp.customer_otp)body.set('customer_otp',otp.customer_otp);
        if(directFor('customer_documents')){body.set('correction_intent','true');body.set('change_reason',directEdit.reason);}
      }
      await uploadAndResetForm(form,'/api' + base + '/cases/' + encodeURIComponent(number) + '/documents',{body,fallback:'Document upload failed. Check the document and try again.'});
      finishDirectCorrection('customer_documents');setDocumentSubstage(''); await load(); setAppNotice(detail?.stage==='Credit'?'Document uploaded. Return to Pre-Ops for review.':'Document uploaded successfully.');
    } catch (failure) {setFieldErrors(mapApplicationFieldErrors(failure));setError(failure.message);} finally {setBusy(false);}
  }

  async function reviewEvidence(id, review_status) {
    setBusy(true); setError('');
    let reason_code, remarks;
    if(review_status==='REJECTED'){
      reason_code=window.prompt('Enter active document rejection reason code from Masters');
      if(!reason_code)return;
      remarks=window.prompt('Explain why this document needs re-upload');
      if(!remarks)return;
    }
    try {await request(base + '/cases/' + encodeURIComponent(number) + '/documents/' + id,
      {review_status, reason_code, remarks: remarks || 'Verified in LOS'}, 'PATCH'); await load();}
    catch (failure) {setError(failure.message);} finally {setBusy(false);}
  }

  async function workflowAction(action, values) {
    setBusy(true); setError('');
    try {await request(base + '/cases/' + encodeURIComponent(number) + '/workflow-action?action=' + action, values); await load();}
    catch (failure) {setError(failure.message);} finally {setBusy(false);}
  }
  function openWorkspacePage(target) {
    if(!canLeaveDraft())return false;
    const params=new URLSearchParams();if(branch)params.set('branch',String(branch));
    window.history.replaceState({},'',location.pathname+(params.size?'?'+params.toString():''));
    setPage(target);return true;
  }

  const sectionDefinitions = {
    Borrower: ['borrower', [
      ['full_name','Borrower full name','text'],['mobile','Mobile number','tel'],['email','Email address','email'],['customer_type','Customer type','select',['INDIVIDUAL','BUSINESS']],
      ['date_of_birth','Date of birth / incorporation','date'],['pan','PAN','text'],['current_address','Current address','textarea'],
      ['current_pincode','Current pincode','text'],['permanent_address','Permanent address','textarea'],['permanent_pincode','Permanent pincode','text'],
      ['aadhaar_last_four','Aadhaar last 4 digits','text'],['occupation','Occupation / business activity','text']]],
    Financial: ['employment_income', [
      ['employer_name','Employer name','text'],['employer_type','Employer type','text'],['designation','Designation','text'],
      ['employment_since','Employed since','date'],['employee_id','Employee ID','text'],
      ['employment_type','Employment type','select',detail?.product_configuration?.fields?.find(field=>field.key==='employment_type')?.options||detail?.configuration?.fields?.find(field=>field.key==='employment_type')?.options||['Salaried']],
      ['gross_salary','Gross monthly salary (₹)','number'],['net_salary','Net salary (₹)','number'],['other_income','Other monthly income (₹)','number'],
      ['monthly_obligations','Existing monthly obligations (₹)','number'],['salary_bank_name','Salary bank account bank name','text'],
      ['salary_account','Salary bank account available','select',['Yes','No']]]],
    'Loan details': ['loan_details', [['purpose','Loan purpose','text'],['requested_amount','Requested amount (₹)','number'],['tenure_months','Tenure (months)','number'],['repayment_frequency','Repayment frequency','select',['Monthly','Quarterly','Bullet']],['existing_obligations','Existing monthly obligations (₹)','number']]],
    Guarantor: ['guarantor', [['full_name','Guarantor full name','text'],['mobile','Mobile number','tel'],['relationship','Relationship to borrower','text'],['pan_number','PAN','text'],['address','Address','textarea']]],
    'PSR Business': ['psr_business', [['business_name','Name of the business','text'],['business_type','Type of business','text'],['business_address','Address of business','text'],['address_proof_type','Proof submitted for business address','text'],['additional_proof_details','Other proof submitted','text'],['business_start_date','Business start date','date'],['current_premises','Current premises','text'],['premises_since','Current premises since','date'],['business_category','Business category','text'],['products_sold','Type of products sold','text'],['shop_area_sqft','Size of shop (sq ft)','number'],['employees','No. of employees','number'],['has_nameboard','Does the shop have a nameboard?','select',['Yes','No']],['stock_value','Value of stock seen (₹)','number'],['daily_sales','Daily sales amount (₹)','number'],['profit_margin','Profit margin (%)','number'],['approach_road','Details of approach road','text'],['distance_from_branch','Distance from branch (km)','number']]],
    'PSR Residence': ['psr_residence', [['residence_address','Address of residence','text'],['residence_proof_type','Proof submitted for residence address','text'],['residence_type','Current premises','select',['Owned','Rented','Family owned','Other']],['residing_since','Current premises since','date'],['family_members','No. of family members','number'],['household_income','Household monthly income (₹)','number'],['reference_name','Neighbour / reference name','text'],['reference_contact','Reference contact number','tel'],['distance_from_branch','Distance from branch (km)','number'],['observations','Field officer observations','textarea']]],
    'PSR Address': ['psr_address', [['address_type','Address type','select',['Business','Residence','Property']],['address','Full address','textarea'],['city','City / town','text'],['district','District','text'],['state','State','text'],['pincode','PIN code','text'],['latitude','Latitude','number'],['longitude','Longitude','number'],['visit_notes','Visit notes','textarea']]],
    'Bank summary': ['bank_summary', [['provider_status','Provider status','text'],['statement_period','Statement period','text'],['average_balance_3m','Average balance · 3 months (₹)','number'],['average_balance_6m','Average balance · 6 months (₹)','number'],['average_balance_12m','Average balance · 12 months (₹)','number'],['obligations','Detected monthly obligations (₹)','number'],['analyst_notes','Analyst notes','textarea']]],
    Bureau: ['bureau', [['provider_status','Provider status','text'],['bureau_reference','Bureau reference','text'],['score','CIBIL score','number'],['report_date','Report date','date'],['active_loans','Active loan count','number'],['overdue_amount','Overdue amount (₹)','number'],['analyst_notes','Analyst notes','textarea']]],
    Deviation: ['deviation', [['deviation_type','Deviation type','text'],['requested_exception','Requested exception','text'],['policy_reference','Policy reference','text'],['justification','Business justification','textarea'],['decision','Decision','select',['Pending','Approved','Declined']],['decision_remarks','Decision remarks','textarea']]],
    Agreement: ['agreement', [['sanction_terms_verified','Sanction terms verified','select',['Yes','No']],['kfs_verified','KFS verified','select',['Yes','No']],['consent_recorded','Customer consent recorded','select',['Yes','No']],['esign_reference','eSign reference / manual evidence','text'],['checklist_remarks','Checklist remarks','textarea']]],
    Disbursement: ['disbursement', [['beneficiary_name','Beneficiary name','text'],['bank_account_last_four','Beneficiary account last 4 digits','text'],['ifsc','IFSC','text'],['payment_mode','Payment mode','select',['NEFT','RTGS','IMPS','Other']],['maker_remarks','Maker remarks','textarea']]],
    QC: ['qc', [['identity_verified','Identity documents checked','select',['Yes','No']],['loan_documents_verified','Loan documents checked','select',['Yes','No']],['disbursement_verified','Disbursement evidence checked','select',['Yes','No']],['review_remarks','QC review remarks','textarea']]],
  };
  sectionDefinitions['Product details'] = ['product_details', (detail?.product_configuration?.fields || detail?.configuration?.fields || []).map(field=>[field.key,field.label,field.type,field.options])];
  const personalPsr=/personal|employee.loan/i.test(String(detail?.product_code||'')+' '+String(summaryProductName));
  const psrFormTab = personalPsr?'PSR Residence':({business:'PSR Business',residence:'PSR Residence',address:'PSR Address'})[psrSubTab];
  sectionDefinitions['Nominee and communication']=['communication',[['nominee_name','Nominee name','text'],['nominee_relation','Relationship','text'],['nominee_date_of_birth','Date of birth','date'],['nominee_mobile','Mobile','tel'],['nominee_address','Address','textarea'],['communication_language','Language','select',['English','Telugu']]]];
  const detailTabSection = detailTab === 'PSR' && psrFormTab ? psrFormTab :
    ({'Borrower':'Borrower','Product details':'Product details','Nominee and communication':'Nominee and communication','Guarantor':'Guarantor','Bureau':'Bureau','Bank summary':'Bank summary','Deviation':'Deviation','Agreement':'Agreement','Disbursal':'Disbursal','QC':'QC'}[detailTab]
      || (viewedStage === 'Application' && (!detailTab||detailTab==='Borrower') && !selectedDetailMenu ? 'Borrower' : null));
  const productFormConfig = options?.products?.find(item=>String(item.id)===String(selectedProduct))?.configuration || {};
  const creditEvidence=detail?.stage==='Credit';
  const creditEvidenceAccess=applicationSectionEditAccess('borrower',detail,caseNavigationRoles,session?.employee_id);
  const activeDocumentStage = creditEvidence ? (detailTab==='PSR'?'PSR':'Credit') : documentStage || (detailTab === 'PSR' ? 'PSR' : detailTab === 'Guarantor' ? 'Guarantor' : detailTab === 'Stage' ? viewedStage : detail?.stage || 'Application');
  const documentSubstages = detailTab==='Evidence' ? ['Query'] : activeDocumentStage === 'PSR' ? ['PSR Business','PSR Residence','PSR Address'] : activeDocumentStage === 'Guarantor' ? ['Guarantor'] : stageSubstages[activeDocumentStage] || [];
  const documentCategoryOptions = buildDocumentCategoryOptions({
    requiredDocuments:detail?.product_configuration?.required_documents||detail?.configuration?.required_documents||[],
    documentChecklist:[...(detail?.document_checklist||[]),...(!["Application","Pre-Ops","Credit","Pre-Sanction"].includes(activeDocumentStage)?(detail?.post_sanction_documents||[]):[])],
  });
  const documentCategoryDefault = defaultDocumentCategory({stage:activeDocumentStage,psrSubTab,detailTab,options:documentCategoryOptions});
  const evidenceParties=documentPartyOptions(sections.co_applicants_guarantors?.payload);
  useEffect(()=>{setDocumentPartyFilter('ALL');},[number]);
  const evidenceRows = detailTab === 'PSR'
    ? documents.filter(file=>file.stage==='PSR')
    : detailTab === 'Stage'
      ? documents.filter(file=>file.stage===viewedStage&&file.sub_stage?.toLowerCase()===activeSubstage?.toLowerCase())
      : detailTab === 'Evidence'
        ? documents.filter(file=>file.stage===activeDocumentStage&&file.sub_stage?.toLowerCase()==='query')
        : detailTab === 'Documents' && documentFilter === 'REJECTED'
          ? documents.filter(file=>file.review_status==='REJECTED')
          : documents;
  const visibleEvidence=detailTab==='Documents'?evidenceRows.filter(file=>evidenceForParty(file,documentPartyFilter)):evidenceRows;

  const caseAccessControl = isCaseDetailPage&&number&&detail&&caseViewOnly(detail,caseNavigationRoles,session?.employee_id)&&<CaseInfoPopup key={number} label="View-only access" title="View-only access" triggerClassName="case-view-only-status" dialogClassName="case-view-only-dialog" triggerContent={<><Eye size={17} aria-hidden="true"/><span className="case-view-only-preview">View-only access</span></>}><p>You can view this case. Decisions are made by the assigned authority role.</p></CaseInfoPopup>;
  const correctionAvailable=Boolean(number&&detail&&detail.stage_move_open&&directCorrectionStage&&['Pre-Ops','Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'].includes(detail.stage)&&!['Completed','Disbursed','Paid','Rejected','Cancelled','Declined','Lapsed','Expired'].includes(detail.status));
  const openCorrectionRequest=(section='')=>{setCorrectionCase({number,section});};
  const caseQueryControls = <div className="button-row">{detail&&number&&<StageMovePanel ref={stageMovePanelRef} key={detail.id} request={request} path={base+'/cases/'+encodeURIComponent(number)} record={detail} onUpdated={load} onNavigate={item=>{if(item.step){inspectStage(effectiveCaseStage);setViewedSubstage(item.step);setDetailTab('Stage');}else goToReadinessItem(item);}}/>}{queries.length>0&&<button type="button" className="secondary" onClick={()=>{setQueryActionError('');setQueryPopup(true);}}>Legacy queries ({queries.length})</button>}</div>;

  if (!session) return <LoginScreen restoringSession={restoringSession} busy={busy} notice={authNotice} onSignIn={signIn}/>;

  return <>
    <header className="topbar app-ribbon" inert={mobileOverlayOpen}>
      <button ref={mobileNavTrigger} className="ribbon-hamburger" type="button" aria-label="Open navigation" aria-controls="workspace-navigation" aria-expanded={mobileNavOpen} onClick={()=>setMobileDrawerOpen(true)}><SidebarIcon name="nav"/></button>
      <a href={location.pathname} className="wordmark"><img src={logo} alt="Ayodhya Finance" /><span>Ayodhya Finance</span></a>
      <EnterpriseNavbar items={visibleGlobalNavItems} page={isCaseDetailPage?'case':page} onNavigate={openWorkspacePage}/>
      <div className="top-tools">
        <button ref={mobileToolsTrigger} className="ribbon-tools-trigger" type="button" aria-label="Open workspace tools" aria-haspopup="dialog" aria-expanded={mobileToolsVisible} onClick={()=>setMobileToolsOpen(true)}><SidebarIcon name="search" size={18}/></button>
        <form className="ribbon-search" role="search" onSubmit={goGlobalSearch}><SidebarIcon name="search" size={16}/><input ref={desktopSearch} aria-label="Search workspace" placeholder="Search applications" value={globalSearch} onChange={event=>setGlobalSearch(event.target.value)}/></form>
        {(page==='dashboard'||page==='register')&&(session?.entry_branches?.includes(branch)??true)&&<button className="ribbon-create-button" type="button" onClick={openEntry}>+ New</button>}
        {!number && branch && <label className="branch-switch">Branch<select aria-label="Branch" value={session.global_los_visibility?globalBranchFilter:branch} onChange={event=>session.global_los_visibility?setGlobalBranchFilter(event.target.value):switchWorkspaceBranch(event.target.value)}>{session.global_los_visibility&&<option value="">All branches</option>}{branchChoices()}</select></label>}
        <details className="ribbon-notifications"><summary aria-label="Notifications" title="Notifications"><SidebarIcon name="notifications" size={18}/>{notificationItems.length>0&&<small>{notificationItems.length}</small>}</summary><div className="ribbon-notification-list">{notificationItems.length?notificationItems.slice(0,5).map(item=><div key={item.key}><strong>{item.title}</strong><span>{item.detail}</span>{item.moveNotice&&<a href={caseLink(item.moveNotice)} onClick={()=>request("/los/stage-move/notifications/"+item.moveNotice.id+"/read",{}).catch(()=>{})}>Open case</a>}</div>):<span>No new notifications</span>}</div></details>
        <details className="profile-menu"><summary aria-label={`Employee profile: ${session?.full_name||session?.employee_code||"Profile"}`}><span className="avatar" aria-hidden="true">{session?.employee_code?.slice(0, 2)||'AF'}</span><span className="profile-label">{session?.full_name||'Profile'}</span></summary>
          <div className="profile-popover"><strong>{session?.full_name||session?.employee_code}</strong><small>{(session?.role_codes||[]).join(', ')||'Employee'}</small><small>Branch · {branch||session?.branches?.[0]||'—'}</small><button onClick={signOut}>Sign out</button></div>
        </details>
      </div>
    </header>
    {mobileToolsVisible&&<div className="mobile-tools-backdrop" onMouseDown={event=>{if(event.target===event.currentTarget)closeMobileTools();}}>
      <section ref={mobileToolsRef} className="mobile-tools-dialog" role="dialog" aria-modal="true" aria-labelledby="mobile-tools-title" tabIndex={-1}>
        <div className="mobile-tools-heading"><h2 id="mobile-tools-title">Workspace tools</h2><button type="button" className="secondary" onClick={closeMobileTools}>Close</button></div>
        <form role="search" onSubmit={event=>{if(goGlobalSearch(event))closeMobileTools();}}>
          <label>Search workspace<input data-modal-initial-focus aria-label="Search workspace" placeholder="Search applications" value={globalSearch} onChange={event=>setGlobalSearch(event.target.value)}/></label>
          <button type="submit" className="accent" disabled={!globalSearch.trim()}>Search</button>
        </form>
        {!number&&branch&&<label>Branch<select aria-label="Branch" value={session.global_los_visibility?globalBranchFilter:branch} onChange={event=>{if(session.global_los_visibility){setGlobalBranchFilter(event.target.value);closeMobileTools();}else if(switchWorkspaceBranch(event.target.value))closeMobileTools();}}>{session.global_los_visibility&&<option value="">All branches</option>}{branchChoices()}</select></label>}
      </section>
    </div>}
    <div className={`branch-layout app-shell${sidebarCollapsed&&!mobileViewport?' admin-sidebar-collapsed':''}`}>
    {mobileNavOpen&&<button type="button" className="drawer-backdrop" aria-hidden="true" tabIndex={-1} onClick={closeMobileNavigation}/>}
    <aside ref={mobileNavRef} id="workspace-navigation" tabIndex={mobileNavOpen?-1:undefined} role={mobileNavOpen?'dialog':undefined} aria-label={mobileNavOpen?'Navigation':undefined} aria-modal={mobileNavOpen||undefined} inert={mobileViewport&&!mobileNavOpen} aria-hidden={mobileViewport&&!mobileNavOpen||undefined} className={`branch-sidebar admin-sidebar app-sidebar${mobileNavOpen?' drawer-open':''}`}><AccordionSidebar items={visibleGlobalNavItems} collapsed={sidebarCollapsed&&!mobileViewport} activeId={activeGlobalNavId} permissions={session?.permissions||[]} ariaLabel="Main navigation" onToggleCollapsed={toggleSidebar} mobileOpen={mobileNavOpen} onCloseMobile={closeMobileNavigation}/></aside>
    <main className="workspace" inert={mobileOverlayOpen}>
            <div className="ribbon-breadcrumb" aria-label="Page breadcrumb">{number&&detail&&isCaseDetailPage?<><span className="case-breadcrumb-path"><SidebarIcon name="dashboard" size={15}/> <span>LOS</span><span aria-hidden="true">›</span><span>Loan Applications</span><span aria-hidden="true">›</span><strong>{detail.application_number||number}</strong></span></>:<><span>{globalTitle}</span>{isCaseDetailPage&&ribbonContext?.stageChip&&<small>{ribbonContext.stageChip}</small>}</>}</div>
      {loadError?<LoadState error="Could not load the workspace." onRetry={load}/>:number&&!detail&&<LoadState pending/>}

      {session?.view_as&&<div className="view-as-banner" role="status">Viewing as {session.full_name} · testing only <button className="secondary" disabled={busy} onClick={exitViewAs}>Exit</button></div>}
      {page === 'allocation' && (session?.role_codes?.includes('SUPER_ADMIN')||session?.allocation_manager) ? <AllocationOverview request={request} session={session} onViewAs={enterViewAs} /> : page === 'settings_hub' ? <SettingsHub groups={settingsGroups} onSelect={(target,screen)=>{if(!selectAdminPage(target,screen))return false;setProductFilter('');setSubProductFilter('');return true;}} /> : page === 'developer_tools' && session?.role_codes?.includes('SUPER_ADMIN') && testingToolsAvailable ? <DeveloperTools request={request} session={session} /> : page === 'loan_number_master' && session?.role_codes?.includes('SUPER_ADMIN') ? <LoanNumberMaster request={request} session={session} /> : page === 'audit' && (session?.policy_admin||session?.can_check_approvals) ? <AuditApprovals request={request} mode={adminScreen==='approvals'?'approvals':'audit'} session={session} /> : page === 'support_master' && session?.access_admin && adminScreen==='negative_list' ? <ScreeningMaster request={request} session={session} /> : page === 'support_master' && session?.access_admin ? <MasterAdmin key={adminScreen} request={request} session={session} branch={branch} screen={adminScreen} /> : page === 'settings' && session?.access_admin ? <section className="admin-settings-page"><div className="page-heading"><div><span className="eyebrow">ADMINISTRATION</span><h1>Settings</h1><p>Session and workspace access information.</p></div></div><section className="panel admin-settings-card"><dl><div><dt>Employee</dt><dd>{session?.full_name} · {session?.employee_code}</dd></div><div><dt>Roles</dt><dd>{(session?.role_codes||[]).join(', ')||'—'}</dd></div><div><dt>Granted permissions</dt><dd>{(session?.permissions||[]).length} permission entries</dd></div><div><dt>Accessible branches</dt><dd>{session?.branches.map(id=>session?.branch_options?.find(item=>item.id===id)?.name||`Branch ${id}`).join(', ')||'—'}</dd></div></dl><button className="secondary" onClick={signOut}>Sign out</button></section></section> : page === 'checklist' ? <ProjectChecklist items={checklistItems} canEdit={checklistCanEdit} loading={checklistLoading} savingKey={checklistSaving} onSave={saveChecklistItem} /> : page === 'workflow' && session?.access_admin ? <WorkflowMaster request={request} data={workflowData} onSaved={setWorkflowData} setError={setError} session={session} /> : page === 'products' && (session?.access_admin||session?.policy_admin) ? <ProductMasters request={request} session={session} initialTab={adminScreen} /> : page === 'organization' && session?.access_admin ? <OrgMasters request={request} initialTab={adminScreen} /> : page === 'access' && session?.access_admin ? <EmployeeAccess key={branch} branch={branch} branches={session?.branch_options||[]} onBranchChange={next=>{replaceBranchRoute(next);setBranch(next);}} request={request} /> : page === 'policies' && session?.policy_admin ? <PolicyMaster request={request} session={session} /> : page === 'application_stage' ? <ApplicationStage request={request} branch={branch} session={session} onBranchChange={next=>{replaceBranchRoute(next);setBranch(next);}} onRibbonContext={setRibbonContext} initialLeadId={Number(new URLSearchParams(location.search).get('application_lead'))||null} /> : !branch ? <p>No active branch assigned. Contact your administrator to check the branch status, effective dates and employee assignment.</p> : number && detail?.product_configuration_unavailable ? <section className="panel">
        <div className="case-restricted-access-row"><h1>{detail.application_number}</h1>{caseAccessControl}</div>
        <p>{detail.customer_name} · {detail.branch_name||`Branch ${branch}`} · {detail.product_code}/{detail.sub_product_code||'STANDARD'}</p>
        <p>Current stage: <strong>{detail.stage} · {detail.status}</strong></p>
        <div className="view-as-banner" role="alert"><strong>Product configuration required — read only</strong><p>{detail.product_configuration_message}</p></div>
        <button type="button" className="secondary" onClick={load}>Retry after configuration approval</button>
        <button type="button" className="secondary" aria-haspopup="dialog" aria-expanded={historyPopup} onClick={()=>setHistoryPopup(true)}>Application history</button>
        {historyPopup&&<CaseHistoryPopup key={number} history={history} onClose={()=>setHistoryPopup(false)}/>}
      </section> : number ? detail && <>
        <section className="case-summary-strip enterprise-reference-summary" aria-label="Application summary">
          <div className="enterprise-case-identity">
            <h1 className="enterprise-case-title">Loan Application</h1>
          <button type="button" className="case-id-chip" title="Copy application number" onClick={async()=>{try{await navigator.clipboard.writeText(detail.application_number||number);setCopiedApplicationId(true);setTimeout(()=>setCopiedApplicationId(false),1400);}catch{setCopiedApplicationId(false);}}}>
            <span>Application ID</span><strong title={detail.application_number||number}>{detail.application_number||number}</strong><small>{copiedApplicationId?'Copied':'Copy'}</small>
          </button>

            <span className={`case-status-chip status-${String(detail.status||'').toLowerCase().replaceAll(/[^a-z0-9]+/g,'-')}`}>{detail.status}</span>
            <div className="enterprise-case-identifiers">{detail.customer_name&&<small className="enterprise-case-customer"><UserRound size={13} aria-hidden="true"/>{detail.customer_name}</small>}{detail.customer_code&&<small>Customer <strong>{detail.customer_code}</strong></small>}<small>Loan number{detail.loan_number_status==='VOID'?' · VOID':''} <strong>{detail.loan_number||'Not assigned'}</strong></small></div>
          </div>
          <div className="enterprise-case-metrics">
            <div className="case-summary-item"><Coins aria-hidden="true"/><span>Requested amount</span><strong title={formatIndianAmount(summaryAmount)}>{formatIndianAmount(summaryAmount)}</strong>{detail.product_fields?.sanctioned_amount!=null&&<small>Sanctioned {formatIndianAmount(detail.product_fields.sanctioned_amount)}</small>}</div>
            <div className="case-summary-item product-summary"><Tag aria-hidden="true"/><span>Product</span><strong title={`${displayName(summaryProductName)} · ${displayName(detail.sub_product_name||detail.sub_product_code||'Standard')}`}>{displayName(summaryProductName)}</strong><small>{displayName(detail.sub_product_name||detail.sub_product_code||'Standard')}</small></div>
            <div className="case-summary-item"><Landmark aria-hidden="true"/><span>Branch</span><strong>{detail.branch_name||detail.branch_name_snapshot||`Branch ${detail.branch_id||branch}`}</strong></div>
          </div>
          <div className="case-summary-tools" aria-label="Application tools">{caseAccessControl}<CaseInfoPopup label="More application details" title="Application details" triggerClassName="case-details-icon" dialogClassName="case-details-drawer" triggerContent={<SidebarIcon name="nav" size={15}/>}><CaseIdentityDetails detail={detail} borrower={sections.borrower?.payload}/><div className="case-info-details case-identity-extra"><span>SM / BM <strong>{detail.sourcing_employee_name_snapshot||detail.sourced_by_name||detail.sourced_by_user_name||'—'}{(detail.sourcing_employee_role_snapshot||detail.sourced_by_role)?' · '+(detail.sourcing_employee_role_snapshot||detail.sourced_by_role):''}</strong></span><span>Tenure <strong>{summaryTenure??'Not recorded'} months</strong></span><span>Stage <strong>{stageLabels[effectiveCaseStage]||effectiveCaseStage}</strong></span><span>Source <strong>{detail.source||'Not recorded'}</strong></span><span>Source name / code <strong>{detail.source_name_code||'—'}</strong></span><span>Created by <strong>{detail.created_by_name||detail.created_by||'—'}</strong></span><span>Created on <strong>{formatDate(detail.created_at)}</strong></span>
            {canManageSourcing&&<section className="application-sourcing-change">
              <strong>{detail.sourcing_employee_name_snapshot?'Change sourcing officer · SM / BM':'Assign sourcing officer · SM / BM'}</strong>
              {detail.sourcing_employee_name_snapshot&&<small>Current officer: {detail.sourcing_employee_name_snapshot} · {detail.sourcing_employee_role_snapshot||'SM/BM'}</small>}
              <form className="form-grid" onSubmit={saveSourcingChange}>
                <label>Active SM / BM<select required value={sourcingChange.employee_id} onChange={event=>setSourcingChange({...sourcingChange,employee_id:event.target.value})}><option value="">Choose officer</option>{sourcingEmployees.map(item=><option key={item.id} value={item.id}>{item.name} · {item.emp_code} · {item.role}</option>)}</select></label>
                {sourcingLoadError?<small className="sourcing-load-error" role="alert">{sourcingLoadError}</small>:!sourcingEmployees.length&&<div className="sourcing-empty-state"><small>No active SM / BM is assigned to this branch. Add one in Employee Access first.</small><button type="button" className="secondary" onClick={()=>selectAdminPage('access')}>Open Employee Access</button></div>}
                <label>Reason<input required minLength="3" maxLength="500" value={sourcingChange.reason} onChange={event=>setSourcingChange({...sourcingChange,reason:event.target.value})}/></label>
                <button className="accent" disabled={busy||!sourcingEmployees.length}>Save assignment</button>
                {sourcingNotice&&<small role="status">{sourcingNotice}</small>}
              </form>
            </section>}
          </div></CaseInfoPopup></div>
        </section>
        <div className="application-detail-layout enterprise-case-layout">
          <aside className="application-detail-menu">
            <CaseStageNavigation horizontal actions={caseQueryControls} items={caseWorkflowItems} position={<CurrentWorkflowPosition stage={stageLabels[effectiveCaseStage]||effectiveCaseStage} step={currentCaseSubstage} viewedStage={detailTab==='Stage'?(stageLabels[viewedStage]||viewedStage):undefined} viewedStep={detailTab==='Stage'?activeSubstage:undefined} actions={(detail.fee_breakup && !(detailTab==='Stage'&&['Sanction','Post-Ops','QC','Disbursal'].includes(viewedStage)) && (detail.fee_breakup_locked || detailTab==='Financial' || detailTab==='Agreement' || detailTab==='Disbursal' || (detailTab==='Stage' && ['Sanction','Disbursal'].includes(viewedStage))))?<CaseInfoPopup key={number+'-'+detailTab+'-'+viewedStage} icon={ReceiptText} label="Fee breakup" title={detail.fee_breakup_locked?'Fee breakup · Accepted at sanction':'Fee breakup · Current estimate'}>
          <div className="case-info-metrics"><div><small>Gross amount</small><strong>{formatIndianAmount(detail.fee_breakup.gross_sanctioned_amount||detail.requested_amount)}</strong></div><div><small>Net disbursal</small><strong>{formatIndianAmount(detail.fee_breakup.net_disbursal)}</strong></div></div>
          <div className="table-scroll"><table><thead><tr><th>Charge</th><th>Base</th><th>GST</th><th>Total</th></tr></thead><tbody>{(detail.fee_breakup.charges||[]).map((fee,index)=><tr key={`${fee.charge_code}-${index}`}><td>{displayName(fee.name||fee.charge_code)}</td><td>{formatIndianAmount(fee.base)}</td><td>{formatIndianAmount(fee.gst)}</td><td>{formatIndianAmount(fee.total)}</td></tr>)}</tbody><tfoot><tr><th>Total fees</th><td></td><td>{formatIndianAmount((detail.fee_breakup.charges||[]).reduce((sum,item)=>sum+Number(item.gst||0),0))}</td><th>{formatIndianAmount(detail.fee_breakup.total_fees||detail.fee_breakup.total_charges)}</th></tr></tfoot></table></div>
          <p className="muted-copy">EMI and interest are calculated on the sanctioned amount. APR on net disbursal: {detail.fee_breakup.apr_pct==null?'—':`${detail.fee_breakup.apr_pct}%`}</p>
        </CaseInfoPopup>:null}/>} activeId={detailTab==='Evidence'?`query-${viewedStage}`:`step-${viewedStage}-${stepDefinitions.find(step=>step.label===activeSubstage)?.code||''}`} permissions={session?.permissions||[]} employeeKey={session?.employee_code||'guest'} canReturn={false} canRequestCorrection={false} onOpenCorrection={correctionAvailable?openCorrectionRequest:undefined} onReturn={async (reason,target)=>{await request(`/los/allocation/return-to-previous/${detail.id}`,{reason,...target});await load();}}/>
          </aside>
          <div className="application-detail-content">
          <div className="application-content">
        <CaseStepTabs steps={viewedStageAccess.operations?(caseWorkflowItems.find(item=>item.id===`stage-${viewedStage}`)?.children||[]):[]} activeLabel={detailTab==='Stage'?activeSubstage:detailTab==='Borrower'&&viewedStage==='Application'?'Application Entry':detailTab==='Documents'&&viewedStage==='Application'?'Documents Upload':detailTab==='PSR'&&viewedStage==='Application'?'PSR Upload':undefined}/>
        {viewedStageAccess.data&&<nav className="case-data-tabs case-common-data-tabs" aria-label="Application data tabs">{commonCaseTabs.map(tab=><button key={tab} type="button" aria-pressed={detailTab===tab} aria-label={tab} title={tab} className={detailTab===tab?'accent':'secondary'} onClick={()=>{setSectionDraft({});setFieldErrors({});setDetailTab(tab);}}>{(()=>{const Icon=({Borrower:UserRound,'Co-applicants and guarantors':Users,Financial:Wallet,'Product details':Tag,Documents:FileText,Bureau:ShieldCheck,'Bank summary':Landmark,'Bank accounts':Landmark,'Nominee and communication':Users,PSR:ScrollText})[tab];return <><Icon size={16} aria-hidden="true"/><span>{({Borrower:'Customer','Co-applicants and guarantors':'Co-applicants','Product details':'Product','Nominee and communication':'Nominee'})[tab]||tab}</span></>;})()}</button>)}</nav>}
        {editingCurrent&&<section className="panel case-return-banner" role="status"><strong>Editing correction · {correctionSections.find(([code])=>code===directEdit.code)?.[1]}</strong><span>Reason: {directEdit.reason}. The case stays in its current stage until OTP-verified save succeeds. {directEdit.code==='loan_details'?'Open Loan details to edit requested terms.':''}</span><button type="button" className="secondary" onClick={()=>{correctionProof.current=null;setDirectEdit(null);setSectionDraft({});setFieldErrors({});}}>Cancel correction</button></section>}
        {detailTab==='Unavailable'&&<section className="panel" role="status"><h2>{stageLabels[viewedStage]||viewedStage}</h2><p>This workflow stage is assigned to another role. Select an available earlier stage or raise a query.</p></section>}
        {detail.data_rework?.outdated?.length>0&&<section className="panel case-return-banner" role="status"><strong>Outdated · redo before continuing</strong><ul>{detail.data_rework.outdated.map(label=><li key={label}>{label}</li>)}</ul><span>Last correction: {detail.data_rework.changes?.[0]?.reason}</span></section>}
        {detail.return_to_step&&<section className="panel case-return-banner" role="status"><strong>This case was returned for rework.</strong><span>Redo {detail.return_to_step.from_stage}{detail.return_to_step.from_step?` · ${detail.return_to_step.from_step}`:''} before continuing. Later steps are marked “Needs Redo”.</span><span>Reason: {detail.return_to_step.reason}</span></section>}
        {detail.fee_breakup_locked && ['Post-Ops','QC','Disbursal'].includes(detail.stage) && session?.review_roles?.some(([id,role])=>id===branch&&role==='SANCTION') && <details className="panel fee-breakup-change">
          <summary>Request a fee-breakup change · Maker-checker required</summary>
          <form className="form-grid" onSubmit={async event=>{event.preventDefault();const formElement=event.currentTarget;const form=new FormData(formElement);let actuals={};try{actuals=JSON.parse(String(form.get('actuals')||'{}'));}catch{setError('Actual charge amounts must be valid JSON.');return;}setBusy(true);setError('');try{const result=await request(base+'/cases/'+encodeURIComponent(number)+'/sanction-fee-breakup-change',{selected_options:String(form.get('selected_options')||'').split(',').map(item=>item.trim()).filter(Boolean),actuals,reason:String(form.get('reason')||'')});setAppNotice('Fee-breakup change sent for maker-checker approval · '+(result.request_id||result.id||'pending'));if(formElement.isConnected)formElement.reset();}catch(failure){setError(failure.message);}finally{setBusy(false);}}}>
            <label>Selected optional charge codes, comma separated<input name="selected_options" placeholder="INSURANCE_PREMIUM"/></label><label>Actual charge amounts as JSON<textarea name="actuals" rows="2" defaultValue="{}"/></label><label>Reason<textarea name="reason" minLength="3" maxLength="500" required/></label><button className="accent" disabled={busy}>Submit for approval</button>
          </form>
        </details>}

        {detailTab === 'Stage' && (['Credit','Pre-Sanction'].includes(viewedStage)
          ? <CreditWorkspace request={request} applicationId={detail.id} stage={viewedStage}
              step={activeSubstage} session={session} onUpdated={load}
              onNavigateStep={nextStep=>{setViewedSubstage(nextStep);inspectStage('Credit');setDetailTab('Stage');}} />
          : viewedStage==='Pre-Ops'
            ? <PreOpsWorkspace request={request} base={base} number={number} branch={branch} detail={detail} sections={sections} step={activeSubstage} session={session} onUpdated={load} queryRevision={queryRevision}/>
          : ['Sanction','Post-Ops','QC','Disbursal'].includes(viewedStage)
            ? <PostSanctionWorkspace key={detail.id} request={request} applicationId={detail.id} stage={viewedStage}
                step={activeSubstage} session={session} onUpdated={load} onOpenQueries={openQueries} queryRevision={queryRevision}
                canNavigateCurrent={caseStageAccess(effectiveCaseStage,caseNavigationRoles).operations}
                onNavigateStep={(nextStep,nextStage)=>{const target=nextStage||viewedStage;if(!caseStageAccess(target,caseNavigationRoles).operations)return;setViewedSubstage(nextStep);inspectStage(target);setDetailTab('Stage');}} />
          : <><section className="panel workflow">
          <div className="section-title"><div><span className="eyebrow">{stageLabels[viewedStage]||viewedStage}</span><h2>{activeSubstage}</h2></div><span className="status-pill">{isCurrentSubstage ? detail.status : viewedStage===detail.stage?'Not reached':stageHistory.length + ' updates'}</span></div>
          {!isCurrentSubstage && <p className="muted-copy">{viewedStage!==detail.stage&&stageHistory.length ? 'Movement recorded for this stage.' : 'No activity recorded for this sub-stage yet.'}</p>}
          {showSalesSubmissionAction && <>
            <section className="sales-readiness" aria-labelledby="sales-readiness-title">
              <div className="section-title"><div><span className="eyebrow">BEFORE SUBMISSION</span><h3 id="sales-readiness-title">Application readiness</h3></div><span className="status-pill">{readinessState.error?'Unavailable':`${readinessState.completed} / ${readinessState.required} complete`}</span></div>
              {readinessState.error&&<p className="field-error" role="alert">Readiness could not be confirmed. Submission is disabled. {readinessState.error}</p>}
              <ul>{salesReadiness.map(item=><li key={item.rule_code} className={item.done?'readiness-done':'readiness-missing'}>
                <span>{item.done?'Done':'Missing'} · {item.tab} · {item.label}</span>{!item.done&&<button type="button" className="text-button" onClick={()=>goToReadinessItem(item)}>Go to</button>}
              </li>)}</ul>
            </section>
            <GuardedAction className="accent" onClick={submitCase} disabled={busy||!canSubmitFromReadiness} reason={busy?'Submission is in progress.':readinessState.error?'Application readiness is unavailable. Resolve the readiness error before submitting.':'Complete the listed readiness requirements before submitting.'}>Submit to Pre-Ops <span aria-hidden="true">→</span></GuardedAction>
          </>}
        </section>
        {isCurrentSubstage && detail.stage === 'Sanction' && detail.status === 'Awaiting Decision' && session?.review_roles?.some(([id,role]) => id === branch && role === 'SANCTION') &&
          <form className="panel entry" onSubmit={async event => {
            event.preventDefault();
            const payload = Object.fromEntries(new FormData(event.currentTarget));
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
        {historyPopup&&<CaseHistoryPopup key={number} history={history} onClose={()=>setHistoryPopup(false)}/>}
        {customerEditOtp.popup}
        {['Co-applicants and guarantors','Bank accounts'].includes(detailTab)&&(()=>{
          const parties=detailTab==='Co-applicants and guarantors',code=parties?'co_applicants_guarantors':'employment_income',key=parties?'parties':'bank_accounts_json';
          const saved=sections[code]?.payload||{};let storedRows=saved[key]??(parties?normalizeApplicationParties(saved):[]);if(typeof storedRows==='string'){try{storedRows=JSON.parse(storedRows);}catch{storedRows=[];}}const rawRows=sectionDraft[key]??(Array.isArray(storedRows)?storedRows:[]);const rows=parties?rawRows:sortBankAccounts(rawRows);
          const access=viewedApplicationAccess(code);
          const fields=parties?[['full_name','Full name'],['mobile','Mobile'],['pan','PAN'],['relationship','Relationship'],['date_of_birth','Date of birth'],['current_address','Address']]:[['bank_name','Bank'],['account_last_four','Account last four'],['ifsc','IFSC'],['holder_name','Account holder']];
          return <section className="panel entry enterprise-customer-card"><div className="section-title"><h2>{detailTab}</h2>{!access.editable&&<CaseInfoPopup label="Read-only details" icon={Eye}><p>{access.reason}</p>{!detail.can_request_data_change&&detail.stage!=='Application'&&<p>Only the current assigned officer can request a correction.</p>}</CaseInfoPopup>}{requestCorrection(parties?code:'bank_accounts')}</div>{!Array.isArray(rows)||!rows.length?<p>No entries recorded.</p>:null}<form className="record-list-form" onSubmit={async event=>{event.preventDefault();setBusy(true);const change_reason=new FormData(event.currentTarget).get('change_reason');try{if(!parties&&!validBankSelection(rows))throw new Error('Choose the same single account for Primary Account and Amount to be Credited.');const payload={...saved,[key]:parties?rows:JSON.stringify(rows)};const otp=await correctionOtp(code,payload);if(otp===null)return;await request(base+'/cases/'+encodeURIComponent(number)+'/sections/'+code,{payload,completion_status:parties?'COMPLETE':'DRAFT',...correctionSaveFields(code,change_reason),...otp},'PUT');finishDirectCorrection(code);await load();setSectionDraft({});}catch(failure){setFieldErrors(mapApplicationFieldErrors(failure));setError(failure.message);}finally{setBusy(false);}}}>{Array.isArray(rows)&&rows.map((row,index)=><fieldset className="field-wide form-grid section-fields account-party-fields" key={row.party_id||index}><legend>{row.party_type||'Account'} {index+1}</legend>{parties&&<label>Party type<select disabled={!access.editable} value={row.party_type||'CO_APPLICANT'} onChange={e=>setSectionDraft({...sectionDraft,[key]:rows.map((r,i)=>i===index?{...r,party_type:e.target.value}:r)})}><option value="CO_APPLICANT">Co-applicant</option><option value="GUARANTOR">Guarantor</option></select></label>}{fields.map(([id,label])=><label key={id}>{label}<input type={id==='date_of_birth'?'date':'text'} required={parties&&id==='full_name'} disabled={!access.editable} name={parties?`party_${index}_${id}`:`bank_${index}_${id}`} value={row[id]||''} onChange={e=>setSectionDraft({...sectionDraft,[key]:rows.map((r,i)=>i===index?{...r,[id]:e.target.value}:r)})}/>{fieldErrors[`party_${index}_${id}`]&&<small className="field-error" role="alert">{fieldErrors[`party_${index}_${id}`]}</small>}</label>)}{!parties&&bankSelectionFields.map((field,i)=><label key={field}>{i===0?'Primary Account':'Amount to be Credited'}<select disabled={!access.editable} value={isSelected(row[field])?'Yes':'No'} onChange={e=>setSectionDraft({...sectionDraft,[key]:chooseBankAccount(rows,index,e.target.value)})}><option>No</option><option>Yes</option></select></label>)}</fieldset>)}{access.editable&&<button type="button" disabled={busy} title={busy?'Save in progress':undefined} onClick={()=>setSectionDraft({...sectionDraft,[key]:[...rows,parties?{party_id:globalThis.crypto?.randomUUID?.()||`party-${Date.now()}-${Math.random().toString(16).slice(2)}`,party_type:'CO_APPLICANT'}:{}]})}>{parties?'Add co-applicant or guarantor':'Add bank account'}</button>}{correctionControls(code,access)}{access.editable&&<button className="accent" disabled={busy||!Array.isArray(rows)||!rows.length} title={!access.editable?access.reason:!rows.length?'No recorded entries to edit.':undefined}>Save changes</button>}</form></section>;
        })()}
        {detailTabSection && (() => {
          const [code, fields] = sectionDefinitions[detailTabSection];
          const saved = sections[code]?.payload || {};
          const sectionAccess = viewedApplicationAccess(code);
          const showReadiness=code==='borrower'&&viewedStageAccess.data;
          const compactCustomer=code==='borrower'&&!sectionAccess.editable;
          const primaryCustomerKeys=['full_name','date_of_birth','occupation','email','mobile','customer_type'];
          const primaryCustomerFields=primaryCustomerKeys.map(key=>fields.find(field=>field[0]===key)).filter(Boolean);
          const renderField=([key,label,type,choices])=>{
                const initial = code==='product_details' ? detail.product_fields?.[key] : key==='full_name'&&code==='borrower' ? detail.customer_name : key==='mobile'&&code==='borrower' ? detail.customer_mobile : key==='email'&&code==='borrower' ? detail.customer_email : key==='customer_type'&&code==='borrower' ? detail.customer_type : key==='requested_amount' ? detail.requested_amount : key==='tenure_months' ? detail.tenure_months : '';
                const value = sectionDraft[key] ?? saved[key] ?? initial ?? '';
                const bureauBounds=code==='bureau'?({score:{min:300,max:900,step:1},active_loans:{min:0,max:50,step:1},overdue_amount:{min:0,step:'0.01'},report_date:{max:new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,10)}}[key]||{}):{};
                const clearError=()=>setFieldErrors(current=>{const next={...current};delete next[key];return next;});
                const changeValue=next=>{setSectionDraft({...sectionDraft,[key]:next});clearError();};
                return <label className={type==='textarea'?(code==='borrower'?'customer-address-field':key==='nominee_address'?'nominee-address-field':'field-wide'):''} key={key}>{label}{type==='textarea' ? <textarea id={'field-'+key} name={key} rows={code==='borrower'||key==='nominee_address'?2:undefined} value={value} disabled={!sectionAccess.editable} minLength={code==='bureau'&&key==='analyst_notes'?10:undefined} aria-invalid={Boolean(fieldErrors[key])} onChange={event=>changeValue(event.target.value)} /> : type==='select' ? <select id={'field-'+key} name={key} value={value} disabled={!sectionAccess.editable} aria-invalid={Boolean(fieldErrors[key])} onChange={event=>changeValue(event.target.value)}><option value="">Choose</option>{choices.map(choice=><option key={choice}>{choice}</option>)}</select> : <input id={'field-'+key} name={key} type={type} value={value} disabled={!sectionAccess.editable} {...(type==='number'?{step:'any'}:{})} {...bureauBounds} aria-invalid={Boolean(fieldErrors[key])} onChange={event=>changeValue(event.target.value)} />}{fieldErrors[key]&&<small className="field-error" role="alert">{fieldErrors[key]}</small>}</label>;
          };
          return <div className={showReadiness?'enterprise-reference-body':'enterprise-section-body'}><div className="enterprise-reference-main"><section className="panel entry enterprise-customer-card">
            <div className="section-title"><div><span className="eyebrow">APPLICATION DETAILS</span><h2>{code==='borrower'?<><UserRound size={19} aria-hidden="true"/> Customer Details</>:personalPsr&&code==='psr_residence'?'Residential Data':detailTabSection}</h2></div><div className="enterprise-customer-header-actions">{code==='borrower'&&<CaseInfoPopup label="Supporting Documents" icon={FileText} dialogClassName="case-wide-dialog" triggerContent={<><FileText size={16}/> Supporting Documents <span className="status-pill">{documents.length}</span></>}><CaseDocumentList files={documents} urlFor={file=>'/api'+base+'/cases/'+encodeURIComponent(number)+'/documents/'+file.id+'/download'}/></CaseInfoPopup>}<span className="status-pill">{sections[code]?.completion_status || 'Not entered'}</span>{!sectionAccess.editable&&<><CaseInfoPopup label={code==='borrower'?'Read-only customer details':'Read-only details'} icon={Eye} title={code==='borrower'?'Customer details access':'Details access'}><p>{sectionAccess.reason}</p>{!detail.can_request_data_change&&<p>Only the assigned officer can request a correction.</p>}</CaseInfoPopup></>}{requestCorrection(code)}</div></div>
            {(detailTab === 'Bureau' || detailTab === 'Bank summary') && <p className="integration-note">{detailTab === 'Bureau' ? 'CIBIL provider API is not connected yet. Values below are manual underwriting notes and are not a bureau response.' : 'Bank statement analysis API is not connected yet. Values below are manual underwriting notes and are not an automated account summary.'}</p>}

            <form className={`form-grid section-fields ${detailTab==='PSR'?'psr-fields':''}`} noValidate={code==='bureau'} onSubmit={event=>sectionAccess.editable?saveSection(event,code):event.preventDefault()}>
              {compactCustomer?primaryCustomerFields.map(renderField):fields.map(renderField)}
              {compactCustomer&&<details className="customer-extra-details"><summary>Address &amp; identity details</summary><div className="form-grid section-fields">{fields.filter(field=>!primaryCustomerKeys.includes(field[0])).map(renderField)}</div></details>}
              {correctionControls(code,sectionAccess)}{sectionAccess.editable&&<div className="form-actions"><button type="submit" value="DRAFT" disabled={busy||!sectionAccess.editable}>Save draft</button><button className="accent" type="submit" value="COMPLETE" disabled={busy||!sectionAccess.editable}>Complete {detailTabSection}</button></div>}
            </form>
          </section></div>{showReadiness&&<aside className="enterprise-reference-readiness"><ReadinessPanel result={readinessResult} error={readinessError} context={effectiveCaseStage!=='Application'?'Application requirements · current saved data':undefined} onNavigate={effectiveCaseStage==='Application'?goToReadinessItem:undefined}/></aside>}</div>;
        })()}
        {detailTab === 'Custom' && selectedDetailMenu && activeCustomSubmenu && (()=>{
          const code=`custom_${selectedDetailMenu.code.slice(7)}_${activeCustomSubmenu.code}`;
          const saved=sections[code]?.payload||{};
          const fields=activeCustomSubmenu.fields||[];
          return <section className="panel entry"><div className="section-title"><div><span className="eyebrow">{stageLabels[viewedStage]||viewedStage} · CUSTOM WORKFLOW</span><h2>{selectedDetailMenu.label} / {activeCustomSubmenu.label}</h2></div><span className="status-pill">{sections[code]?.completion_status||'Not entered'}</span></div>{viewedStage!==detail.stage&&<p className="integration-note">Read-only view: custom workflow data can be entered in the application’s current stage.</p>}{!fields.length&&<p className="muted-copy">No fields configured. Super Admin can add fields in Workflow master.</p>}<form className="form-grid section-fields" onSubmit={event=>saveSection(event,code)}>{fields.map(field=>{const value=sectionDraft[field.key]??saved[field.key]??'';return <label className={field.type==='textarea'?'field-wide':''} key={field.key}>{field.label}{field.type==='textarea'?<textarea name={field.key} required={field.required} disabled={viewedStage!==detail.stage} value={value} onChange={event=>setSectionDraft({...sectionDraft,[field.key]:event.target.value})}/>:<input name={field.key} type={field.type||'text'} required={field.required} disabled={viewedStage!==detail.stage} value={value} onChange={event=>setSectionDraft({...sectionDraft,[field.key]:event.target.value})}/>}</label>})}{fields.length>0&&<button className="accent" disabled={busy||viewedStage!==detail.stage}>Save {activeCustomSubmenu.label}</button>}</form></section>;
        })()}
        {detailTab === 'Financial' && (() => {
          const employmentCode='employment_income';const employmentFields=sectionDefinitions.Financial[1];
          const employmentAccess=viewedApplicationAccess(employmentCode);
          const employmentSaved=sections[employmentCode]?.payload||{};const product=detail.product_fields||{};
          const productAlias={employment_since:'employment_start_date',gross_salary:'gross_monthly_salary',net_salary:'net_monthly_salary',salary_bank_name:'salary_account_bank'};
          const loanFields=sectionDefinitions['Loan details'][1];const loanSaved=sections.loan_details?.payload||{};
          const loanAccess=viewedApplicationAccess('loan_details');
          return <>
            <section className="panel entry enterprise-customer-card">
              <div className="section-title"><div><span className="eyebrow">APPLICATION DETAILS · FINANCIAL</span><h2>Employment &amp; Income</h2></div><div className="button-row"><span className="status-pill">{sections[employmentCode]?.completion_status||'Not entered'}</span>{requestCorrection(employmentCode)}</div></div>
              <p className="muted-copy">Enter the borrower’s employer and income details here. “Employer name” is employment information; it is separate from the sourcing SM / BM shown in the case header.</p>
              {!employmentAccess.editable && <CaseInfoPopup label="Read-only details" icon={Eye}><p>{employmentAccess.reason}</p></CaseInfoPopup>}
              <form className="form-grid section-fields" noValidate onSubmit={event=>saveSection(event,employmentCode)}>
                {employmentFields.map(([key,label,type,choices])=>{
                  const initial=employmentSaved[key]??product[productAlias[key]||key]??(key==='employment_type'&&product.employment_type?'Salaried':'');
                  const rawValue=sectionDraft[key]??initial??'';const value=key==='salary_account'?salaryAccountChoice(rawValue):rawValue;const fieldId='field-'+key;const fieldError=fieldErrors[key];
                  const mandatory=REQUIRED_EMPLOYMENT_FIELDS.includes(key);
                  const clearFieldError=()=>setFieldErrors(current=>{const next={...current};delete next[key];return next;});
                  return <label className={fieldError?'field-has-error':''} key={key} htmlFor={fieldId}>{label}{type==='select'?<select id={fieldId} name={key} required={mandatory} disabled={!employmentAccess.editable} aria-invalid={Boolean(fieldError)} aria-describedby={fieldError?`${fieldId}-error`:undefined} value={value} onChange={event=>{setSectionDraft({...sectionDraft,[key]:event.target.value});clearFieldError();}}><option value="">Choose</option>{(choices||[]).map(choice=><option key={choice} value={choice}>{choice}</option>)}</select>:<input id={fieldId} name={key} type={type} required={mandatory} disabled={!employmentAccess.editable} aria-invalid={Boolean(fieldError)} aria-describedby={fieldError?`${fieldId}-error`:undefined} min={type==='number'?'0':undefined} step={type==='number'?'any':undefined} value={value} onChange={event=>{setSectionDraft({...sectionDraft,[key]:event.target.value});clearFieldError();}}/>}{fieldError&&<small id={`${fieldId}-error`} className="field-error" role="alert">{fieldError}</small>}</label>;
                })}
                {correctionControls(employmentCode,employmentAccess)}{employmentAccess.editable&&<div className="form-actions"><button type="submit" value="DRAFT" disabled={busy||!employmentAccess.editable}>Save draft</button><button className="accent" type="submit" value="COMPLETE" disabled={busy||!employmentAccess.editable}>Complete Employment &amp; Income</button></div>}
              </form>
            </section>
            <div className="case-compact-actions"><CaseInfoPopup label="Loan details" icon={Wallet} dialogClassName="case-wide-dialog"><section className="panel entry enterprise-customer-card">
              <div className="section-title"><h2>Loan details</h2><div className="button-row"><span className="status-pill">{sections.loan_details?.completion_status||'Not entered'}</span>{requestCorrection('loan_details')}</div></div>
              {!loanAccess.editable && <p className="integration-note" role="status">{loanAccess.reason}</p>}
              <form className="form-grid section-fields" onSubmit={event=>saveSection(event,'loan_details')}>
                {loanFields.map(([key,label,type,choices])=>{const value=sectionDraft[key]??loanSaved[key]??(key==='requested_amount'?detail.requested_amount:key==='tenure_months'?detail.tenure_months:'');return <label key={key}>{label}{type==='select'?<select name={key} value={value} disabled={!loanAccess.editable} onChange={event=>setSectionDraft({...sectionDraft,[key]:event.target.value})}><option value="">Choose</option>{choices.map(choice=><option key={choice}>{choice}</option>)}</select>:<input name={key} type={type} disabled={!loanAccess.editable} min={type==='number'?'0':undefined} step={type==='number'?'any':undefined} value={value} onChange={event=>setSectionDraft({...sectionDraft,[key]:event.target.value})}/>}</label>})}
                {correctionControls("loan_details",loanAccess)}{loanAccess.editable&&<div className="form-actions"><button type="submit" value="DRAFT" disabled={busy||!loanAccess.editable}>Save draft</button><button className="accent" type="submit" value="COMPLETE" disabled={busy||!loanAccess.editable}>Complete Loan details</button></div>}
              </form>
            </section></CaseInfoPopup></div>
          </>;
        })()}
        {correctionAvailable&&correctionCase?.number===number&&<CaseCorrectionRequest key={number+':'+correctionCase.section} initialSection={correctionCase.section} canRequest={directCorrectionStage?canDirectCorrection:Boolean(detail.can_request_data_change)} direct={directCorrectionStage} otpMode={detail.customer_edit_otp_mode} sectionOptions={directCorrectionStage?correctionSections.filter(([code])=>!['guarantor','references','psr'].includes(code)&&(!personalPsr||!['psr_business','psr_address'].includes(code))):correctionSections} assignee={detail.assignee_name} assigneeId={detail.assignee_user_id} onClose={()=>setCorrectionCase(null)}
          onSubmit={async payload=>{
            if(!directCorrectionStage)return request(base+'/cases/'+encodeURIComponent(number)+'/data-change-request',payload,'POST');
            const verification=await request(base+'/cases/'+encodeURIComponent(number)+'/data-change-verify',payload,'POST');
            if(verification?.verified!==true)throw new Error('Customer OTP verification failed.');
            correctionProof.current=payload.customer_otp;
            return {section_code:payload.section_code,reason:payload.reason};
          }}
          onSuccess={async result=>{setCorrectionCase(null);if(directCorrectionStage){
            const code=result.section_code;
            const tabs={borrower:'Borrower',co_applicants_guarantors:'Co-applicants and guarantors',employment_income:'Financial',loan_details:'Financial',product_details:'Product details',customer_documents:'Documents',bank_accounts:'Bank accounts',bank_summary:'Bank summary',bureau:'Bureau',communication:'Nominee and communication',psr_business:'PSR',psr_residence:'PSR',psr_address:'PSR'};
            setDirectEdit({number,stage:detail.stage,step:detail.sub_stage,code,reason:result.reason});
            inspectStage('Pre-Sanction');setViewedSubstage('');setSectionDraft({});setFieldErrors({});setDetailTab(tabs[code]||'Borrower');
            if(code.startsWith('psr_'))setPsrSubTab(code.slice(4));
            if(code==='customer_documents'){setDocumentStage('Pre-Ops');setDocumentSubstage('Document Scrutiny');}
            return;
          }notify('success',result?.stage?'Correction requested · '+result.stage+' · '+result.step:'Correction requested.');inspectStage('');setViewedSubstage('');setDetailTab('Stage');await load();}}/>}
        {queryPopup && <CaseQueryPopup key={number} busy={busy} onClose={()=>setQueryPopup(false)}><section className="internal-query-panel"><div className="section-title"><div><small>{queries.filter(item=>item.status!=='CLEARED').length} pending · {queries.length} total</small></div>
          </div>{queryActionError&&<p className="error-banner" role="alert">{queryActionError}</p>}
          {queries.length===0?<p className="query-empty">No internal queries on this application.</p>:<div className="table-scroll"><table><thead><tr><th>Subject</th><th>Linked item</th><th>Assigned role</th><th>Due</th><th>Status</th><th>Response</th><th>Action</th></tr></thead><tbody>{queries.map(item=><tr key={item.id}><td><strong>{item.subject}</strong>{item.query_text&&<small className="query-question">{item.query_text}</small>}</td><td>{item.linked_field?.startsWith('document-party-ref:')?evidencePartyLabel(item.linked_field.slice('document-party-ref:'.length),evidenceParties):item.linked_field||item.linked_document_id||'—'}</td><td>{item.assigned_role}</td><td>{formatDate(item.due_at)}</td><td><span className={`query-status query-status-${String(item.status||'').toLowerCase()}`}>{item.status}</span></td><td>{item.response_text||'—'}</td><td>{(item.permissions?.respond??(['OPEN','REOPENED'].includes(item.status)&&session?.entry_branches?.includes(branch)))&&<QueryFormDialog reply label="Respond" title="Respond to query" submitLabel="Save response" busy={busy} onSubmit={async event=>{const response_text=new FormData(event.currentTarget).get('response_text');setBusy(true);try{await request(base+'/cases/'+encodeURIComponent(number)+'/queries/'+item.id+'/respond',{response_text});await refreshAfterQuery();return true;}finally{setBusy(false);}}}><p className="field-wide query-context">{item.subject}{item.query_text&&<small>{item.query_text}</small>}</p><label className="field-wide">Response<textarea name="response_text" required rows={4}/></label></QueryFormDialog>}{(item.permissions?.clear??(item.status==='RESPONDED'&&session?.preops_branches?.includes(branch)))&&<button type="button" disabled={busy} onClick={async()=>{setBusy(true);setQueryActionError('');try{await request(base+'/cases/'+encodeURIComponent(number)+'/queries/'+item.id+'/clear',{});await refreshAfterQuery();}catch(failure){setQueryActionError(failure.message);}finally{setBusy(false);}}}>Clear</button>}{(item.permissions?.reopen??(['RESPONDED','CLEARED'].includes(item.status)&&session?.preops_branches?.includes(branch)))&&<button type="button" disabled={busy} onClick={async()=>{setBusy(true);setQueryActionError('');try{await request(base+'/cases/'+encodeURIComponent(number)+'/queries/'+item.id+'/reopen',{});await refreshAfterQuery();}catch(failure){setQueryActionError(failure.message);}finally{setBusy(false);}}}>Reopen</button>}</td></tr>)}</tbody></table></div>}
        </section></CaseQueryPopup>}
        {detailTab === 'Rejected Docs' && <section className="panel register"><div className="section-title"><div><span className="eyebrow">DOCUMENT REVIEW</span><h2>Rejected documents</h2></div></div><div className="table-scroll"><table><thead><tr><th>File</th><th>Stage / sub-stage</th><th>Category</th><th>Reviewer note</th><th>Updated</th></tr></thead><tbody>{documents.filter(file=>file.review_status==='REJECTED').map(file=><tr key={file.id}><td>{file.file_name}</td><td>{file.stage} / {file.sub_stage}</td><td>{file.category}</td><td>{file.review_remarks||'Please upload a replacement.'}</td><td>{formatDate(file.reviewed_at)}</td></tr>)}</tbody></table></div>{!documents.some(file=>file.review_status==='REJECTED')&&<p className="empty">No rejected documents for this application.</p>}</section>}
        {detailTab === 'PSR' && !personalPsr && psrSubTab === 'log' && <section className="panel register"><div className="section-title"><div><span className="eyebrow">PSR VISIT HISTORY</span><h2>PSR log</h2></div>{requestCorrection(personalPsr?'psr_residence':'psr_business')}</div><div className="table-scroll"><table><thead><tr><th>Sub-stage</th><th>File</th><th>Category</th><th>Uploaded at</th><th>Review status</th><th>Remarks</th></tr></thead><tbody>{documents.filter(file=>file.stage==='PSR').map(file=><tr key={file.id}><td>{file.sub_stage}</td><td>{file.file_name}</td><td>{file.category}</td><td>{formatDate(file.uploaded_at)}</td><td>{file.review_status}</td><td>{file.review_remarks||'—'}</td></tr>)}</tbody></table></div>{!documents.some(file=>file.stage==='PSR')&&<p className="empty">No PSR photos or documents have been logged yet.</p>}</section>}
        {(detailTab === 'Evidence' || detailTab === 'Documents' || detailTab === 'PSR' && !personalPsr && psrSubTab === 'images') && <section className="panel register evidence-panel"><div className="section-title"><div><span className="eyebrow">{detailTab==='Evidence'?'QUERY':'DOCUMENTS & PHOTOS'}</span><h2>{detailTab==='Evidence'?'Query · Application evidence':detailTab==='PSR'?'PSR images':detailTab==='Documents'?viewedStage+' · Documents':'Application evidence'}</h2></div><div className="button-row"><span className="status-pill">{visibleEvidence.length} files</span>{['Documents','PSR'].includes(detailTab)&&requestCorrection('customer_documents')}{detailTab==='Documents'&&<label className="document-filter">Document filter<select value={documentFilter} onChange={event=>setDocumentFilter(event.target.value)}><option value="ALL">All documents</option><option value="REJECTED">Rejected Docs</option></select></label>}{detailTab==='Documents'&&<DocumentPartyFilter options={evidenceParties} value={documentPartyFilter} onChange={setDocumentPartyFilter}/>}</div></div>
          <div className="case-compact-actions"><CaseInfoPopup label="Upload evidence" icon={FileText} dialogClassName="case-wide-dialog">
          {creditEvidence&&!creditEvidenceAccess.editable?<p role="status">{creditEvidenceAccess.reason}</p>:<form className="form-grid evidence-upload" onSubmit={uploadEvidence}>
            {creditEvidence&&<p className="field-wide integration-note">New evidence returns the case to Pre-Ops for document review and fresh Credit assessment.</p>}
            {detailTab==='PSR' ? <><input type="hidden" name="stage" value="PSR" /><label>Visit type<select name="sub_stage" defaultValue={psrFormTab||'PSR Business'}><option>PSR Business</option><option>PSR Residence</option><option>PSR Address</option></select></label></> : creditEvidence ? <><input type="hidden" name="stage" value="Credit"/><input type="hidden" name="sub_stage" value={detail.sub_stage}/></> : <>
              <label>Workflow stage<select name="stage" value={activeDocumentStage} onChange={event=>{setDocumentStage(event.target.value);setDocumentSubstage('');}}><option>PSR</option>{stages.map(value=><option key={value}>{value}</option>)}<option>Guarantor</option></select></label>
              <label>Sub-stage<select name="sub_stage" value={documentSubstage || (activeDocumentStage===detail.stage?detail.sub_stage:documentSubstages[0])} onChange={event=>setDocumentSubstage(event.target.value)}>{documentSubstages.map(value=><option key={value}>{value}</option>)}</select></label>
            </>}
            <label>Document category<select id="document-category" name="category" defaultValue={documentCategoryDefault} required>
              {!documentCategoryDefault&&<option value="">Choose document category</option>}
              {documentCategoryOptions.some(option=>option.required)&&<optgroup label="Required for this product">{documentCategoryOptions.filter(option=>option.required).map(option=><option key={option.code} value={option.code}>{option.label}</option>)}</optgroup>}
              <optgroup label="Other document categories">{documentCategoryOptions.filter(option=>!option.required).map(option=><option key={option.code} value={option.code}>{option.label}</option>)}</optgroup>
            </select></label>
            {detailTab==='Documents'&&<DocumentPartySelect options={evidenceParties} disabled={busy}/>}
            <label>Choose image or PDF<input type="file" name="file" accept="application/pdf,image/jpeg,image/png,image/webp" required /></label>{creditEvidence&&<label>Reason for change<input name="change_reason" minLength={3} maxLength={500} required/>{fieldErrors.change_reason&&<small className="field-error" role="alert">{fieldErrors.change_reason}</small>}</label>}<button className="accent" disabled={busy} title={busy?'Upload in progress':undefined}>Upload evidence</button>
          </form>}
          {detailTab==='Documents'&&<details className="panel"><summary>Document requirements from Documents master</summary><ul>{[...(detail?.document_checklist||[]),...(!["Application","Pre-Ops","Credit","Pre-Sanction"].includes(viewedStage)?(detail?.post_sanction_documents||[]):[])].map(item=><li key={item.document_code||item.code}>{item.name} · {item.mandatory?'Mandatory':'Optional'} · {(item.master_config?.applies_to||item.applies_to||[item.applicant_type]).filter(Boolean).map(x=>({BORROWER:'Applicant',CO_BORROWER:'Co-applicant',GUARANTOR:'Guarantor'}[x]||x)).join(', ')}</li>)}</ul></details>}
          {detailTab==='Documents'&&<CaseDocumentPolicy compact request={request} applicationId={detail.id} stage={viewedStage} partyOptions={evidenceParties} onQuery={openQueries} onRequest={async ()=>{stageMovePanelRef.current?.open('Stage');throw new Error('Use Stage Move to raise a new query.');}}/>}
          </CaseInfoPopup></div>
          <CaseDocumentList full files={visibleEvidence} urlFor={file=>'/api'+base+'/cases/'+encodeURIComponent(number)+'/documents/'+file.id+'/download'} partyLabel={file=>evidencePartyLabel(file.party_reference,evidenceParties)} onReview={!creditEvidence?reviewEvidence:undefined} busy={busy}/>
        </section>}
          </div>
        </div>
        </div>
      </> : <>
        <div className="page-heading"><div><span className="eyebrow">{session.global_los_visibility?(globalBranchFilter?'BRANCH '+globalBranchFilter:'ALL BRANCHES'):'BRANCH '+branch} · LOS WORKSPACE</span><h1>{creditAnalystOnly&&page==='dashboard'?'My Credit cases':page === 'register' ? 'Application register' : 'Loan origination'}</h1></div>{!creditAnalystOnly&&(session?.entry_branches?.includes(branch) ?? true) && <button className="accent" onClick={openEntry}><span aria-hidden="true">＋</span> Create application</button>}</div>
        {page === 'dashboard' && (creditAnalystOnly
          ? <div className="reference-dashboard"><CreditMyCases request={request} branch={branch} branches={session.global_los_visibility?(globalBranchFilter?[Number(globalBranchFilter)]:session.branches):undefined} /></div>
          : <DashboardWorkspace key={branch} scopeRows={dashboardMatchingCases} period={period} inPeriod={inPeriod} stages={stages}
              branchName={session.global_los_visibility&&!globalBranchFilter?"All branches":session?.branch_options?.find(item=>Number(item.id)===Number(globalBranchFilter||branch))?.name||`Branch ${branch}`} onOpen={openDashboardMetric}
              linkFor={row=>row.is_application_stage_lead?leadCaseLink(row):caseLink(row)}
              loading={listState.branch!==branch||listState.status==='loading'} error={listState.status==='error'} onRefresh={load}>
            <div className="dashboard-filters">
              <label>Date period<select aria-label="Date period" value={period==='Select Period'?'All dates':period} onChange={event=>{setPeriod(event.target.value);setStage('');}}>{['All dates',...periods.filter(value=>value!=='Select Period')].map(value=><option key={value}>{value}</option>)}</select></label>
              <label>Branch<select aria-label="Branch" value={session.global_los_visibility?globalBranchFilter:branch} onChange={event=>{if(session.global_los_visibility){setGlobalBranchFilter(event.target.value);return;}const next=Number(event.target.value);if(next===Number(branch)||!canLeaveDraft())return;replaceBranchRoute(next);setBranch(next);setRibbonContext(null);setProductFilter('');setSubProductFilter('');}}>{session.global_los_visibility&&<option value=''>All branches</option>}{session?.branches.map(id=><option key={id} value={id}>{session?.branch_options?.find(item=>item.id===id)?.name||`Branch ${id}`}</option>)}</select></label>
              <label>Product<select aria-label="Product" value={productFilter} onChange={event=>{setProductFilter(event.target.value);setSubProductFilter('');setStage('');}}><option value="">All products</option>{[...new Set(allDashboardRows.map(row=>row.product_code).filter(Boolean))].sort().map(value=><option key={value}>{value}</option>)}</select></label>
              <label>Sub product<select aria-label="Sub product" value={subProductFilter} onChange={event=>{setSubProductFilter(event.target.value);setStage('');}}><option value="">All sub products</option>{[...new Set(allDashboardRows.filter(row=>!productFilter||row.product_code===productFilter).map(row=>row.sub_product_code).filter(Boolean))].sort().map(value=><option key={value}>{value}</option>)}</select></label>
              <button className="secondary" type="button" onClick={()=>{setPeriod('All dates');setProductFilter('');setSubProductFilter('');setStage('');setSearch('');}}>Reset filters</button>
              <button className="accent" type="button" onClick={load} disabled={listState.status==='loading'}>Refresh</button>
            </div>
          </DashboardWorkspace>)}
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
          <div className="table-scroll"><table><thead><tr><th>Application ID</th><th>Loan number</th><th>Customer</th><th>Product</th><th>Stage</th><th>Sub-stage</th><th>Requested amount</th><th>Created</th><th>Status</th></tr></thead><tbody>{visible.map(row => <tr key={row._registerKey||'application-'+row.id}><td>{row.is_application_stage_lead?<a href={leadCaseLink(row)} target="_blank" rel="noopener">{row.application_number} <span aria-hidden="true">↗</span></a>:<a href={caseLink(row)} target="_blank" rel="noopener">{row.application_number} <span aria-hidden="true">↗</span></a>}</td><td>{row.loan_number?`${row.loan_number}${row.loan_number_status==='VOID'?' · VOID':''}`:'—'}</td><td>{row.customer_name||'—'}{row.customer_code&&<small className="customer-number-cell">{row.customer_code}</small>}</td><td>{row.product_code}{row.sub_product_code?' / '+row.sub_product_code:''}</td><td><span className="status-pill">{row.stage}</span></td><td><strong className="substage-cell">{row.sub_stage}</strong></td><td>{formatIndianAmount(row.requested_amount)}</td><td>{lastUpdated(row)}</td><td>{row.status}</td></tr>)}</tbody></table></div>
          {!visible.length && <p className="empty">{search ? 'No matching applications.' : 'No applications in this queue.'}</p>}
        </section>}
      </>}
    </main></div>
  </>;
}

createRoot(document.getElementById('root')).render(<FeedbackProvider><DraftNavigationProvider><App /></DraftNavigationProvider></FeedbackProvider>);
