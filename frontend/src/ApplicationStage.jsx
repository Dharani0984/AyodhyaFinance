import {salaryAccountChoice} from './salaryAccount.js';
import StageMovePanel from './StageMovePanel.jsx';
import CaseDocumentList from './CaseDocumentList.jsx';
import CaseInfoPopup from './CaseInfoPopup.jsx';
import CaseIdentityDetails from './CaseIdentityDetails.jsx';
import CaseQueryPopup from './CaseQueryPopup.jsx';
import CaseHistoryPopup from './CaseHistoryPopup.jsx';
import {requiresCustomerEditOtp,useCustomerEditOtp} from './CustomerEditOtp.jsx';
import {caseStageAccess,caseRolesForBranch} from './caseStageAccess.js';
import CaseStepTabs from './CaseStepTabs.jsx';
import {GuardedAction} from './WorkflowUI.jsx';
import ApplicationCaseQueries from './ApplicationCaseQueries';
import {DocumentPartyFilter,DocumentPartySelect,documentPartyOptions,evidenceForParty,evidencePartyLabel} from './DocumentPartyControls';
import CustomerOnboarding,{RegisteredCustomerProfile} from './CustomerOnboarding';
import ApplicationQueries,{Clock} from './ApplicationQueries';
import {readSection,useEntryDraft} from './useEntryDraft';
import {ConfirmAction, CurrentWorkflowPosition, LoadState, PartyCard, useToast} from './WorkflowUI.jsx';
import React, {useEffect, useMemo, useState} from 'react';
import CaseStageNavigation from './CaseStageNavigation.jsx';
import {Coins, Landmark, Tag, UserRound} from 'lucide-react';
import ReadinessPanel from './ReadinessPanel.jsx';
import {displayName, formatDate, formatIndianAmount, maskMobile} from './formatters';
import {uploadAndResetForm} from './applicationUploads';
import {applicationErrorToast, mapApplicationFieldErrors} from './applicationFieldErrors';
import {applicationTabStatuses} from './applicationReadiness';
import ApplicationDocumentChecklist from './ApplicationDocumentChecklist';
import {validatePsrPhotos} from './applicationPsrPhotos';
import {normalizeApplicationParties,nomineeFromParty,validateApplicationNominee} from './applicationNominee';

export function workflowStepStatus({stageState, stepState, stepLabel, currentStep}) {
  if (stageState === 'completed') return 'Completed';
  if (stageState === 'locked') return 'Pending';
  // In the active stage, only persisted completion evidence can render a tick.
  // Position in the configured list alone is not proof that a step was done.
  return stepState?.[stepLabel] || (currentStep === stepLabel ? 'In Progress' : 'Pending');
}

const borrowerFields = [
  ['full_name','Full name','text'],['mobile','Mobile number','tel'],['email','Email','email'],
  ['date_of_birth','Date of birth','date'],['pan','PAN','text'],['current_address','Current address','text'],
  ['current_pincode','Current pincode','text'],['permanent_address','Permanent address','text'],
  ['permanent_pincode','Permanent pincode','text'],['residence_type','Residence type','text'],
  ['years_at_residence','Years at residence','number'],['marital_status','Marital status','text'],
  ['dependants','Dependants','number']
];
const financialFields = [
  ['employer_name','Employer name','text'],['employer_type','Employer type','text'],
  ['designation','Designation','text'],['employment_since','Employment since','date'],
  ['employee_id','Employee ID','text'],['employment_type','Employment type','select'],
  ['gross_salary','Gross monthly salary','number'],['net_salary','Net salary','number'],['other_income','Other income','number'],
  ['monthly_obligations','Existing monthly obligations','number'],['salary_bank_name','Salary bank account bank name','text'],
  ['salary_account','Salary bank account available','checkbox'],['bank_accounts_json','Other bank accounts (JSON)','textarea']
];
const referenceFields = [
  ['reference_1_name','Reference 1 name','text'],['reference_1_relation','Reference 1 relation','text'],
  ['reference_1_mobile','Reference 1 mobile','tel'],['reference_2_name','Reference 2 name','text'],
  ['reference_2_relation','Reference 2 relation','text'],['reference_2_mobile','Reference 2 mobile','tel']
];
const EMPTY_TABS = [];

export default function ApplicationStage({request, branch, session, onBranchChange, onRibbonContext, initialLeadId=null}) {
  const [options,setOptions]=useState({branches:[],employees:[],products:[]});
  const [selectedBranch,setSelectedBranch]=useState(branch||'');
  const [employees,setEmployees]=useState([]);
  const [leads,setLeads]=useState([]);
  const [leadStatus,setLeadStatus]=useState('pending');
  const leadRequest=React.useRef(0);
  const [tasks,setTasks]=useState([]);
  const [duplicateMatches,setDuplicateMatches]=useState([]);
  const [sourcingChange,setSourcingChange]=useState({employee_id:'',reason:''});
  const [psrLocation,setPsrLocation]=useState({latitude:'',longitude:'',captured_at:new Date().toISOString().slice(0,16)});
  const [psrPhotoFiles,setPsrPhotoFiles]=useState([]);
  const [photoErrors,setPhotoErrors]=useState([]);
  const [filters,setFilters]=useState({search:'',status:'',product_code:'',source:'',sourcing_employee_id:'',from_date:'',to_date:''});
  const [lead,setLead]=useState({branch_id:branch||'',product_code:'',sub_product_code:'STANDARD',source:''});
  const [activeCase,setActiveCase]=useState(null);
  const [detail,setDetail]=useState(null);
  const [requestedTab,changeTab]=useState('Summary');
  const [queryPopup,setQueryPopup]=useState(false);
  const [historyPopup,setHistoryPopup]=useState(false);
  const customerEditOtp=useCustomerEditOtp(activeCase);
  useEffect(()=>{setQueryPopup(false);setHistoryPopup(false);},[activeCase]);
  const intakeAccess=caseStageAccess(detail?.stage||'Application',caseRolesForBranch(session,detail?.branch_id??selectedBranch));
  const tab=detail&&!intakeAccess.data&&requestedTab!=='Query'?'Unavailable':requestedTab;
  function setTab(name){
    if(name==='Query'){setQueryPopup(true);return;}
    if(name==='Timeline'){setHistoryPopup(true);return;}
    if(name!==tab){drafts.flush();setFieldErrors({});}
    changeTab(name);
  }
  const [selectedWorkflowStage,setSelectedWorkflowStage]=useState('');
  const [selectedWorkflowStep,setSelectedWorkflowStep]=useState('');
  const [psrSubTab,setPsrSubTab]=useState('business');
  const [customSubTab,setCustomSubTab]=useState('');
  const [draft,setDraft]=useState({});
  const [busy,setBusy]=useState(false);
  const [error,saveError]=useState('');
  const [removing,setRemoving]=useState(null);
  const notify=useToast();
  const setError=text=>{saveError(text);notify('error',text);};
  const setNotice=text=>notify('success',text);
  const [fieldErrors,setFieldErrors]=useState({});
  const [preview,setPreview]=useState(null);
  const [documentChoice,setDocumentChoice]=useState('');
  const [documentFile,setDocumentFile]=useState(null);
  const documentUploadForm=React.useRef(null);
  const [partyDraft,setPartyDraft]=useState([]);
  const [nomineeForm,setNomineeForm]=useState(()=>nomineeFromParty(null));
  const currentProduct=useMemo(()=>options.products.find(x=>x.product_code===lead.product_code&&x.sub_product_code===lead.sub_product_code),[options.products,lead.product_code,lead.sub_product_code]);

  function reportFields(error) {
    const fields=mapApplicationFieldErrors(error);
    setFieldErrors(fields);
    setError(applicationErrorToast(fields)||error.message);
  }
  const nomineeDirty=React.useRef(false), partyDirty=React.useRef(false);
  const [changeReason,setChangeReason]=useState("");
  const drafts=useEntryDraft(detail,request,setDetail,reportFields,changeReason);
  useEffect(()=>{
    const first=Object.keys(fieldErrors).find(field=>Boolean(fieldErrors[field]));
    if(first) document.querySelector('.application-stage-page [name="'+CSS.escape(first)+'"]')?.focus();
  },[fieldErrors]);
  async function loadOptions(branchId) {
    try {
      const result=await request('/los/application/options'+(branchId?'?branch_id='+encodeURIComponent(branchId):''));
      setOptions(result);
      if(branchId) setEmployees(result.employees||[]);
    } catch(e) {setError(e.message);}
  }
  async function loadLeads() {
    const id=++leadRequest.current;
    setLeadStatus('pending');
    try {
      const query=new URLSearchParams();
      if(selectedBranch)query.set('branch_id',selectedBranch);
      if(filters.status)query.set('status',filters.status);
      if(filters.product_code)query.set('product_code',filters.product_code);
      if(filters.source)query.set('source',filters.source);
      if(filters.sourcing_employee_id)query.set('sourcing_employee_id',filters.sourcing_employee_id);
      if(filters.from_date)query.set('from_date',filters.from_date);
      if(filters.to_date)query.set('to_date',filters.to_date);
      if(filters.search)query.set('search',filters.search);
      const data=await request('/los/application/leads?'+query.toString());
      if(id!==leadRequest.current)return;
      if(!Array.isArray(data.items))throw new Error('The lead list is unavailable. Please retry.');
      setLeads(data.items);
      setLeadStatus('ready');
    } catch(e) {
      if(id!==leadRequest.current)return;
      setLeadStatus('error');
      setError(e.message);
    }
  }
  async function loadTasks() {
    try {const result=await request('/los/application/tasks'+(selectedBranch?'?branch_id='+encodeURIComponent(selectedBranch):''));setTasks(result.items||[]);}
    catch(e){setError(e.message);}
  }
  async function loadCase(id,keepTab=false,preserveView=false) {
    try {const result=await request('/los/application/cases/'+id);setDetail(result);setActiveCase(id);if(!preserveView||result.stage!==detail?.stage||result.step!==detail?.step){setSelectedWorkflowStage(result.stage||'Application');setSelectedWorkflowStep(result.step||'Lead Registration');}if(!keepTab)setTab(({'Lead Registration':'Summary','Application Entry':result.application_number||result.legacy_application_id?'Borrower':'Summary','Documents Upload':'Documents','PSR Upload':'PSR','Sales Submission':'Summary'})[result.step]||'Summary');const partyPayload=result.sections?.find(item=>item.section_code==='co_applicants_guarantors')?.payload||{};if(!preserveView||!partyDirty.current)setPartyDraft(normalizeApplicationParties(partyPayload));const savedNominee=result.sections?.find(item=>item.section_code==='communication')?.payload||{};if(!preserveView||!nomineeDirty.current)setNomineeForm({...nomineeFromParty(null),...savedNominee,communication_channels:Array.isArray(savedNominee.communication_channels)?savedNominee.communication_channels:(savedNominee.communication_channel?[savedNominee.communication_channel]:[]),nominee_selection:savedNominee.nominee_party_id|| (savedNominee.nominee_name?'OTHER':'')});if(result.branch_id){const staff=await request('/los/application/branches/'+result.branch_id+'/sourcing-employees');setEmployees(staff.items||[]);}}
    catch(e){setError(e.message);}
  }
  useEffect(()=>{loadOptions(selectedBranch);},[]);
  useEffect(()=>{if(initialLeadId)loadCase(initialLeadId);},[initialLeadId]);
  useEffect(()=>{loadLeads();loadTasks();},[selectedBranch,filters.status,filters.product_code,filters.search,filters.source,filters.sourcing_employee_id,filters.from_date,filters.to_date]);
  useEffect(()=>{if(selectedBranch)loadOptions(selectedBranch);},[selectedBranch]);
  useEffect(()=>{if(branch&&String(branch)!==String(selectedBranch))setSelectedBranch(String(branch));},[branch]);

  const directDetail=Boolean(initialLeadId);
  const canCreate=(session?.role_codes||[]).some(code=>['SM','BM','ADMIN','SUPER_ADMIN'].includes(code));
  const setLeadField=(key,value)=>{setLead(current=>({...current,[key]:value}));setFieldErrors(current=>{const next={...current};delete next[key];return next;});};
  async function submitLead(event) {
    event.preventDefault();setBusy(true);setError('');setNotice('');setFieldErrors({});
    const invalid={};
    for(const input of event.currentTarget.elements){
      if(input.name && input.validity && !input.validity.valid) invalid[input.name]=input.validationMessage;
    }
    if(Object.keys(invalid).length){setFieldErrors(invalid);setError(applicationErrorToast(invalid));setBusy(false);return;}
    const body={...lead,branch_id:Number(lead.branch_id),sourcing_employee_id:Number(lead.sourcing_employee_id),
      requested_amount:Number(lead.requested_amount),tenure_months:Number(lead.tenure_months),
      customer_name:lead.customer_name?.trim(),mobile:lead.mobile?.trim(),pan:lead.pan?.trim().toUpperCase()||null,
      email:lead.email?.trim()||null};
    try {
      const duplicateQuery=new URLSearchParams({mobile:body.mobile,product_code:body.product_code});
      if(body.pan)duplicateQuery.set('pan',body.pan);
      duplicateQuery.set('branch_id',String(body.branch_id));
      const duplicateResult=await request('/los/application/dedupe?'+duplicateQuery.toString());
      setDuplicateMatches(duplicateResult.matches||[]);
      if(duplicateResult.matches?.length&&!body.duplicate_override_reason_code) {
        const refs=duplicateResult.matches.map(item=>item.application_number||item.lead_number).join(', ');
        throw new Error('Possible matching applications: '+refs+'. Enter an approved duplicate override reason code to proceed.');
      }
      const created=await request('/los/application/leads',body,'POST');
      setLead({branch_id:selectedBranch,product_code:body.product_code,sub_product_code:body.sub_product_code,source:''});
      setNotice('Lead '+created.lead_number+' saved. Possible matches: '+(created.possible_duplicates?.length||0)+'.');
      await loadLeads();await loadCase(created.id);
    } catch(e) {const mapped=mapApplicationFieldErrors(e);setFieldErrors(mapped);setError(mapped&&Object.keys(mapped).length?applicationErrorToast(mapped):e.message);const first=Object.keys(mapped)[0];if(first)window.setTimeout(()=>document.querySelector(`[name="${CSS.escape(first)}"]`)?.focus(),0);} finally {setBusy(false);}
  }
  async function saveSourcingChange(event) {
    event.preventDefault();setBusy(true);setError('');
    try {await request('/los/application/cases/'+activeCase+'/sourcing',{employee_id:Number(sourcingChange.employee_id),reason:sourcingChange.reason},'PUT');
      setNotice('SM/BM assignment updated and added to the timeline.');setSourcingChange({employee_id:'',reason:''});await loadCase(activeCase);await loadLeads();}
    catch(e){reportFields(e);}finally{setBusy(false);}
  }
  async function completeCustomer() {
    setSelectedWorkflowStep('Application Entry');setTab('Borrower');await loadCase(activeCase);await loadLeads();
  }
  async function correctionOtp(code,payload){
    const previous=detail?.sections?.find(item=>item.section_code===code)?.payload||{};
    if(!requiresCustomerEditOtp(detail,code,previous,payload))return {};
    if(detail.customer_edit_otp_mode!=='TEST')throw new Error('Customer OTP verification is not configured.');
    const otp=await customerEditOtp.ask();
    return otp===null?null:{customer_otp:otp};
  }
  async function saveSection(event,code) {
    event.preventDefault();setBusy(true);setError('');setFieldErrors({});
    const form=event.currentTarget;
    const payload=readSection(form,code,detail?.sections?.find(item=>item.section_code===code)?.payload);
    const completion_status=event.nativeEvent.submitter?.value||'DRAFT';
    if(code==='communication' && completion_status==='COMPLETE'){
      const policy=detail?.product_configuration?.application_stage?.nominee||{};
      const errors=validateApplicationNominee(payload,policy);
      if(payload.communication_channels?.length===0)errors.communication_channels='Choose at least one communication channel.';
      if(Object.keys(errors).length){setBusy(false);setFieldErrors(errors);setError(applicationErrorToast(errors));const first=Object.keys(errors)[0];window.setTimeout(()=>form.querySelector(`[name="${CSS.escape(first)}"]`)?.focus(),0);return;}
    }
    try {const otp=await correctionOtp(code,payload);if(otp===null)return;await drafts.flush(code);await request('/los/application/cases/'+activeCase+'/sections/'+code,{payload,completion_status,change_reason:changeReason,...otp},'PUT');drafts.clearManual(code);setNotice(completion_status==='COMPLETE'?'Tab completed.':'Draft saved.');await loadCase(activeCase,true);drafts.setMessage('Saved '+new Date().toTimeString().slice(0,5));}
    catch(e){const mapped=mapApplicationFieldErrors(e);setFieldErrors(mapped);setError(Object.keys(mapped).length?applicationErrorToast(mapped):e.message);const first=Object.keys(mapped)[0];if(first)window.setTimeout(()=>form.querySelector(`[name="${CSS.escape(first)}"]`)?.focus(),0);}finally{setBusy(false);}
  }
  async function saveParties(event){
    event.preventDefault();const form=event.currentTarget;const completion_status=event.nativeEvent.submitter?.value||'DRAFT';
    const invalid={};
    if(completion_status==='COMPLETE')partyDraft.forEach((party,index)=>{
      for(const key of ['full_name','relationship']){
        if(!party[key].trim())invalid['party_'+index+'_'+key]='Required for this party.';
      }
      if(!party.mobile?.trim()&&!party.pan?.trim())invalid['party_'+index+'_mobile']='Enter a mobile number or PAN.';
    });
    if(Object.keys(invalid).length){setFieldErrors(invalid);setError(applicationErrorToast(invalid));return;}
    const parties=partyDraft.map(item=>({...item,full_name:item.full_name.trim()}));
    setBusy(true);setError('');setFieldErrors({});
    try{const otp=await correctionOtp('co_applicants_guarantors',{parties});if(otp===null)return;await drafts.flush('co_applicants_guarantors');await request('/los/application/cases/'+activeCase+'/sections/co_applicants_guarantors',{payload:{parties},completion_status,change_reason:changeReason,...otp},'PUT');setNotice(completion_status==='COMPLETE'?'Party details saved.':'Party draft saved.');await loadCase(activeCase,true);drafts.setMessage('Saved '+new Date().toTimeString().slice(0,5));}
    catch(e){const mapped=mapApplicationFieldErrors(e);setFieldErrors(mapped);setError(Object.keys(mapped).length?applicationErrorToast(mapped):e.message);const first=Object.keys(mapped)[0];if(first)window.setTimeout(()=>form.querySelector(`[name="${CSS.escape(first)}"]`)?.focus(),0);}finally{setBusy(false);}
  }
  function updateParty(index,key,value){setPartyDraft(current=>current.map((party,partyIndex)=>partyIndex===index?{...party,[key]:value}:party));}
  async function lookupPincode(field,value) {
    if(!/^\d{6}$/.test(value||''))return;
    try {const result=await request('/los/application/pincodes/'+value);setDraft(current=>({...current,[field+'_city']:result.city,[field+'_state']:result.state}));}
    catch(e){setError(e.message);}
  }
  async function uploadDocument(event) {
    event.preventDefault();const form=event.currentTarget;const body=new FormData(form);const caseId=activeCase;setBusy(true);setError('');setNotice('');setFieldErrors({});
    try {
      const specification=documentOptions.find(item=>item.upload_code===body.get('document_code'));
      const file=body.get('file');
      if(!specification||!file||!file.size||!specification.allowed_formats?.map(format=>String(format).toLowerCase().replace(/^\./,'')).includes(file.name.split('.').pop().toLowerCase())||file.size>Number(specification.max_size_mb)*1024*1024){
        setFieldErrors({file:'Choose a file matching the approved format and size limit.'});setError('File format or size is outside the approved checklist.');form.querySelector('[name=file]')?.focus();return;
      }
      await drafts.flush();
      const data=await uploadAndResetForm(form,'/api/los/application/cases/'+encodeURIComponent(caseId)+'/documents',{body,fallback:'Document upload failed. Check the file and try again.'});
      setPreview(null);setDocumentFile(null);setDocumentChoice('');setNotice('Document uploaded. Virus scan was queued.');if(caseId===activeCase)await loadCase(caseId,true);
      return data;
    } catch(e){const mapped=mapApplicationFieldErrors(e);setFieldErrors(mapped);setError(Object.keys(mapped).length?applicationErrorToast(mapped):e.message||'Document upload failed. Please retry.');const first=Object.keys(mapped)[0];if(first)window.setTimeout(()=>form.querySelector(`[name="${CSS.escape(first)}"]`)?.focus(),0);}finally{setBusy(false);}
  }
  async function uploadPsrPhotos(event) {
    event.preventDefault();const form=event.currentTarget;const caseId=activeCase;const policy=detail?.product_configuration?.application_stage||{};
    const files=Array.from(form.querySelector('[name="files"]')?.files||[]);
    const photoTypes=Array.from(form.querySelectorAll('[name="photo_types"]')).map(item=>item.value);
    const clientErrors=validatePsrPhotos(files,photoTypes,(detail?.psr_photos||[]).length,
      {...policy,existing_photo_types:(detail?.psr_photos||[]).map(photo=>photo.photo_type)},{...psrLocation,capturedAt:psrLocation.captured_at});
    if(clientErrors.length){setPhotoErrors(clientErrors);setError(`${clientErrors.length} photo item${clientErrors.length===1?' needs':'s need'} attention.`);const first=clientErrors.find(item=>item.field==='file'||item.field==='photo_type');if(first)window.setTimeout(()=>form.querySelector(first.field==='file'?'[name="files"]':'[name="photo_types"]')?.focus(),0);return;}
    const body=new FormData(form);
    setBusy(true);setError('');setNotice('');setFieldErrors({});setPhotoErrors([]);
    try {
      await drafts.flush();
      const data=await uploadAndResetForm(form,'/api/los/application/cases/'+encodeURIComponent(caseId)+'/psr/photos',{body,fallback:'PSR photo upload failed. Check the selected images and try again.'});
      setNotice((data.items?.length||0)+' PSR photo(s) uploaded.');setPsrPhotoFiles([]);if(caseId===activeCase)await loadCase(caseId,true);
      return data;
    } catch(e){const mapped=mapApplicationFieldErrors(e);setFieldErrors(mapped);const detail=e.responseData?.detail||{};const perPhoto=[...(detail.photo_errors||[]),...(detail.missing_photo_types||[]).map((type,index)=>({index,field:'photo_type',message:`Add a photo for ${String(type).replaceAll('_',' ')}.`}))];setPhotoErrors(perPhoto);setError(Object.keys(mapped).length?applicationErrorToast(mapped):e.message||'PSR photo upload failed. Please retry.');const first=Object.keys(mapped)[0];if(first)window.setTimeout(()=>form.querySelector(`[name="${CSS.escape(first)}"]`)?.focus(),0);}finally{setBusy(false);}
  }
  async function submitSales() {
    if(drafts.hasManual()){setError('Save the pending customer data changes before Sales Submission.');return;}
    setBusy(true);setError('');
    try {await drafts.flush();const result=await request('/los/application/cases/'+activeCase+'/submit',{},'POST');setNotice('Submitted to '+result.stage+' · '+result.status+'.');await loadCase(activeCase);await loadLeads();}
    catch(e){reportFields(e);}finally{setBusy(false);}
  }
  function renderFields(fields,sectionCode,title) {
    const saved={...(detail?.sections?.find(x=>x.section_code===sectionCode)?.payload||{}),...(drafts.manualSection(sectionCode)||{})};
    const leadDefaults={full_name:detail?.customer_name,mobile:detail?.mobile,email:detail?.email,date_of_birth:detail?.date_of_birth,pan:detail?.pan};
    return <section className="panel entry application-stage-form"><div className="register-head"><div><h2>{title}</h2><small>Complete and save this tab to update the Application Entry step.</small>{sectionCode==='borrower'&&detail.payload?.customer_onboarding_submitted&&<small>Submitted customer identity is read-only. Request an authorised correction if needed.</small>}</div><span className="status-pill">{detail?.sections?.find(x=>x.section_code===sectionCode)?.completion_status||'Not started'}</span></div>
      <form key={activeCase+'-'+sectionCode} className="form-grid" noValidate onChange={event=>drafts.schedule(sectionCode,readSection(event.currentTarget,sectionCode,detail?.sections?.find(item=>item.section_code===sectionCode)?.payload))} onSubmit={event=>saveSection(event,sectionCode)}>{fields.map(([name,label,type])=>{const productField=(detail?.product_configuration?.fields||[]).find(field=>field.key==='employment_type');const productRequired=(detail?.product_configuration?.fields||[]).some(field=>field.required&&({employment_start_date:'employment_since',gross_monthly_salary:'gross_salary',net_monthly_salary:'net_salary'}[field.key]||field.key)===name);const options=name==='communication_language'?['English','Telugu']:name==='employment_type'?(productField?.options||[]):[];const required=(detail?.product_configuration?.application_stage?.sections?.[sectionCode]?.mandatory_fields||[]).includes(name)||productRequired;return <label key={name}>{label}{type==='select'?<select name={name} required={required} aria-invalid={Boolean(fieldErrors[name])} defaultValue={saved[name]??leadDefaults[name]??''}><option value="">Choose</option>{options.map(value=><option key={value} value={value}>{value}</option>)}</select>:type==='checkbox'?<input name={name} type="checkbox" value="true" required={required} aria-invalid={Boolean(fieldErrors[name])} defaultChecked={name==='salary_account'?salaryAccountChoice(saved[name])==='Yes':saved[name]===true||saved[name]==='true'}/>:type==='textarea'?<textarea name={name} required={required} aria-invalid={Boolean(fieldErrors[name])} defaultValue={saved[name]||'[]'} rows="3" placeholder='[{"bank_name":"...","account_last_four":"1234","salary_account":true}]'/>:<input name={name} type={type} required={required} readOnly={sectionCode==='borrower'&&detail.payload?.customer_onboarding_submitted&&['full_name','mobile','email','pan','date_of_birth'].includes(name)} min={type==='number'?'0':undefined} step={type==='number'?'any':undefined} aria-invalid={Boolean(fieldErrors[name])} defaultValue={saved[name]??leadDefaults[name]??''} onBlur={name.includes('pincode')?event=>lookupPincode(name,event.target.value):undefined} />}{fieldErrors[name]&&<small className="application-field-error">{fieldErrors[name]}</small>}{name.includes('pincode')&&draft[name+'_city']&&<small>{draft[name+'_city']}, {draft[name+'_state']}</small>}</label>})}<div className="form-actions"><button type="submit" value="DRAFT" disabled={busy}>Save draft</button><button className="accent" type="submit" value="COMPLETE" disabled={busy}>Complete tab</button></div></form>
    </section>;
  }
  function renderParties(){
    return <section className="panel entry application-stage-form"><div className="register-head"><div><h2>Co-applicants and guarantors</h2><small>These saved party records can be selected as the nominee. Updating a selected party updates the linked nominee details.</small></div><span className="status-pill">{detail?.sections?.find(x=>x.section_code==='co_applicants_guarantors')?.completion_status||'Not started'}</span></div>
      <form className="form-grid" noValidate onChange={()=>{partyDirty.current=true;}} onSubmit={saveParties}>{partyDraft.map((party,index)=><PartyCard key={party.party_id} title={<>{party.party_type==='GUARANTOR'?'Guarantor':'Co-applicant'} {index+1}</>} ><label>Party type<select value={party.party_type} onChange={event=>updateParty(index,'party_type',event.target.value)} disabled={busy}><option value="CO_APPLICANT">Co-applicant</option><option value="GUARANTOR">Guarantor</option></select></label><label>Full name<input name={`party_${index}_full_name`} value={party.full_name} onChange={event=>updateParty(index,'full_name',event.target.value)} required disabled={busy}/><small className="application-field-error">{fieldErrors[`party_${index}_full_name`]}</small></label><label>Relationship to applicant<input name={`party_${index}_relationship`} value={party.relationship} onChange={event=>updateParty(index,'relationship',event.target.value)} required disabled={busy}/><small className="application-field-error">{fieldErrors[`party_${index}_relationship`]}</small></label><label>Date of birth<input name={`party_${index}_date_of_birth`} type="date" value={party.date_of_birth} onChange={event=>updateParty(index,'date_of_birth',event.target.value)} disabled={busy}/><small className="application-field-error">{fieldErrors[`party_${index}_date_of_birth`]}</small></label><label>Mobile<input name={`party_${index}_mobile`} type="tel" value={party.mobile} onChange={event=>updateParty(index,'mobile',event.target.value)} disabled={busy}/><small className="application-field-error">{fieldErrors[`party_${index}_mobile`]}</small></label><label>PAN (if available)<input name={`party_${index}_pan`} value={party.pan||''} onChange={event=>updateParty(index,'pan',event.target.value.toUpperCase())} maxLength={10} disabled={busy}/></label>{party.customer_code&&<label>Customer number<strong>{party.customer_code}</strong></label>}<label className="field-wide">Current address<textarea name={`party_${index}_current_address`} value={party.current_address} onChange={event=>updateParty(index,'current_address',event.target.value)} rows="2" disabled={busy}/><small className="application-field-error">{fieldErrors[`party_${index}_current_address`]}</small></label><button type="button" className="secondary" disabled={busy} onClick={()=>setRemoving(party)}>Remove party</button></PartyCard>)}
        {removing&&<ConfirmAction title="Remove this party?" action="Remove party" onCancel={()=>setRemoving(null)}
          onConfirm={()=>{setPartyDraft(current=>current.filter(item=>item.party_id!==removing.party_id));setRemoving(null);}}>
          This removes {removing.full_name||'this person'} from the draft. Save the form to keep this change.
        </ConfirmAction>}
        <div className="form-actions"><button type="button" disabled={busy} onClick={()=>setPartyDraft(current=>[...current,{party_id:globalThis.crypto?.randomUUID?.()||`party-${Date.now()}-${Math.random().toString(16).slice(2)}`,party_type:'CO_APPLICANT',full_name:'',date_of_birth:'',relationship:'',mobile:'',current_address:''}])}>Add co-applicant or guarantor</button><button type="submit" value="DRAFT" disabled={busy}>Save draft</button><button type="submit" value="COMPLETE" className="accent" disabled={busy}>Save parties</button></div>
      </form>
    </section>;
  }
  function renderNomineeAndCommunication(){
    const config=detail?.product_configuration?.application_stage||{};
    const nomineePolicy=config.nominee||{};
    const communicationConfig=config.communication||{};
    const partyOptions=normalizeApplicationParties({parties:partyDraft});
    const relationships=nomineePolicy.allowed_relationships||[];
    const channels=communicationConfig.channels||['SMS','Email','WhatsApp','Post'];
    const languages=communicationConfig.languages||['English','Telugu'];
    const setNominee=(key,value)=>{setNomineeForm(current=>({...current,[key]:value}));setFieldErrors(current=>{const next={...current};delete next[key];return next;});};
    const selectNominee=selected=>{
      setNomineeForm(current=>{
        const preference={communication_language:current.communication_language,communication_channels:current.communication_channels};
        if(selected==='OTHER')return {...current,...nomineeFromParty(null),nominee_selection:'OTHER',...preference};
        if(!selected)return {...current,...nomineeFromParty(null),nominee_selection:'',...preference};
        const party=partyOptions.find(item=>item.party_id===selected);
        return party?{...current,...nomineeFromParty(party),...preference}:current;
      });
      setFieldErrors(current=>{const next={...current};for(const key of ['nominee_selection','nominee_name','nominee_date_of_birth','nominee_relation','nominee_mobile','nominee_address'])delete next[key];return next;});
    };
    const toggleChannel=(value,checked)=>{
      setNomineeForm(current=>({...current,communication_channels:checked?[...(current.communication_channels||[]),value]:(current.communication_channels||[]).filter(item=>item!==value)}));
      setFieldErrors(current=>{const next={...current};delete next.communication_channels;return next;});
    };
    return <section className="panel entry application-stage-form"><div className="register-head"><div><h2>Nominee and communication preferences</h2><small>Select a saved party or enter a different person. Party details are prefilled and can be edited for the nominee form.</small></div><span className="status-pill">{detail?.sections?.find(x=>x.section_code==='communication')?.completion_status||'Not started'}</span></div>
      <form className="form-grid" noValidate onChange={()=>{nomineeDirty.current=true;}} onSubmit={event=>saveSection(event,'communication')}>
        <label>Nominee<select name="nominee_selection" required={nomineePolicy.required!==false} value={nomineeForm.nominee_party_id||nomineeForm.nominee_selection||''} onChange={event=>selectNominee(event.target.value)} disabled={busy}><option value="">Choose a party or Other person</option>{partyOptions.map(party=><option key={party.party_id} value={party.party_id}>{party.full_name} · {party.relationship||party.party_type.replaceAll('_',' ')}</option>)}<option value="OTHER">Other person</option></select>{fieldErrors.nominee_selection&&<small className="application-field-error">{fieldErrors.nominee_selection}</small>}</label>
        <input type="hidden" name="nominee_party_id" value={nomineeForm.nominee_party_id||''}/><input type="hidden" name="nominee_party_type" value={nomineeForm.nominee_party_type||''}/>
        <label>Nominee full name<input name="nominee_name" required value={nomineeForm.nominee_name||''} onChange={event=>setNominee('nominee_name',event.target.value)} disabled={busy}/>{fieldErrors.nominee_name&&<small className="application-field-error">{fieldErrors.nominee_name}</small>}</label>
        <label>Nominee date of birth<input name="nominee_date_of_birth" type="date" required value={nomineeForm.nominee_date_of_birth||''} onChange={event=>setNominee('nominee_date_of_birth',event.target.value)} disabled={busy}/>{fieldErrors.nominee_date_of_birth&&<small className="application-field-error">{fieldErrors.nominee_date_of_birth}</small>}</label>
        <label>Relationship<select name="nominee_relation" required value={nomineeForm.nominee_relation||''} onChange={event=>setNominee('nominee_relation',event.target.value)} disabled={busy}><option value="">Choose relationship</option>{relationships.map(value=><option key={value} value={value}>{value}</option>)}{nomineeForm.nominee_relation&&!relationships.some(value=>value.toLowerCase()===nomineeForm.nominee_relation.toLowerCase())&&<option value={nomineeForm.nominee_relation}>{nomineeForm.nominee_relation}</option>}</select>{fieldErrors.nominee_relation&&<small className="application-field-error">{fieldErrors.nominee_relation}</small>}</label>
        <label>Nominee mobile<input name="nominee_mobile" type="tel" required value={nomineeForm.nominee_mobile||''} onChange={event=>setNominee('nominee_mobile',event.target.value)} disabled={busy}/>{fieldErrors.nominee_mobile&&<small className="application-field-error">{fieldErrors.nominee_mobile}</small>}</label>
        <label className="field-wide">Nominee address<textarea name="nominee_address" required rows="2" value={nomineeForm.nominee_address||''} onChange={event=>setNominee('nominee_address',event.target.value)} disabled={busy}/>{fieldErrors.nominee_address&&<small className="application-field-error">{fieldErrors.nominee_address}</small>}</label>
        {nomineeForm.nominee_party_id&&<small className="field-wide muted-copy">Nominee details were copied from the selected party. You may edit these fields. If that party is updated later, the linked nominee details will sync again.</small>}
        <label>Preferred language<select name="communication_language" required value={nomineeForm.communication_language||''} onChange={event=>setNominee('communication_language',event.target.value)} disabled={busy}><option value="">Choose language</option>{languages.map(value=><option key={value} value={value}>{value}</option>)}</select>{fieldErrors.communication_language&&<small className="application-field-error">{fieldErrors.communication_language}</small>}</label>
        <fieldset className="communication-channel-options"><legend>Preferred communication channels</legend>{channels.map(value=><label key={value}><input type="checkbox" name="communication_channels" value={value} checked={(nomineeForm.communication_channels||[]).includes(value)} onChange={event=>toggleChannel(value,event.target.checked)} disabled={busy}/>{value}</label>)}{fieldErrors.communication_channels&&<small className="application-field-error">{fieldErrors.communication_channels}</small>}</fieldset>
        <div className="form-actions"><button type="submit" value="DRAFT" disabled={busy}>Save draft</button><button type="submit" value="COMPLETE" className="accent" disabled={busy}>Complete tab</button></div>
      </form>
    </section>;
  }
  useEffect(()=>{
    if(tab==='Communication' && detail?.application_number && !busy && nomineeDirty.current){
      nomineeDirty.current=false;
      drafts.schedule('communication',nomineeForm);
    }
  },[nomineeForm]);
  useEffect(()=>{
    if(tab==='Co-applicants & Guarantors' && partyDirty.current){
      partyDirty.current=false;
      drafts.schedule('co_applicants_guarantors',{parties:partyDraft});
    }
  },[partyDraft]);
  const checklist=detail?.document_checklist||[];
  const requirements=detail?.document_requirements||[];
  const documentOptions=requirements.length?requirements:checklist.map(item=>({
    code:item.document_code||item.code,label:item.name||item.document_code||item.code,
    upload_code:item.document_code||item.code,mandatory:item.mandatory,allowed_formats:item.allowed_formats,max_size_mb:item.max_size_mb,applies_to:item.master_config?.applies_to
  }));
  const selectedDocument=documentOptions.find(item=>item.upload_code===documentChoice);
  const unavailableCount=requirements.filter(item=>item.mandatory&&!item.upload_code&&!item.uploaded).length;
  const documentLocked=Boolean(detail?.sales_locked||!intakeAccess.operations||busy);
  function chooseDocument(code){
    setDocumentChoice(code);setFieldErrors(current=>({...current,document_code:''}));
    const form=documentUploadForm.current;
    // Center the requested upload controls away from the sticky case headers.
    // Focus the file input without undoing that scroll; cleared errors must not
    // move keyboard focus back to the document selector.
    form?.scrollIntoView({block:'center',inline:'nearest'});
    form?.querySelector('[name="file"]')?.focus({preventScroll:true});
  }

  const [documentFilter,setDocumentFilter]=useState('ALL');
  const [documentPartyFilter,setDocumentPartyFilter]=useState('ALL');
  const evidenceParties=documentPartyOptions(detail?.sections?.find(item=>item.section_code==='co_applicants_guarantors')?.payload);
  useEffect(()=>{setDocumentPartyFilter('ALL');},[activeCase]);
  const workflowStages=(detail?.workflow_stages||[]).slice().sort((a,b)=>(a.sort_order||0)-(b.sort_order||0));
  const currentStageIndex=workflowStages.findIndex(item=>item.label===detail?.stage);
  const currentStage=workflowStages[currentStageIndex];
  const configuredTabs=detail?.product_configuration?.application_stage?.tabs;
  const baseTabs=intakeAccess.data&&Array.isArray(configuredTabs)?configuredTabs:EMPTY_TABS;
  const visibleTabs=detail?.application_number&&!baseTabs.some(x=>(typeof x==='string'?x:x.label)==='Query')
    ?[...baseTabs,{code:'query',label:'Query',required:false,screen_key:'Query'}]:baseTabs;
  const tabStatuses=applicationTabStatuses(visibleTabs,detail?.application_readiness,detail?.sections,detail?.step_state);
  useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview);},[preview]);
  useEffect(()=>{setDocumentChoice('');setDocumentFile(null);setPreview(null);},[activeCase,tab]);
  const pendingQueries=detail?.queries?.filter(q=>['OPEN','RESPONDED','REOPENED'].includes(q.status))||[];
  const blocked=detail?.application_readiness?.ready===false||!detail?.application_readiness?.items?.length||pendingQueries.length>0;
  const sectionItems=visibleTabs.flatMap((item,index)=>{
    const name=typeof item==='string'?item:item.label;
    if(!name||name==='Timeline'||(name==='Query'&&!detail?.queries?.length))return [];
    const code=(typeof item==='object'&&item.code)||name.toLowerCase().replaceAll(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'');
    const children=typeof item==='object'&&Array.isArray(item.submenus)?item.submenus.filter(child=>child.active!==false):[];
    const icon=(typeof item==='object'&&item.icon)||({Summary:'dashboard',Borrower:'employees',Financial:'fees',
      'Co-applicants & Guarantors':'employees',References:'employees',Communication:'notifications',
      Documents:'documents',PSR:'checklist',Fees:'charges',Timeline:'history'})[name]||'register';
    const status=tabStatuses[index]||{};
    const meta=status.status==='Pending'?'Pending':status.status;
    if(children.length)return children.map(child=>({id:`application-stage-${code}-${child.code||child.label}`,label:`${name} · ${child.label}`,icon:child.icon||icon,active:tab===name&&((name==='PSR'&&psrSubTab===child.code)||(name!=='PSR'&&customSubTab===child.code)),status:status.done?'Completed':status.pending?'In Progress':'Pending',meta,onSelect:()=>{setTab(name);if(name==='PSR')setPsrSubTab(child.code);else setCustomSubTab(child.code);}}));
    return [{id:`application-stage-${code}-${index}`,label:name,icon,active:tab===name,status:status.done?'Completed':status.pending?'In Progress':'Pending',meta,onSelect:()=>setTab(name)}];
  });
  const stageMenuItems=workflowStages.map((stage,index)=>{
    const state=index<currentStageIndex?'completed':index===currentStageIndex?'current':'locked';
    const steps=(stage.steps||[]).slice().sort((a,b)=>(a.sort_order||0)-(b.sort_order||0));
    return {id:`stage-${stage.code||stage.label}`,label:stage.label||stage.code,number:stage.sort_order||index+1,status:state,icon:'stage',selected:index===currentStageIndex,navigationDisabled:index!==currentStageIndex||!intakeAccess.navigate,onToggle:()=>{if(index===currentStageIndex)setSelectedWorkflowStage(stage.code||stage.label);},

      children:steps.map((step,stepIndex)=>{
        let status=workflowStepStatus({stageState:state,stepState:detail?.step_state,stepLabel:step.label,currentStep:detail?.step});
        let meta;
        if(step.code==='application_entry'&&detail?.application_readiness){
          const requiredTabs=tabStatuses.filter(item=>item.required&&item.blocked_at_this_stage);
          status=requiredTabs.length||blocked?'In Progress':'Completed';
          if(requiredTabs.length)meta=`${requiredTabs.length} tabs pending`;
        }
        if(step.code==='documents_upload'&&state==='current'){
          const documents=detail?.document_requirements?.filter(item=>item.mandatory)||[];
          if(documents.length){const missing=documents.filter(item=>!item.uploaded);status=missing.length?'In Progress':'Completed';meta=missing.length?missing.length+' missing':undefined;}
        }
        const tabName=({'Lead Registration':'Summary','Application Entry':'Borrower','Documents Upload':'Documents','PSR Upload':'PSR','Sales Submission':'Summary'})[step.label]||'Summary';
        const leadNotConverted=!detail?.application_number&&!detail?.legacy_application_id;
        const unavailable=state==='locked'||!intakeAccess.operations||(leadNotConverted&&step.label!=='Lead Registration');
        return {id:`step-${stage.code||stage.label}-${step.code||stepIndex}`,label:step.label,status,meta,locked:unavailable,disabled:unavailable,active:selectedWorkflowStage===(stage.code||stage.label)&&selectedWorkflowStep===step.label,onSelect:()=>{if(unavailable)return;setSelectedWorkflowStage(stage.code||stage.label);setSelectedWorkflowStep(step.label);setTab(tabName);}};
      })};
  });
  if(detail?.application_number&&intakeAccess.data&&visibleTabs.some(item=>(typeof item==='string'?item:item.label)==='Timeline'))stageMenuItems.push({id:'application-history',label:'Application history',icon:'history',dialog:true,active:historyPopup,onSelect:()=>setHistoryPopup(true)});
  useEffect(()=>{
    const id=detail?.application_number||detail?.lead_number;
    onRibbonContext?.(detail?{title:`${detail.application_number?'Applications':'Leads'}  ›  ${id||'Application' }  ›  ${detail.step||'Application details'}`,stageChip:`${detail.stage||'Application'} · ${detail.step||'Lead Registration'}`,sectionItems,activeSectionId:sectionItems.find(item=>item.active)?.id||null}:{title:directDetail?'Applications  ›  Loading application':'Leads',stageChip:null,sectionItems:[],activeSectionId:null});
    return ()=>onRibbonContext?.(null);
  },[detail?.application_number,detail?.lead_number,detail?.stage,detail?.step,directDetail,onRibbonContext,visibleTabs,tab,psrSubTab,customSubTab]);
  return <div className={"application-stage-page"+(directDetail?" application-detail-mode":"")}>
    {!directDetail&&<section className="panel application-stage-filters">
      <label>Branch<select value={selectedBranch} onChange={e=>{setSelectedBranch(e.target.value);onBranchChange?.(Number(e.target.value));setLead(current=>({...current,branch_id:e.target.value,sourcing_employee_id:''}));}}>{options.branches.map(x=><option key={x.id} value={x.id}>{x.name} · {x.branch_code}</option>)}</select></label>
      <label>Search<input type="search" value={filters.search} placeholder="Name, mobile, PAN or application number" onChange={e=>setFilters({...filters,search:e.target.value})}/></label>
      <label>Status<select value={filters.status} onChange={e=>setFilters({...filters,status:e.target.value})}><option value="">All</option><option>Lead</option><option>Draft</option><option>Submitted</option><option>Rejected</option><option>Cancelled</option></select></label>
      <label>Product<select value={filters.product_code} onChange={e=>setFilters({...filters,product_code:e.target.value})}><option value="">All</option>{options.products.map(p=><option key={p.id} value={p.product_code}>{p.product_name||p.product_code} / {p.sub_product_code}</option>)}</select></label>
      <label>SM / BM<select value={filters.sourcing_employee_id} onChange={e=>setFilters({...filters,sourcing_employee_id:e.target.value})}><option value="">All assigned officers</option>{employees.map(item=><option key={item.id} value={item.id}>{item.full_name} · {item.employee_code} · {item.role_code}</option>)}</select></label>
      <label>Source<select value={filters.source} onChange={e=>setFilters({...filters,source:e.target.value})}><option value="">All sources</option>{Array.from(new Set(options.products.flatMap(p=>p.configuration?.application_stage?.sources||[]))).map(source=><option key={source}>{source}</option>)}</select></label>
      <label>From date<input type="date" value={filters.from_date} onChange={e=>setFilters({...filters,from_date:e.target.value})}/></label>
      <label>To date<input type="date" value={filters.to_date} onChange={e=>setFilters({...filters,to_date:e.target.value})}/></label>
    </section>}
    {!detail&&!directDetail&&<div className="case-compact-actions"><CaseInfoPopup label="Leads and applications" title="Leads and applications" dialogClassName="case-wide-dialog" triggerContent={<>Leads and applications <span className="status-pill">{leads.length}</span></>}><div className="register-head"><small>{leads.length} records</small><a href={'/api/los/application/leads/export.csv?'+new URLSearchParams({...filters,...(selectedBranch?{branch_id:String(selectedBranch)}:{})}).toString()} target="_blank" rel="noreferrer">Export CSV</a></div>
      {leadStatus!=='ready'||!leads.length?<LoadState pending={leadStatus==='pending'} error={leadStatus==='error'?'Could not load leads.':''} empty="No leads match these filters." onRetry={loadLeads}/>:<div className="table-scroll"><table><thead><tr><th>Lead / Application</th><th>Customer</th><th>Branch</th><th>SM / BM</th><th>Product</th><th>Amount</th><th>Stage</th><th>Status</th><th>Open</th></tr></thead><tbody>{leads.map(x=><tr key={x.id}><td>{x.application_number||x.lead_number}</td><td>{x.customer_name}<small>{maskMobile(x.mobile)} · {x.pan||'PAN pending'}</small></td><td>{x.branch_name_snapshot}</td><td>{x.sourcing_employee_name_snapshot}<small>{x.sourcing_employee_code_snapshot} · {x.sourcing_employee_role_snapshot}</small></td><td>{x.product_name||x.product_code} / {x.sub_product_code}</td><td>{formatIndianAmount(x.requested_amount)}</td><td>{x.stage} · {x.step}</td><td>{x.status}</td><td><button type="button" onClick={()=>loadCase(x.id)}>Open</button></td></tr>)}</tbody></table></div>}</CaseInfoPopup></div>}
    {!detail&&!directDetail&&<section className="panel application-my-tasks"><div className="register-head"><div><h2>My Tasks</h2><small>{tasks.length} Application-stage cases waiting on your role</small></div></div><div className="table-scroll"><table><thead><tr><th>Lead / Application</th><th>Customer</th><th>Branch</th><th>SM / BM</th><th>Current step</th><th>Owner</th><th>TAT age</th><th></th></tr></thead><tbody>{tasks.map(item=><tr key={item.id}><td>{item.application_number||item.lead_number}</td><td>{item.customer_name}</td><td>{item.branch_name_snapshot}</td><td>{item.sourcing_employee_name_snapshot} · {item.sourcing_employee_role_snapshot}</td><td>{item.step}</td><td>{item.owner_role||'—'}</td><td>{item.age_hours} h</td><td><button type="button" onClick={()=>loadCase(item.id)}>Open</button></td></tr>)}{!tasks.length&&<tr><td colSpan="8">No Application-stage tasks for this branch.</td></tr>}</tbody></table></div></section>}
    {!detail&&!directDetail&&canCreate&&<section className="panel entry application-stage-form"><div className="register-head"><div><h2>New Lead</h2><small>Branch and sourcing officer are snapshotted when the lead is registered.</small></div></div>
      <form className="form-grid" noValidate onSubmit={submitLead}>
        <h3 className="field-wide lead-group-heading">Product and sourcing</h3>
        <label>Product<select name="product_code" required aria-invalid={Boolean(fieldErrors.product_code)} value={lead.product_code&&lead.sub_product_code?lead.product_code+'::'+lead.sub_product_code:''} onChange={e=>{const item=options.products.find(p=>p.product_code+'::'+p.sub_product_code===e.target.value);setLeadField('product_code',item?.product_code||'');setLead(current=>({...current,sub_product_code:item?.sub_product_code||''}));}}><option value="">Choose approved product</option>{options.products.map(p=><option key={p.id} value={p.product_code+'::'+p.sub_product_code}>{p.product_name||p.product_code} / {p.sub_product_code}</option>)}</select>{fieldErrors.product_code&&<small className="application-field-error">{fieldErrors.product_code}</small>}</label>
        <label>Branch<select name="branch_id" required aria-invalid={Boolean(fieldErrors.branch_id)} value={lead.branch_id||selectedBranch} onChange={e=>{setLeadField('branch_id',e.target.value);setLead(current=>({...current,sourcing_employee_id:''}));setSelectedBranch(e.target.value);}}>{options.branches.map(x=><option key={x.id} value={x.id}>{x.name} · {x.branch_code}</option>)}</select>{fieldErrors.branch_id&&<small className="application-field-error">{fieldErrors.branch_id}</small>}</label>
        <label>SM / BM<select name="sourcing_employee_id" required aria-invalid={Boolean(fieldErrors.sourcing_employee_id)} value={lead.sourcing_employee_id||''} onChange={e=>setLeadField('sourcing_employee_id',e.target.value)}><option value="">Choose active SM or BM</option>{employees.map(e=><option key={e.id} value={e.id}>{e.full_name} · {e.employee_code} · {e.role_code}</option>)}</select>{fieldErrors.sourcing_employee_id&&<small className="application-field-error">{fieldErrors.sourcing_employee_id}</small>}</label>
        <h3 className="field-wide lead-group-heading">Applicant information</h3>
        <label>Customer name<input required minLength="2" name="customer_name" aria-invalid={Boolean(fieldErrors.customer_name)} value={lead.customer_name||''} onChange={e=>setLeadField('customer_name',e.target.value)}/>{fieldErrors.customer_name&&<small className="application-field-error">{fieldErrors.customer_name}</small>}</label>
        <label>Mobile<input required pattern="[6-9][0-9]{9}" maxLength="10" name="mobile" aria-invalid={Boolean(fieldErrors.mobile)} value={lead.mobile||''} onChange={e=>setLeadField('mobile',e.target.value)}/>{fieldErrors.mobile&&<small className="application-field-error">{fieldErrors.mobile}</small>}</label>
        <label>PAN (optional)<input name="pan" pattern="[A-Za-z]{5}[0-9]{4}[A-Za-z]" maxLength="10" aria-invalid={Boolean(fieldErrors.pan)} value={lead.pan||''} onChange={e=>setLeadField('pan',e.target.value.toUpperCase())}/>{fieldErrors.pan&&<small className="application-field-error">{fieldErrors.pan}</small>}</label>
        <label>Email<input name="email" type="email" aria-invalid={Boolean(fieldErrors.email)} value={lead.email||''} onChange={e=>setLeadField('email',e.target.value)}/>{fieldErrors.email&&<small className="application-field-error">{fieldErrors.email}</small>}</label>
        <label>Date of birth<input name="date_of_birth" required type="date" aria-invalid={Boolean(fieldErrors.date_of_birth)} value={lead.date_of_birth||''} onChange={e=>setLeadField('date_of_birth',e.target.value)}/>{fieldErrors.date_of_birth&&<small className="application-field-error">{fieldErrors.date_of_birth}</small>}</label>
        <h3 className="field-wide lead-group-heading">Loan requirement and source</h3>
        <label>Loan amount (₹)<input name="requested_amount" required type="number" min={currentProduct?.amount_min||0.01} max={currentProduct?.amount_max||undefined} step="0.01" aria-invalid={Boolean(fieldErrors.requested_amount)} value={lead.requested_amount||''} onChange={e=>setLeadField('requested_amount',e.target.value)}/>{fieldErrors.requested_amount&&<small className="application-field-error">{fieldErrors.requested_amount}</small>}</label>
        <label>Tenure (months)<input name="tenure_months" required type="number" min={currentProduct?.tenure_min||1} max={currentProduct?.tenure_max||undefined} aria-invalid={Boolean(fieldErrors.tenure_months)} value={lead.tenure_months||''} onChange={e=>setLeadField('tenure_months',e.target.value)}/>{fieldErrors.tenure_months&&<small className="application-field-error">{fieldErrors.tenure_months}</small>}</label>
        <label>Loan purpose<input maxLength="255" name="loan_purpose" value={lead.loan_purpose||''} onChange={e=>setLeadField('loan_purpose',e.target.value)}/><small className="application-field-error">{fieldErrors.loan_purpose}</small></label>
        <label>Source<input list="application-stage-sources" name="source" value={lead.source||''} onChange={e=>setLeadField('source',e.target.value)} required/><datalist id="application-stage-sources">{(currentProduct?.configuration?.application_stage?.sources||[]).map(v=><option key={v} value={v}/>)}</datalist><small className="application-field-error">{fieldErrors.source}</small></label>
        <label>Source name / code<input name="source_name_code" value={lead.source_name_code||''} onChange={e=>setLeadField('source_name_code',e.target.value)}/><small className="application-field-error">{fieldErrors.source_name_code}</small></label>
        <label className="field-wide">Remarks<textarea name="remarks" value={lead.remarks||''} onChange={e=>setLeadField('remarks',e.target.value)}/><small className="application-field-error">{fieldErrors.remarks}</small></label>
        <h3 className="field-wide lead-group-heading">Duplicate match review (only if needed)</h3>
        <label>Duplicate override reason code<select name="duplicate_override_reason_code" value={lead.duplicate_override_reason_code||''} onChange={e=>setLeadField('duplicate_override_reason_code',e.target.value)}><option value="">Choose only when proceeding with a match</option>{(options.duplicate_override_reasons||[]).map(reason=><option key={reason.code} value={reason.code}>{reason.code} · {reason.text}</option>)}</select><small className="application-field-error">{fieldErrors.duplicate_override_reason_code}</small></label>
        <label>Duplicate override notes<input name="duplicate_override_reason" value={lead.duplicate_override_reason||''} onChange={e=>setLeadField('duplicate_override_reason',e.target.value)}/><small className="application-field-error">{fieldErrors.duplicate_override_reason}</small></label>
        {!!duplicateMatches.length&&<div className="application-duplicate-matches" role="status"><strong>Possible matching cases</strong>{duplicateMatches.map(match=><div key={match.id}><span>{match.application_number||match.lead_number} · {match.customer_name} · {match.status} · {match.stage}</span><button type="button" onClick={()=>loadCase(match.id)}>Open match</button></div>)}<small>Select a configured reason code to proceed. An active same-product PAN match requires Admin override.</small></div>}
        <GuardedAction className="accent" disabled={busy||!canCreate} reason={busy?'An action is in progress.':'Your role does not permit creating leads.'}>{busy?'Saving…':'Save lead'}</GuardedAction>
      </form>
    </section>}

    {directDetail&&!detail&&<LoadState pending={!error} error="Could not open the application." onRetry={()=>{setError('');loadCase(initialLeadId);}}/>}
    {detail&&<><section className="case-summary-strip enterprise-reference-summary" aria-label="Application summary">
      <div className="enterprise-case-identity"><h1 className="enterprise-case-title">{detail.application_number?'Loan Application':'Lead application'}</h1>
        <div className="case-id-chip static"><span>{detail.application_number?'Application ID':'Lead ID'}</span><strong>{detail.application_number||detail.lead_number}</strong></div>
        <span className={`case-status-chip status-${String(detail.status||'').toLowerCase().replaceAll(/[^a-z0-9]+/g,'-')}`}>{detail.status}</span>
        <div className="enterprise-case-identifiers">{detail.customer_name&&<small className="enterprise-case-customer"><UserRound size={13} aria-hidden="true"/>{detail.customer_name}</small>}{detail.customer_code&&<small>Customer <strong>{detail.customer_code}</strong></small>}</div></div>
      <div className="enterprise-case-metrics">
        <div className="case-summary-item"><Coins aria-hidden="true"/><span>Requested amount</span><strong>{formatIndianAmount(detail.requested_amount)}</strong></div>
        <div className="case-summary-item product-summary"><Tag aria-hidden="true"/><span>Product</span><strong>{displayName(detail.product_name||detail.product_code)}</strong><small>{displayName(detail.sub_product_code||'Standard')}</small></div>
        <div className="case-summary-item"><Landmark aria-hidden="true"/><span>Branch</span><strong>{detail.branch_name||detail.branch_name_snapshot||`Branch ${detail.branch_id||branch}`}</strong></div>
      </div>
      <CaseInfoPopup label="More application details" title="Application details" triggerContent={<span>⋯</span>} triggerClassName="case-details-icon" dialogClassName="case-details-drawer"><CaseIdentityDetails detail={detail}/><div className="case-info-details case-identity-extra"><span>SM / BM <strong>{detail.sourcing_employee_name_snapshot||'—'}{detail.sourcing_employee_role_snapshot?` · ${detail.sourcing_employee_role_snapshot}`:''}</strong></span><span>Tenure <strong>{detail.tenure_months||'—'} months</strong></span><span>Stage <strong>{detail.stage||'Application'}</strong></span><span>Source <strong>{detail.source||'—'}</strong></span><span>Created on <strong>{formatDate(detail.created_at)}</strong></span></div></CaseInfoPopup>
    </section>
      <div className={'application-detail-layout enterprise-intake-layout'+(detail.application_number?' has-readiness':'')}><aside className="application-detail-menu intake-stage-panel">
      {((session?.role_codes||[]).some(code=>['BM','ADMIN','SUPER_ADMIN'].includes(code))&&!detail.sourcing_employee_id&&!detail.sourcing_employee_name_snapshot)&&<details className="application-sourcing-change"><summary>Change sourcing officer</summary><form className="form-grid" onSubmit={saveSourcingChange}><label>Active SM / BM<select name="employee_id" required value={sourcingChange.employee_id} onChange={e=>setSourcingChange({...sourcingChange,employee_id:e.target.value})}><option value="">Choose officer</option>{employees.map(item=><option key={item.id} value={item.id}>{item.full_name} · {item.employee_code} · {item.role_code}</option>)}</select><small className="application-field-error">{fieldErrors.employee_id}</small></label><label>Reason<input name="reason" required minLength="3" value={sourcingChange.reason} onChange={e=>setSourcingChange({...sourcingChange,reason:e.target.value})}/><small className="application-field-error">{fieldErrors.reason}</small></label><button className="accent" disabled={busy}>Save assignment</button></form></details>}
      <CaseStageNavigation horizontal actions={detail.legacy_application_id&&detail.application_number&&<StageMovePanel key={detail.legacy_application_id} request={request} path={'/branches/'+detail.branch_id+'/cases/'+encodeURIComponent(detail.application_number)} record={{...detail,id:detail.legacy_application_id,sub_stage:detail.step}} onUpdated={()=>loadCase(activeCase,true)} onNavigate={item=>{if(item.tab)setTab(item.tab);if(item.step)setSelectedWorkflowStep(item.step);}}/>} position={<CurrentWorkflowPosition stage={detail.stage} step={detail.step} viewedStage={selectedWorkflowStage?(workflowStages.find(item=>(item.code||item.label)===selectedWorkflowStage)?.label||selectedWorkflowStage):undefined} viewedStep={selectedWorkflowStep}/>} items={stageMenuItems} employeeKey={session?.employee_code||'guest'} activeId={`step-${selectedWorkflowStage||currentStage?.code||currentStage?.label}-${workflowStages.find(stage=>stage.code===(selectedWorkflowStage||currentStage?.code||currentStage?.label)||stage.label===(selectedWorkflowStage||currentStage?.code||currentStage?.label))?.steps?.find(step=>step.label===selectedWorkflowStep)?.code||''}`} />

      </aside><main className="application-detail-content">

      {!detail.application_number&&!detail.legacy_application_id&&tab==='Summary'&&<section className="panel application-lead-preview"><h2>Lead details</h2><dl><div><dt>Customer</dt><dd>{detail.customer_name||'—'}</dd></div><div><dt>Mobile</dt><dd>{maskMobile(detail.mobile)}</dd></div><div><dt>PAN</dt><dd>{detail.pan||'Not provided'}</dd></div><div><dt>Email</dt><dd>{detail.email||'—'}</dd></div><div><dt>Purpose</dt><dd>{detail.loan_purpose||'—'}</dd></div><div><dt>Source</dt><dd>{detail.source||'—'}</dd></div></dl></section>}
      {intakeAccess.operations&&!detail.application_number&&!detail.legacy_application_id&&<CustomerOnboarding key={detail.id} detail={detail} request={request} onComplete={completeCustomer} onError={setError} onNotice={setNotice}/>}
      {detail.application_number&&<>
      {detail.customer_code&&<section className="panel customer-registered" role="status"><strong>Customer ID: {detail.customer_code}</strong><span>Registered · KYC verification remains a separate check.</span></section>}
      <CaseStepTabs steps={intakeAccess.operations?(stageMenuItems[currentStageIndex]?.children||[]):[]} activeLabel={selectedWorkflowStep||detail?.step} onQuery={detail?.application_number&&detail?.queries?.length?()=>setTab('Query'):undefined} queryCount={detail?.queries?.length||0} queryActive={queryPopup} raiseQuery={detail?.application_number?<ApplicationCaseQueries key={activeCase} raiseOnly readOnly={detail.sales_locked||!intakeAccess.operations} request={request} branch={detail.branch_id} number={detail.application_number} documents={detail.documents||[]} onChanged={async()=>{await drafts.flush();await loadCase(activeCase,true,true);}}/>:null}/>
      {intakeAccess.data&&sectionItems.length>0&&<div className="application-stage-tabs application-section-strip" role="navigation" aria-label="Application sections">{sectionItems.filter(item=>item.label!=='Query').map(item=><button key={item.id} type="button" className={item.active?'selected':''} aria-current={item.active?'page':undefined} onClick={()=>{setSelectedWorkflowStage(currentStage?.code||currentStage?.label||'Application');setSelectedWorkflowStep(({Summary:'Sales Submission',Documents:'Documents Upload',PSR:'PSR Upload'})[item.label]||'Application Entry');item.onSelect();}}><span className={item.status==='Completed'?'tab-complete':item.status==='In Progress'?'tab-pending':''}>{item.status==='Completed'?'✓ ':item.status==='In Progress'?'○ ':''}{item.label}</span><small>{item.meta}</small></button>)}</div>}
        <div className="entry-clocks">
          <CaseInfoPopup label="Workflow status" title="Workflow status"><Clock label="Application" clock={detail.application_clocks?.stage}/><Clock label={detail.step} clock={detail.application_clocks?.step}/></CaseInfoPopup>
          <small role="status">{drafts.message}</small>{!detail?.sales_locked&&<label>Reason for modifying saved data<input value={changeReason} maxLength={500} onChange={e=>setChangeReason(e.target.value)}/>{fieldErrors.change_reason&&<small role="alert">{fieldErrors.change_reason}</small>}</label>}
        </div>
        <ApplicationQueries key={activeCase+'-'+tab} detail={detail} tab={tab} roles={session?.role_codes||[]} request={request}
          parties={partyDraft} refresh={async()=>{await drafts.flush();await loadCase(activeCase,true);}}/>
        {pendingQueries.length>0&&<p>Resolve {pendingQueries.length} pending queries in Query inbox before submission.</p>}
        {Boolean(detail.sales_locked)&&<p>Sales Submission is complete. Application details are read-only.</p>}
        {historyPopup&&<CaseHistoryPopup key={activeCase} timeline history={detail.timeline||[]} onClose={()=>setHistoryPopup(false)}/>}
        {customerEditOtp.popup}
        {queryPopup&&<CaseQueryPopup key={activeCase} onClose={()=>setQueryPopup(false)}><ApplicationCaseQueries embedded readOnly={detail.sales_locked||!intakeAccess.operations} request={request} branch={detail.branch_id} number={detail.application_number} documents={detail.documents||[]} onChanged={async()=>{await drafts.flush();await loadCase(activeCase,true,true);}}/></CaseQueryPopup>}
        <fieldset className="entry-fields" disabled={tab!=='Documents'&&(detail.sales_locked||!intakeAccess.operations)}>
        {tab==='Unavailable'&&<section className="panel" role="status"><h2>Application details</h2><p>This workspace is not available to your role.</p></section>}
        {tab==='Borrower'&&<><RegisteredCustomerProfile profile={detail.customer_profile}/>{renderFields(borrowerFields,'borrower','Borrower')}</>}
        {tab==='Financial'&&renderFields(financialFields,'employment_income','Employment and Income')}
        {tab==='Fees'&&<section className="panel entry application-stage-form"><div className="section-title"><div><span className="eyebrow">POLICY ENGINE · CURRENT QUOTE</span><h2>Fee breakup</h2></div></div><p className="muted-copy">This estimate uses the requested amount. The accepted sanctioned amount and fee snapshot are locked at sanction.</p>{detail.fee_breakup?<><div className="table-scroll"><table><thead><tr><th>Charge</th><th>Base</th><th>GST</th><th>Total</th></tr></thead><tbody>{(detail.fee_breakup.charges||[]).map((fee,index)=><tr key={`${fee.charge_code}-${index}`}><td>{displayName(fee.name||fee.charge_code)}</td><td>{formatIndianAmount(fee.base)}</td><td>{formatIndianAmount(fee.gst)}</td><td>{formatIndianAmount(fee.total)}</td></tr>)}</tbody><tfoot><tr><th>Total fees</th><td></td><td></td><th>{formatIndianAmount(detail.fee_breakup.total_fees||detail.fee_breakup.total_charges)}</th></tr></tfoot></table></div><p><strong>Net disbursal estimate: {formatIndianAmount(detail.fee_breakup.net_disbursal)}</strong></p></>:<p className="empty">No approved charge mapping is available for this product.</p>}</section>}
        {tab==='References'&&renderFields(referenceFields,'references','References')}
        {tab==='Co-applicants & Guarantors'&&renderParties()}
        {tab==='Communication'&&renderNomineeAndCommunication()}
        {tab==='Summary'&&<section className="panel entry"><h2>Application checklist</h2>{(()=>{const pending=tabStatuses.filter(item=>item.required&&item.blocked_at_this_stage);return <div className="application-tab-readiness" role="status"><strong>{pending.length?`In progress · ${pending.length} tabs pending`:blocked?'Review outstanding requirements before submitting.':'All mandatory Application tabs are complete'}</strong>{pending.map(item=><div key={item.code}><span>Pending · {item.label}</span><button type="button" className="text-button" onClick={()=>{const target=({Borrower:'Borrower',Financial:'Financial',Documents:'Documents',References:'References',Communication:'Communication','Co-applicants & Guarantors':'Co-applicants & Guarantors'})[item.label]||item.label;setTab(target);}}>Go to {item.label}</button></div>)}</div>;})()}<CaseInfoPopup label="All step statuses" dialogClassName="case-wide-dialog"><div className="table-scroll"><table><thead><tr><th>Step</th><th>Status</th></tr></thead><tbody>{Object.entries(detail.step_state||{}).map(([k,v])=><tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody></table></div></CaseInfoPopup><GuardedAction className="accent" type="button" onClick={submitSales} disabled={busy||blocked||detail.sales_locked||Boolean(tabStatuses.some(item=>item.required&&item.blocked_at_this_stage))} reason={busy?'An action is in progress.':detail.sales_locked?'Sales submission is complete; this application is read-only.':'Resolve pending queries and complete required application readiness checks.'}>Sales Submission</GuardedAction>{tabStatuses.some(item=>item.required&&item.blocked_at_this_stage)&&<small className="form-disabled-reason">Complete the pending required tabs above before Sales Submission.</small>}</section>}
        {tab==='Documents'&&<section className="panel entry application-stage-form application-documents-panel">
          <div className="document-panel-header"><div><h2>Documents Upload</h2><p>Upload required evidence. Pre-Ops verifies it after Sales Submission.</p></div><button type="button" className="secondary" disabled={busy} onClick={()=>loadCase(activeCase,true)}>Refresh checklist</button></div>
          <CaseInfoPopup label="Upload documents" dialogClassName="case-wide-dialog">
          {unavailableCount>0&&<div className="document-config-notice" role="status"><strong>{unavailableCount} mandatory document {unavailableCount===1?'type needs':'types need'} configuration review.</strong> Greyed-out options cannot be uploaded yet. Ask the checker to review Masters → Products → Documents. If not mapped, the product maker must map the approved version and obtain approval. Then refresh this checklist.</div>}
          <form ref={documentUploadForm} className="application-document-upload" onSubmit={uploadDocument}>
            <label>Document<select name="document_code" required value={documentChoice} disabled={documentLocked} onChange={e=>setDocumentChoice(e.target.value)} aria-invalid={Boolean(fieldErrors.document_code)}><option value="">Choose checklist document</option>{documentOptions.map(item=><option key={item.code} value={item.upload_code||'unavailable:'+item.code} disabled={!item.upload_code}>{item.label}{item.mandatory?' · Mandatory':''}{!item.upload_code?' · '+(item.configuration_reason||'Not configured'):''}</option>)}</select>{fieldErrors.document_code&&<small className="application-field-error">{fieldErrors.document_code}</small>}</label>
            <DocumentPartySelect key={documentChoice} options={evidenceParties.filter(p=>!selectedDocument?.applies_to?.filter(Boolean).length||selectedDocument.applies_to.includes(p.value==="BORROWER"?"BORROWER":p.label.startsWith("Guarantor")?"GUARANTOR":"CO_BORROWER"))} disabled={documentLocked} defaultValue="BORROWER"/>
            <label>File<input type="file" name="file" required disabled={documentLocked} accept={selectedDocument?.allowed_formats?.map(format=>'.'+String(format).replace(/^\./,'')).join(',')||undefined} aria-invalid={Boolean(fieldErrors.file)} onChange={e=>{const file=e.target.files?.[0];setDocumentFile(file||null);setPreview(file?URL.createObjectURL(file):null);}}/>{fieldErrors.file&&<small className="application-field-error">{fieldErrors.file}</small>}{selectedDocument&&<small>{selectedDocument.allowed_formats?.join(', ')} · up to {selectedDocument.max_size_mb} MB</small>}</label>
            <div className="document-upload-options"><label><input type="checkbox" name="password_protected" value="true" disabled={documentLocked}/>Password protected PDF</label><label><input type="checkbox" name="received_physically" value="true" disabled={documentLocked}/>Received physically</label></div>
            <GuardedAction className="accent document-upload-button" disabled={documentLocked||!selectedDocument||!documentFile} reason={documentLocked?'Document uploads are locked or in progress.':!selectedDocument?'Choose an approved document type.':'Select a document file to upload.'}>{busy?'Uploading…':'Upload'}</GuardedAction>
          </form>
          {detail.sales_locked?<small className="form-disabled-reason">Application is locked after Sales Submission.</small>:!selectedDocument||!documentFile?<small className="form-disabled-reason">Choose an available document and a file to enable Upload.</small>:null}
          {busy&&<small role="status"><progress aria-label="Uploading document"/> Uploading document…</small>}
          {preview&&<CaseInfoPopup label="Preview selected file" dialogClassName="case-document-preview-dialog"><div className="case-document-preview-frame"><iframe title="Selected document preview" src={preview}/></div></CaseInfoPopup>}
          <ApplicationDocumentChecklist requirements={requirements} onChoose={chooseDocument} locked={documentLocked}/>
          </CaseInfoPopup>
          <div className="document-panel-header document-upload-history"><h3>Uploaded files <small>({(detail.documents||[]).length})</small></h3><label>Filter<select value={documentFilter} onChange={e=>setDocumentFilter(e.target.value)}><option value="ALL">All documents</option><option value="REJECTED">Rejected Docs</option></select></label><DocumentPartyFilter options={evidenceParties} value={documentPartyFilter} onChange={setDocumentPartyFilter}/></div>
          <CaseDocumentList full files={(detail.documents||[]).filter(x=>(documentFilter==='ALL'||x.review_status==='REJECTED')&&evidenceForParty(x,documentPartyFilter)).map(x=>({...x,category:x.category||x.document_code}))} urlFor={x=>'/api/los/application/cases/'+activeCase+'/documents/'+x.id+'/download'} partyLabel={x=>evidencePartyLabel(x.party_reference,evidenceParties)}/></section>}
        {tab==='PSR'&&<>{renderFields([['visit_date','Visit date','date'],['officer','Field officer','text'],['visit_notes','Field visit notes','text']],'psr','PSR Upload')}{(()=>{const rules=detail.product_configuration?.application_stage||{};const allowed=(rules.psr_photo_allowed_formats||[]).map(value=>String(value).replace(/^\./,'').toUpperCase());const maxMb=Number(rules.psr_photo_max_size_mb)||0;const minCount=Number(rules.psr_photo_min_count)||0;const maxCount=Number(rules.psr_photo_max_count)||0;const requiredTypes=rules.psr_photo_required_types||[];const configured=allowed.length>0&&maxMb>0&&minCount>0&&maxCount>=minCount&&requiredTypes.length>0;const geoRequired=Boolean(rules.psr_photo_geo_tag_required);const timeRequired=Boolean(rules.psr_photo_timestamp_required);return <section className="panel entry application-stage-form"><h2>Visit photos</h2>{configured?<p className="psr-photo-policy">{allowed.join(', ')}, up to {maxMb} MB each, minimum {minCount} and maximum {maxCount} photos. Required photo types: {requiredTypes.map(value=>value.replaceAll('_',' ')).join(', ')}. {geoRequired?'GPS location is required.':'GPS location is optional.'} {timeRequired?'Capture timestamp is required.':'Capture timestamp is optional.'}</p>:<p className="application-config-warning" role="status">PSR photo settings are not configured for this product. Ask the product administrator to set formats, size, count and required photo types.</p>}<form className="form-grid" onSubmit={uploadPsrPhotos}><label className="field-wide">Photos<small className="application-field-error">{fieldErrors.files}</small><input type="file" name="files" accept={allowed.map(value=>'.'+value.toLowerCase()).join(',')} multiple required disabled={!configured||busy} onChange={event=>{setPsrPhotoFiles(Array.from(event.target.files||[]));setPhotoErrors([]);}}/>{photoErrors.filter(item=>item.field!=='photo_type').map((item,index)=><small className="application-field-error" key={index}>Photo {item.index+1}: {item.message}</small>)}</label>{psrPhotoFiles.map((file,index)=><label key={`${file.name}-${index}`}>{file.name} · Photo type<select name="photo_types" required disabled={busy}><option value="">Choose type</option>{requiredTypes.map(type=><option key={type} value={type}>{String(type).replaceAll('_',' ')}</option>)}</select>{photoErrors.filter(item=>item.index===index&&item.field==='photo_type').map((item,errorIndex)=><small className="application-field-error" key={errorIndex}>{item.message}</small>)}</label>)}<label>Captured at<input type="datetime-local" name="captured_at" required={timeRequired} disabled={!configured||busy} value={psrLocation.captured_at} onChange={event=>setPsrLocation({...psrLocation,captured_at:event.target.value})}/>{fieldErrors.captured_at&&<small className="application-field-error">{fieldErrors.captured_at}</small>}</label>{geoRequired&&<><label>Latitude<input type="number" name="latitude" min="-90" max="90" step="0.000001" required disabled={!configured||busy} value={psrLocation.latitude} onChange={event=>setPsrLocation({...psrLocation,latitude:event.target.value})}/>{fieldErrors.latitude&&<small className="application-field-error">{fieldErrors.latitude}</small>}</label><label>Longitude<input type="number" name="longitude" min="-180" max="180" step="0.000001" required disabled={!configured||busy} value={psrLocation.longitude} onChange={event=>setPsrLocation({...psrLocation,longitude:event.target.value})}/></label><button type="button" disabled={!configured||busy} onClick={()=>navigator.geolocation?.getCurrentPosition(position=>setPsrLocation({...psrLocation,latitude:String(position.coords.latitude),longitude:String(position.coords.longitude)}),error=>setError(error.message))}>Use current location</button></>}<GuardedAction className="accent" disabled={busy||!configured||psrPhotoFiles.length===0} reason={busy?'An action is in progress.':!configured?'PSR is not configured for this product.':'Select at least one PSR photo to upload.'}>{busy?'Uploading photos…':'Upload photos'}</GuardedAction>{configured&&!psrPhotoFiles.length&&<small>Select visit photos to enable upload.</small>}</form>{busy&&<small role="status">Uploading photos and waiting for the server…</small>}<div className="application-psr-gallery">{(detail.psr_photos||[]).map(photo=><figure key={photo.id}><img src={'/api/los/application/cases/'+activeCase+'/psr/photos/'+photo.id} alt={photo.file_name}/><figcaption>{photo.photo_type?.replaceAll('_',' ')||'legacy photo'} · {photo.file_name}<br/>{photo.captured_at?formatDate(photo.captured_at):'No timestamp'} · {photo.latitude??'No GPS'}, {photo.longitude??'—'}</figcaption></figure>)}</div></section>})()}</>}
        {['Bureau','Bank Summary','Deviation'].includes(tab)&&<section className="panel entry"><h2>{tab}</h2><p>This case-detail tab is ready in the shared layout. Its data screen belongs to a later LOS stage.</p></section>}
        {tab==='TAT'&&<section className="panel entry"><h2>Turnaround time</h2><dl className="application-tat"><div><dt>Application submitted</dt><dd>{detail.submitted_at?formatDate(detail.submitted_at):'Not submitted'}</dd></div><div><dt>Pre-Ops due</dt><dd>{detail.pre_ops_due_at?formatDate(detail.pre_ops_due_at):'Set by approved step policy at Sales Submission'}</dd></div><div><dt>Policy key</dt><dd>{detail.pre_ops_tat_policy_key||'—'}</dd></div><div><dt>Configured hours</dt><dd>{detail.pre_ops_tat_hours??'—'}</dd></div></dl></section>}

        </fieldset>
      </>}</main>{intakeAccess.data&&detail.application_number&&<aside className="enterprise-intake-readiness"><ReadinessPanel result={detail.application_readiness}/></aside>}</div></>}
  </div>;
}
