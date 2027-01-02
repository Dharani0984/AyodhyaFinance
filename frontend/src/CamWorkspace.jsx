import CaseInfoPopup from './CaseInfoPopup.jsx';
import {Eye} from 'lucide-react';
import {useActiveScrollRail} from './useActiveScrollRail.js';
import {GuardedAction} from './WorkflowUI.jsx';
import React, {useEffect, useRef, useState} from 'react';
import {formatIndianAmount} from './formatters';
import TechnicalErrorDetails from './TechnicalErrorDetails.jsx';

const TABS = [
  {code:'applicant', label:'Applicant'},
  {code:'income', label:'Income and obligations'},
  {code:'bureau', label:'Bureau'},
  {code:'bank_analysis', label:'Bank analysis'},
  {code:'eligibility', label:'Eligibility'},
  {code:'proposed_terms', label:'Proposed terms'},
  {code:'risks', label:'Risks and mitigants'},
];
const POLICY_SETUP_LABELS = {
  POLICY_REQUIRED_BUREAU_MIN_SCORE:'Bureau minimum score',
  POLICY_REQUIRED_EMPLOYER_MIN_MONTHS:'Minimum months with employer',
  POLICY_REQUIRED_FOIR_MAX_PCT:'Maximum FOIR',
};
const isPolicySetupRule = rule => String(rule?.rule_code||'').startsWith('POLICY_REQUIRED_');
const policySetupLabel = rule => POLICY_SETUP_LABELS[rule?.rule_code]||
  String(rule?.rule_code||'').replace(/^POLICY_REQUIRED_/,'').replaceAll('_',' ').toLowerCase();

const amount = value => value === '' || value == null ? '' : String(value);
const stableJson = value => {
  if(Array.isArray(value))return `[${value.map(stableJson).join(',')}]`;
  if(value&&typeof value==='object')return `{${Object.keys(value).sort().map(key=>`${JSON.stringify(key)}:${stableJson(value[key])}`).join(',')}}`;
  return JSON.stringify(value??null);
};
const ageOn = value => {
  if(!value)return '—';
  const birth=new Date(value);if(Number.isNaN(birth.getTime()))return '—';
  const today=new Date();return today.getFullYear()-birth.getFullYear()-((today.getMonth()<birth.getMonth()||(today.getMonth()===birth.getMonth()&&today.getDate()<birth.getDate()))?1:0);
};
const money = value => value == null || value === '' ? '—' : formatIndianAmount(value);

function initializedPayload(data){
  const saved=data.appraisal_draft?.payload||{};
  const financial=data.sections?.employment_income||data.sections?.financial||{};
  return {
    ...saved,
    applicant:{analyst_remarks:'',...(saved.applicant||{})},
    income:{assessed_values:{monthly_salary:financial.net_salary||financial.monthly_salary||'',other_income:financial.other_income??0,declared_obligations:financial.existing_emis??financial.existing_obligations??'',employment_type:financial.employment_type||(!['YES','NO','TRUE','FALSE','1','0'].includes(String(financial.employer_type).toUpperCase())?financial.employer_type:'')||'',months_with_current_employer:financial.employment_months??''},adjustment_reason:'',...(saved.income||{})},
    bureau:{reviewed:false,...(data.bureau_summary?.score==null?{source:'MANUAL'}:{}),...(saved.bureau||{})},
    bank_analysis:{average_balance:'',salary_credit_count:'',salary_credit_average:'',bounce_count:'',emi_debits:'',...(saved.bank_analysis||{})},
    eligibility:{preview:null,deviations:[],...(saved.eligibility||{})},
    proposed_terms:{terms:{amount:data.requested_amount,tenure_months:data.tenure_months,annual_rate_pct:data.product_limits?.rate_min_pa||''},quote:null,...(saved.proposed_terms||{})},
    risks:{risks:'',mitigants:'',strengths:'',...(saved.risks||{})},
  };
}

export default function CamWorkspace({request, data, session, stage, step, deviationOptions=[], onUpdated, onNavigateStep, documentDetails}) {
  const [payload,setPayload]=useState(()=>initializedPayload(data));
  const persistedPayload=useRef(data.appraisal_draft?.payload||{});
  const [completed,setCompleted]=useState(data.appraisal_draft?.completed_tabs||[]);
  const [draftVersion,setDraftVersion]=useState(data.appraisal_draft?.draft_version||'');
  const [camVersion,setCamVersion]=useState(data.appraisal_draft?.cam_version||1);
  const [savedAt,setSavedAt]=useState(data.appraisal_draft?.updated_at||'');
  const [readiness,setReadiness]=useState(data.cam_readiness||null);
  const [active,setActive]=useState((data.appraisal_draft?.completed_tabs||[]).length<TABS.length?TABS.find(tab=>!(data.appraisal_draft?.completed_tabs||[]).includes(tab.code))?.code:'applicant');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [fieldErrors,setFieldErrors]=useState({});
  const [deviationErrors,setDeviationErrors]=useState({});
  const [technicalFailure,setTechnicalFailure]=useState(null);
  const [retryKind,setRetryKind]=useState('');
  const [notice,setNotice]=useState('');
  const [quoteLoading,setQuoteLoading]=useState(false);
  const [quoteError,setQuoteError]=useState('');
  const [quoteFailure,setQuoteFailure]=useState(null);
  const [quoteRetry,setQuoteRetry]=useState(0);
  const [reopenReason,setReopenReason]=useState('');
  const assignedIds=[session?.employee_id,session?.user_id,session?.id].filter(value=>value!=null).map(Number);
  const assignedToMe=assignedIds.includes(Number(data.assigned_analyst_id));
  const camNames=['CAM','Credit Appraisal','Credit Appraisal Memo','CAM (Credit Appraisal Memo)'];
  const currentStep=stage==='Credit'&&data.stage==='Credit'&&camNames.includes(step)&&camNames.includes(data.step);
  const completedStep=['Completed','Done'].includes(data.step_state?.[step])||['Completed','Done'].includes(data.step_state?.['CAM (Credit Appraisal Memo)']);
  const canEdit=(assignedToMe||(data.roles||[]).includes('CREDIT_MANAGER')||(session?.role_codes||[]).includes('CREDIT_MANAGER'))&&currentStep&&!completedStep;
  const applicant=data.sections?.borrower||{};
  const financial=data.sections?.employment_income||data.sections?.financial||{};
  const bureau=data.bureau_summary||{};
  const readinessItems=Array.isArray(readiness?.items)?readiness.items:[];
  const allDone=readiness?.ready===true&&readinessItems.length===TABS.length;
  const latestFirstPending=TABS.find(tab=>!completed.includes(tab.code));
  const camRail=useActiveScrollRail(active);
  const activeTab=TABS.find(tab=>tab.code===active)||TABS[0];
  const incomeValues=payload.income?.assessed_values||{};
  const proposedTerms=payload.proposed_terms?.terms||{};
  const missingCount=readinessItems.length===TABS.length?readinessItems.filter(item=>!item.done).length:TABS.length;
  const monthlyIncome=Number(incomeValues.monthly_salary||0)+Number(incomeValues.other_income||0);
  const monthlyObligations=Number(incomeValues.declared_obligations||0);
  const proposedEmi=Number(payload.proposed_terms?.quote?.emi||0);
  const bankEmi=Number(payload.bank_analysis?.emi_debits||0);
  const foir=monthlyIncome>0?((monthlyObligations+proposedEmi+bankEmi)*100/monthlyIncome).toFixed(2):'—';
  const updateTab=(tab,patch)=>setPayload(current=>({...current,[tab]:{...(current[tab]||{}),...patch}}));
  const fieldError=id=>fieldErrors[id]?<small className="field-error" role="alert">{fieldErrors[id]}</small>:null;
  function applyValidationIssues(issues){
    if(!issues?.length)return;
    setReadiness(current=>{
      const currentItems=Array.isArray(current?.items)?current.items:[];
      const items=currentItems.map(item=>{
        const tabIssues=issues.filter(issue=>issue.tab_code===item.tab_code);
        return tabIssues.length?{...item,done:false,status:'Missing',error:tabIssues.map(issue=>issue.message).join(' · '),errors:tabIssues}:item;
      });
      return {...(current||{}),items,required:items.length||TABS.length,complete:items.filter(item=>item.done).length,ready:false,missing_fields:issues};
    });
  }
  const updateIncome=(key,value)=>updateTab('income',{assessed_values:{...(payload.income?.assessed_values||{}),[key]:value}});
  const updateTerms=(key,value)=>updateTab('proposed_terms',{terms:{...(payload.proposed_terms?.terms||{}),[key]:value},quote:null});

  async function selectTab(nextCode){
    if(nextCode===active)return;
    if(!canEdit){setActive(nextCode);return;}
    setBusy(true);setError('');setTechnicalFailure(null);
    try{
      const result=await saveDraftWithRecovery(active,payload[active]||{},false,draftVersion);
      persistedPayload.current=result.payload||{};
      setPayload(result.payload||{});setCompleted(result.completed_tabs||[]);
      setDraftVersion(result.draft_version||'');setCamVersion(result.cam_version||1);
      setSavedAt(result.updated_at||'');setReadiness(result.readiness||null);
      setActive(nextCode);
    }catch(failure){
      setTechnicalFailure(failure);
      setError(failure.status===409?(failure.message||'The saved CAM changed. Reload before continuing.'):'Your changes could not be saved. Retry before leaving this tab.');
    }finally{setBusy(false);}
  }

  useEffect(()=>{
    const saved=data.appraisal_draft?.payload||{};
    const done=data.appraisal_draft?.completed_tabs||[];
    persistedPayload.current=saved;
    setPayload(initializedPayload(data));setCompleted(done);setDraftVersion(data.appraisal_draft?.draft_version||'');setCamVersion(data.appraisal_draft?.cam_version||1);setSavedAt(data.appraisal_draft?.updated_at||'');setReadiness(data.cam_readiness||null);
    setActive(TABS.find(tab=>!done.includes(tab.code))?.code||'applicant');
    setError('');setTechnicalFailure(null);setNotice('');
  },[data.application_id,data.appraisal_draft?.updated_at]);

  async function saveDraftWithRecovery(tab, values, complete, version){
    const path=`/los/credit/cases/${data.application_id}/appraisal/draft`;
    const body={tab_code:tab,values,draft_version:version||undefined,mark_complete:complete};
    try{return await request(path,body,'POST');}
    catch(failure){
      if(failure.status!==409)throw failure;
      // Refresh a stale token only if this tab is unchanged on the server.
      // Other saved tabs are retained, and a same-tab edit remains protected.
      const latest=await request(path,undefined,'GET');
      const savedTab=latest.payload?.[tab]||{};
      const baselineTab=persistedPayload.current?.[tab]||{};
      if(stableJson(savedTab)!==stableJson(baselineTab)){
        const conflict=new Error(`The saved ${TABS.find(item=>item.code===tab)?.label||'CAM'} tab changed on the server. Reload it before saving your edits.`);
        conflict.status=409;
        throw conflict;
      }
      const retryBody={...body,draft_version:latest.draft_version||undefined};
      const result=await request(path,retryBody,'POST');
      persistedPayload.current=result.payload||latest.payload||{};
      return result;
    }
  }

  useEffect(()=>{
    if(active!=='proposed_terms'||!canEdit)return;
    const amountValue=Number(proposedTerms.amount),tenure=Number(proposedTerms.tenure_months),rate=Number(proposedTerms.annual_rate_pct);
    if(!(amountValue>0&&tenure>0&&rate>0)){updateTab('proposed_terms',{quote:null});return;}
    let cancelled=false;
    const timer=setTimeout(async()=>{
      setQuoteLoading(true);setQuoteError('');setQuoteFailure(null);
      try{const quote=await request(`/los/credit/cases/${data.application_id}/appraisal/terms-preview`,{amount:amountValue,tenure_months:tenure,annual_rate_pct:rate},'POST');if(!cancelled)updateTab('proposed_terms',{quote});}
      catch(failure){if(!cancelled){setQuoteFailure(failure);setQuoteError(failure.message||'Terms could not be calculated. Retry by changing a value.');updateTab('proposed_terms',{quote:null});}}
      finally{if(!cancelled)setQuoteLoading(false);}
    },350);
    return()=>{cancelled=true;clearTimeout(timer);};
  },[active,canEdit,proposedTerms.amount,proposedTerms.tenure_months,proposedTerms.annual_rate_pct,quoteRetry]);

  async function saveAndNext(){
    if(!canEdit){setError('Only the assigned Credit Analyst can edit this CAM.');return;}
    setBusy(true);setError('');setTechnicalFailure(null);setRetryKind('');setNotice('');
    setFieldErrors({});
    try{
      let tabValues=payload[active]||{};
      let currentDraftVersion=draftVersion;
      if(active==='risks'){
        const risks=String(tabValues.risks||'').trim();
        const mitigants=String(tabValues.mitigants||'').trim();
        const nextErrors={};
        if(risks.length<10)nextErrors.risks='Write at least 10 characters about the risks.';
        if(mitigants.length<10)nextErrors.mitigants='Write at least 10 characters about the mitigants.';
        if(String(tabValues.strengths||'').length>2000)nextErrors.strengths='Strengths must be 2,000 characters or fewer.';
        if(Object.keys(nextErrors).length){setFieldErrors(nextErrors);setBusy(false);return;}
      }
      if(active==='eligibility'){
        // Always re-run: approved policies may have changed since the saved
        // eligibility preview. Other CAM tab values remain untouched.
        const preview=await request(`/los/credit/cases/${data.application_id}/appraisal/eligibility-preview`,{
          proposal:payload.proposed_terms?.terms||{},assessed_values:payload.income?.assessed_values||{},
          manual_bank_summary:payload.bank_analysis||{},
          bureau_summary:payload.bureau?.source==='MANUAL'?payload.bureau:(data.bureau_summary||{}),
          draft_version:currentDraftVersion||undefined
        },'POST');
        currentDraftVersion=preview.draft_version||currentDraftVersion;setDraftVersion(currentDraftVersion);
        const existing=tabValues.deviations||[];
        const failures=(preview.rules||[]).filter(rule=>!rule.passed&&!isPolicySetupRule(rule));
        const deviations=failures.map(rule=>{
          const previous=existing.find(item=>item.rule_code===rule.rule_code)||{
            rule_code:rule.rule_code,deviation_type:data.deviation_types?.[0]||'',
            reason_code:'',mitigant:''
          };
          return {...previous,actual_value:rule.actual_value,policy_value:rule.threshold,
            deviation_type:rule.required_deviation_type||previous.deviation_type};
        });
        tabValues={...tabValues,preview,deviations};updateTab('eligibility',tabValues);
        persistedPayload.current={...(persistedPayload.current||{}),eligibility:tabValues};
        const missingPolicies=(preview.rules||[]).filter(isPolicySetupRule);
        if(missingPolicies.length){
          setError(`Approved policy values are missing: ${missingPolicies.map(policySetupLabel).join(', ')}. Ask an administrator to configure and approve them in Masters > Policies, then save Eligibility again.`);
          return;
        }
      }
      const result=await saveDraftWithRecovery(active,tabValues,true,currentDraftVersion);
      persistedPayload.current=result.payload||{};
      setPayload(result.payload||{});setCompleted(result.completed_tabs||[]);setDraftVersion(result.draft_version||'');setCamVersion(result.cam_version||1);setSavedAt(result.updated_at||'');setReadiness(result.readiness||null);
      const next=TABS.find(tab=>!(result.completed_tabs||[]).includes(tab.code));
      if(next){setActive(next.code);}else{setNotice('CAM complete. Submit it to create the versioned memo PDF.');}
    }catch(failure){
      setTechnicalFailure(failure);
      const issues=failure.validationErrors||[];
      if(issues.length){
        applyValidationIssues(issues);
        const byId=Object.fromEntries(issues.map(issue=>[issue.field_id,issue.message]));
        setFieldErrors(byId);
        if(active==='eligibility'){
          const byRule={};
          issues.forEach(issue=>{if(issue.rule_code){byRule[issue.rule_code]??={};byRule[issue.rule_code][issue.field]=issue.message;}});
          setDeviationErrors(byRule);
        }
        setError(issues.map(issue=>issue.message).join(' · '));
      }else setError(failure.status>=500?'This CAM tab could not be saved right now. Please retry.':(failure.message||'This CAM tab could not be saved. Please retry.'));
      setRetryKind(failure.status>=500?'save':'');
    }
    finally{setBusy(false);}
  }

  async function submitCam(){
    if(!readinessItems.length||!allDone){setError('CAM readiness could not be confirmed. Retry the case load before submitting.');return;}
    if(!canEdit){setError('Only the assigned Credit Analyst or Credit Manager can submit this CAM.');return;}
    if(!draftVersion){setError('Saved CAM version is unavailable. Reload the case before submitting.');return;}
    setBusy(true);setError('');setRetryKind('');setNotice('');
    try{
      let response;
      try{
        response=await request(`/los/credit/cases/${data.application_id}/appraisal`,{draft_version:draftVersion},'POST');
      }catch(failure){
        const versionConflict=failure.status===409&&/saved CAM changed|changed before submission/i.test(failure.message||'');
        if(!versionConflict)throw failure;
        const latest=await request(`/los/credit/cases/${data.application_id}/appraisal/draft`,undefined,'GET');
        const latestPayload=latest.payload||{};
        const sameSavedDraft=stableJson(latestPayload)===stableJson(persistedPayload.current||{})&&
          stableJson(latest.completed_tabs||[])===stableJson(completed)&&
          Number(latest.cam_version||1)===Number(camVersion)&&latest.status==='DRAFT';
        if(sameSavedDraft&&latest.draft_version){
          response=await request(`/los/credit/cases/${data.application_id}/appraisal`,
            {draft_version:latest.draft_version},'POST');
        }else{
          persistedPayload.current=latestPayload;
          setPayload(initializedPayload({...data,appraisal_draft:latest}));
          setCompleted(latest.completed_tabs||[]);setDraftVersion(latest.draft_version||'');
          setCamVersion(latest.cam_version||1);setSavedAt(latest.updated_at||'');
          setReadiness(latest.readiness||null);
          setActive(TABS.find(tab=>!(latest.completed_tabs||[]).includes(tab.code))?.code||'applicant');
          setError('The saved CAM changed. Latest saved values are loaded; review them before submitting again.');
          setTechnicalFailure(null);
          return;
        }
      }
      setNotice(`CAM submitted · version ${response.version}`);onUpdated?.();
      onNavigateStep?.(response.next_step||'Deviations');
    }catch(failure){
      setTechnicalFailure(failure);
      const issues=failure.validationErrors||[];
      if(issues.length){
        applyValidationIssues(issues);
        setFieldErrors(Object.fromEntries(issues.map(issue=>[issue.field_id,issue.message])));
        setError(issues.map(issue=>issue.message).join(' · '));
        setActive(issues[0].tab_code||'applicant');
        window.requestAnimationFrame(()=>document.getElementById(issues[0].field_id)?.focus());
      }else setError(failure.status>=500?'CAM could not be submitted right now. Please retry.':(failure.message||'CAM submission failed. Please retry.'));
      setRetryKind(failure.status>=500?'submit':'');
    }
    finally{setBusy(false);}
  }

  async function reopenCam(){
    if(reopenReason.trim().length<3){setError('Enter a reason to reopen this submitted CAM.');return;}
    setBusy(true);setError('');setRetryKind('');
    try{
      const result=await request(`/los/credit/cases/${data.application_id}/appraisal/reopen`,{reason:reopenReason.trim()},'POST');
      setNotice('CAM reopened as a new version. The previous PDF remains unchanged.');
      await onUpdated?.();onNavigateStep?.(result.step||'CAM (Credit Appraisal Memo)');
    }catch(failure){setTechnicalFailure(failure);setError(failure.status>=500?'CAM could not be reopened right now. Please retry.':(failure.message||'CAM could not be reopened.'));setRetryKind('reopen');}
    finally{setBusy(false);}
  }

  function openPending(){if(latestFirstPending){setActive(latestFirstPending.code);}}
  function renderTab(){
    if(active==='applicant')return <>
      <div className="cam-summary-grid"><p><span>Applicant</span><strong>{applicant.full_name||applicant.name||'—'}</strong></p><p><span>Age</span><strong>{ageOn(applicant.date_of_birth||applicant.dob)}{ageOn(applicant.date_of_birth||applicant.dob)!=='—'?' years':''}</strong></p><p><span>Employer</span><strong>{financial.employer_name||financial.employer||'—'}</strong></p><p><span>Employed since</span><strong>{financial.employment_since||financial.employed_since||'—'}</strong></p><p><span>Residence</span><strong>{applicant.residential_address||applicant.address||data.sections?.residence?.address||'—'}</strong></p><p><span>Product</span><strong>{data.product_name||'—'}</strong></p><p><span>Amount</span><strong>{money(data.requested_amount)}</strong></p><p><span>Tenure</span><strong>{data.tenure_months||'—'} months</strong></p></div>
      <label>Analyst remarks<textarea id="cam-applicant-remarks" rows="4" value={payload.applicant?.analyst_remarks||''} disabled={!canEdit} aria-invalid={Boolean(fieldErrors['cam-applicant-remarks'])} onChange={event=>updateTab('applicant',{analyst_remarks:event.target.value})}/>{fieldError('cam-applicant-remarks')}</label>
    </>;
    if(active==='income')return <>
      <div className="table-scroll" tabIndex={0}><table><thead><tr><th>Income or obligation</th><th>Declared</th><th>Assessed</th></tr></thead><tbody>
        {[["Monthly salary","monthly_salary",financial.net_salary||financial.monthly_salary],["Other monthly income","other_income",financial.other_income||0],["Monthly obligations","declared_obligations",financial.existing_emis??financial.existing_obligations],["Employment type","employment_type",financial.employment_type||(!['YES','NO','TRUE','FALSE','1','0'].includes(String(financial.employer_type).toUpperCase())?financial.employer_type:'')],["Months with employer","months_with_current_employer",financial.employment_months]].map(([label,key,declared])=><tr key={key}><td>{label}</td><td>{key==='employment_type'||key==='months_with_current_employer'?(declared??'—'):money(declared)}</td><td><input id={key==='monthly_salary'?'cam-assessed-monthly-salary':undefined} aria-label={`Assessed ${label}`} type={key==='employment_type'?'text':'number'} min="0" value={amount(incomeValues[key])} disabled={!canEdit} onChange={event=>updateIncome(key,event.target.value)}/></td></tr>)}
      </tbody></table></div>
      <label>Reason for changed assessment<input id="cam-assessment-reason" value={payload.income?.adjustment_reason||''} disabled={!canEdit} aria-invalid={Boolean(fieldErrors['cam-assessment-reason'])} onChange={event=>updateTab('income',{adjustment_reason:event.target.value})}/>{fieldError('cam-assessment-reason')}</label>
      <p className="cam-calculated">Monthly income {money(monthlyIncome)} · Monthly obligations {money(monthlyObligations)} · FOIR {foir}{foir!=='—'?'%':''}</p>
    </>;
    if(active==='bureau')return <>
      {bureau.score==null?<><p className="muted-copy">No bureau result is available. Enter the report values reviewed by the analyst.</p><span className="status-pill">Entered manually</span><div className="form-grid"><label>Bureau score<input id="cam-bureau-score" aria-label="Bureau score" type="number" min="300" max="900" value={amount(payload.bureau?.score)} disabled={!canEdit} aria-invalid={Boolean(fieldErrors['cam-bureau-score'])} onChange={event=>updateTab('bureau',{source:'MANUAL',score:event.target.value})}/>{fieldError('cam-bureau-score')}</label><label>Active loans<input id="cam-active-loan-count" aria-label="Active loans" type="number" min="0" max="50" value={amount(payload.bureau?.active_loan_count)} disabled={!canEdit} aria-invalid={Boolean(fieldErrors['cam-active-loan-count'])} onChange={event=>updateTab('bureau',{source:'MANUAL',active_loan_count:event.target.value})}/>{fieldError('cam-active-loan-count')}</label><label>Overdue amount<input id="cam-overdue-amount" aria-label="Overdue amount" type="number" min="0" step="0.01" value={amount(payload.bureau?.overdue_amount)} disabled={!canEdit} aria-invalid={Boolean(fieldErrors['cam-overdue-amount'])} onChange={event=>updateTab('bureau',{source:'MANUAL',overdue_amount:event.target.value})}/>{fieldError('cam-overdue-amount')}</label><label>Report date<input id="cam-bureau-report-date" aria-label="Report date" type="date" max={new Date().toISOString().slice(0,10)} value={payload.bureau?.report_date||''} disabled={!canEdit} aria-invalid={Boolean(fieldErrors['cam-bureau-report-date'])} onChange={event=>updateTab('bureau',{source:'MANUAL',report_date:event.target.value})}/>{fieldError('cam-bureau-report-date')}</label><label>Active loan details<textarea id="cam-active-loan-details" aria-label="Active loan details" value={payload.bureau?.active_loan_details||''} disabled={!canEdit} aria-invalid={Boolean(fieldErrors['cam-active-loan-details'])} onChange={event=>updateTab('bureau',{source:'MANUAL',active_loan_details:event.target.value})}/>{fieldError('cam-active-loan-details')}</label></div></>:<div className="cam-summary-grid"><p><span>Score</span><strong>{bureau.score}</strong></p><p><span>Active loans</span><strong>{bureau.active_loans?.length||0}</strong></p><p><span>DPD records</span><strong>{bureau.dpd?.length||0}</strong></p><p><span>Recent enquiries</span><strong>{bureau.enquiries?.length||0}</strong></p><p><span>Written off</span><strong>{bureau.written_off?'Yes':'No'}</strong></p><p><span>Settled</span><strong>{bureau.settled?'Yes':'No'}</strong></p></div>}
      <label className="cam-check"><input type="checkbox" checked={Boolean(payload.bureau?.reviewed)} disabled={!canEdit} onChange={event=>updateTab('bureau',{reviewed:event.target.checked})}/> I reviewed the bureau values</label>
    </>;
    if(active==='bank_analysis')return <>
      <p className="muted-copy">Enter values from the bank statement reviewed for this application. Provider analysis can be added later.</p>
      <div className="form-grid"><label>Average monthly balance<input id="cam-average-balance" aria-label="Average monthly balance" type="number" min="0" value={amount(payload.bank_analysis?.average_balance)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{average_balance:event.target.value})}/></label><label>Salary credits (count)<input aria-label="Salary credits count" type="number" min="0" step="1" value={amount(payload.bank_analysis?.salary_credit_count)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{salary_credit_count:event.target.value})}/></label><label>Average salary credit<input aria-label="Average salary credit" type="number" min="0" value={amount(payload.bank_analysis?.salary_credit_average)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{salary_credit_average:event.target.value})}/></label><label>Bank bounces<input aria-label="Bank bounces" type="number" min="0" step="1" value={amount(payload.bank_analysis?.bounce_count)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{bounce_count:event.target.value})}/></label><label>Monthly EMI debits<input aria-label="Monthly EMI debits" type="number" min="0" value={amount(payload.bank_analysis?.emi_debits)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{emi_debits:event.target.value})}/></label></div>
    </>;
    if(active==='eligibility'){
      const preview=payload.eligibility?.preview;const failures=(preview?.rules||[]).filter(rule=>!rule.passed);
      const missingPolicies=failures.filter(isPolicySetupRule);
      const deviationFailures=failures.filter(rule=>!isPolicySetupRule(rule));
      return <>
        {!preview&&<p className="muted-copy">Save and go to next tab will run the approved policy checks.</p>}
        {preview&&<div id="cam-eligibility-preview" className="table-scroll" tabIndex={0}><p className="muted-copy">Using approved policy values{preview.is_draft?' · Draft values are enabled for this test environment':''}</p><table><thead><tr><th>Rule</th><th>Actual</th><th>Policy value</th><th>Result</th><th>Policy version</th></tr></thead><tbody>{(preview.rules||[]).map(rule=><tr key={rule.rule_code}><td>{rule.label||rule.rule_code}</td><td>{rule.actual_value??'—'}</td><td>{rule.threshold??'—'}</td><td>{rule.passed?'Pass':isPolicySetupRule(rule)?'Policy setup required':'Fail · deviation required'}</td><td>{preview.policy_versions?.[rule.policy_key]||Object.values(preview.policy_versions||{}).join(', ')||'Approved policy'}</td></tr>)}</tbody></table></div>}
        {missingPolicies.length>0&&<p className="warning-banner" role="alert">Approved policy values are missing: {missingPolicies.map(policySetupLabel).join(', ')}. These are setup issues, not borrower deviations. Ask an administrator to configure and approve them.</p>}
        {failures.length>0&&data.deviation_types_source==='DEVELOPMENT_SAMPLE_PENDING_APPROVAL'&&<p className="warning-banner" role="status">Development sample options are shown for testing. The deviation matrix still needs approval before a case can be submitted.</p>}
        {failures.length>0&&!data.deviation_types?.length&&<p className="warning-banner" role="alert">No approved deviation types are configured. Ask an administrator to approve the product deviation matrix.</p>}
        {deviationFailures.map(rule=>{const deviation=(payload.eligibility?.deviations||[]).find(item=>item.rule_code===rule.rule_code)||{};const setDeviation=(key,value)=>{updateTab('eligibility',{deviations:(payload.eligibility?.deviations||[]).map(item=>item.rule_code===rule.rule_code?{...item,[key]:value}:item)});setDeviationErrors(current=>({...current,[rule.rule_code]:{...(current[rule.rule_code]||{}),[key]:''}}));};const errors=deviationErrors[rule.rule_code]||{};const typeId=`cam-deviation-${rule.rule_code}-type`,reasonId=`cam-deviation-${rule.rule_code}-reason`,mitigantId=`cam-deviation-${rule.rule_code}-mitigant`;return <section className="cam-deviation-item" key={rule.rule_code}><strong>{rule.rule_code} · {rule.actual_value??'—'} vs {rule.threshold??'—'}</strong><div className="form-grid"><label>Deviation type<select id={typeId} aria-invalid={Boolean(errors.deviation_type||fieldErrors[typeId])} value={rule.required_deviation_type||deviation.deviation_type||''} disabled={!canEdit||!!rule.required_deviation_type||!data.deviation_types?.length} onChange={event=>setDeviation('deviation_type',event.target.value)}><option value="">Choose approval type</option>{(rule.required_deviation_type?[rule.required_deviation_type]:(data.deviation_types||[])).map(type=><option key={type} value={type}>{type.replaceAll('_',' ').toLowerCase().replace(/\b\w/g,letter=>letter.toUpperCase())}</option>)}</select>{rule.required_deviation_type&&!data.deviation_types?.includes(rule.required_deviation_type)&&<small className="field-error">An approved {rule.required_deviation_type} deviation authority is required.</small>}{(errors.deviation_type||fieldErrors[typeId])&&<small className="field-error" role="alert">{errors.deviation_type||fieldErrors[typeId]}</small>}</label><label>Reason<select id={reasonId} aria-invalid={Boolean(errors.reason_code||fieldErrors[reasonId])} value={deviation.reason_code||''} disabled={!canEdit||!deviationOptions.length} onChange={event=>setDeviation('reason_code',event.target.value)}><option value="">Choose active reason</option>{deviationOptions.map(item=><option key={item.code} value={item.code}>{item.text||item.label||item.description||item.code}</option>)}</select>{(errors.reason_code||fieldErrors[reasonId])&&<small className="field-error" role="alert">{errors.reason_code||fieldErrors[reasonId]}</small>}</label><label>Mitigant<textarea id={mitigantId} aria-invalid={Boolean(errors.mitigant||fieldErrors[mitigantId])} rows="2" value={deviation.mitigant||''} disabled={!canEdit} onChange={event=>setDeviation('mitigant',event.target.value)}/>{(errors.mitigant||fieldErrors[mitigantId])&&<small className="field-error" role="alert">{errors.mitigant||fieldErrors[mitigantId]}</small>}</label></div></section>;})}
      </>;
    }
    if(active==='proposed_terms'){
      const limits=data.product_limits||{};const quote=payload.proposed_terms?.quote;
      return <>
        <div className="form-grid"><label>Amount <small>Min {money(limits.amount_min)} · Max {money(limits.amount_max)}</small><input id="cam-proposed-amount" aria-label="Proposed amount" type="number" min={limits.amount_min||0} max={limits.amount_max||undefined} value={amount(proposedTerms.amount)} disabled={!canEdit} onChange={event=>updateTerms('amount',event.target.value)}/></label><label>Tenure in months <small>Min {limits.tenure_min??'—'} · Max {limits.tenure_max??'—'}</small><input aria-label="Proposed tenure" type="number" min={limits.tenure_min||1} max={limits.tenure_max||undefined} value={amount(proposedTerms.tenure_months)} disabled={!canEdit} onChange={event=>updateTerms('tenure_months',event.target.value)}/></label><label>Annual rate (%) <small>Min {limits.rate_min_pa??'—'} · Max {limits.rate_max_pa??'—'}</small><input aria-label="Proposed annual rate" type="number" min={limits.rate_min_pa||0} max={limits.rate_max_pa||undefined} step="0.001" value={amount(proposedTerms.annual_rate_pct)} disabled={!canEdit} onChange={event=>updateTerms('annual_rate_pct',event.target.value)}/></label></div>
        {quoteLoading&&<p className="muted-copy">Calculating EMI and fees…</p>}{quoteError&&<div className="error-banner" role="alert"><span>{quoteError}</span><button type="button" className="secondary" disabled={quoteLoading} onClick={()=>setQuoteRetry(value=>value+1)}>Retry</button><TechnicalErrorDetails failure={quoteFailure}/></div>}
        {quote&&<><div className="cam-summary-grid"><p><span>Monthly EMI</span><strong>{money(quote.emi)}</strong></p><p><span>Net disbursal</span><strong>{money(quote.fees?.net_disbursal)}</strong></p><p><span>Total fees</span><strong>{money(quote.fees?.total_fees)}</strong></p><p><span>APR</span><strong>{quote.apr_pct??quote.fees?.apr_pct??'—'}%</strong></p></div>{quote.fees?.charges?.length>0&&<div className="table-scroll" tabIndex={0}><table><thead><tr><th>Fee</th><th>Amount</th></tr></thead><tbody>{quote.fees.charges.map((fee,index)=><tr key={`${fee.charge_code||fee.name}-${index}`}><td>{fee.name||fee.charge_code}</td><td>{money(fee.total??fee.amount)}</td></tr>)}</tbody></table></div>}</>}
      </>;
    }
    return <div id="cam-risks" className="form-grid"><label>Risks<textarea rows="4" minLength="10" value={payload.risks?.risks||''} disabled={!canEdit} aria-invalid={Boolean(fieldErrors.risks)} onChange={event=>updateTab('risks',{risks:event.target.value})}/>{fieldErrors.risks&&<small className="field-error" role="alert">{fieldErrors.risks}</small>}</label><label>Mitigants<textarea rows="4" minLength="10" value={payload.risks?.mitigants||''} disabled={!canEdit} aria-invalid={Boolean(fieldErrors.mitigants)} onChange={event=>updateTab('risks',{mitigants:event.target.value})}/>{fieldErrors.mitigants&&<small className="field-error" role="alert">{fieldErrors.mitigants}</small>}</label><label>Strengths (optional)<textarea rows="3" maxLength="2000" value={payload.risks?.strengths||''} disabled={!canEdit} aria-invalid={Boolean(fieldErrors.strengths)} onChange={event=>updateTab('risks',{strengths:event.target.value})}/>{fieldErrors.strengths&&<small className="field-error" role="alert">{fieldErrors.strengths}</small>}</label></div>;
  }

  if(!data.assigned_analyst_id&&!completedStep&&!data.appraisals?.length)return <div className="cam-workspace"><section className="panel"><h2>Credit Appraisal Memo</h2><p className="muted-copy">Assign an analyst first.</p><button type="button" className="secondary" onClick={()=>onNavigateStep?.('Credit Allocation')}>Open Credit Allocation</button></section></div>;

  return <div className="cam-workspace">
    <section className="panel cam-header credit-compact-ribbon" aria-label="CAM summary">
      <div className="credit-ribbon-scroll" tabIndex={0} aria-label="CAM summary and actions">
        <h2>Credit Appraisal Memo</h2>
        <span className="credit-ribbon-meta">{data.application_number} · {data.product_name}</span>
        <span className="credit-ribbon-meta">CAM v{camVersion} · {data.appraisal_draft?.status==='SUBMITTED'?'Submitted history':'Draft'}{savedAt&&<> · Saved {new Date(savedAt).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</>}</span>
        <div className="cam-header-actions">
          {data.appraisals?.[0]?.memo_pdf_sha256&&<a className="secondary credit-memo-link cam-download" href={`/api/los/credit/cases/${data.application_id}/memo.pdf`} target="_blank" rel="noreferrer" aria-label={`Download submitted CAM · Version ${data.appraisals[0].version}`}>Download CAM v{data.appraisals[0].version}</a>}
          {documentDetails}
          {readinessItems.length===TABS.length&&<span className={`checklist-status ${allDone?'completed':'in_progress'}`}>{allDone?'All set · 7 of 7':`${readiness.complete} of ${TABS.length} done`}</span>}
          {(!canEdit||completedStep)&&<CaseInfoPopup label="Read-only CAM" icon={Eye} title="CAM access"><p>This CAM is read-only. Only the assigned Credit Analyst or Credit Manager can make changes.</p>{completedStep&&<p>This submitted CAM is read-only history.</p>}</CaseInfoPopup>}
          <span className={`status-pill ${completedStep?'status-success':''}`}>{completedStep?'Done':currentStep?'Ready':'Not ready'}</span>
        </div>
      </div>
    </section>
    {completedStep&&(data.roles||[]).includes('CREDIT_MANAGER')&&<section className="panel cam-reopen"><label>Reason to reopen this CAM<input aria-label="Reason to reopen CAM" value={reopenReason} onChange={event=>setReopenReason(event.target.value)}/></label><GuardedAction type="button" className="secondary" disabled={busy||reopenReason.trim().length<3} reason={busy?'An action is in progress.':'Enter a reason of at least three characters to reopen CAM.'} onClick={reopenCam}>{busy?'Reopening…':'Reopen CAM'}</GuardedAction></section>}
    {error&&<div className="error-banner" role="alert"><span>{error}</span>{retryKind&&<button type="button" className="secondary" disabled={busy} onClick={retryKind==='submit'?submitCam:retryKind==='reopen'?reopenCam:saveAndNext}>{busy?'Retrying…':'Retry'}</button>}<TechnicalErrorDetails failure={technicalFailure}/></div>}{notice&&<p className="success-banner" role="status">{notice}</p>}
    {!allDone&&<section className="panel cam-readiness" aria-label="CAM readiness"><h3>{readinessItems.length===TABS.length?`${missingCount} items pending`:'Readiness unavailable'}</h3>{readinessItems.length===TABS.length?(readiness?.missing_fields?.length?readiness.missing_fields:readinessItems.filter(item=>!item.done).map(item=>({tab_code:item.tab_code,tab:item.tab,field_id:item.field,label:item.label,message:item.error||`${item.tab} tab must be saved` }))).map((item,index)=><div className="credit-blocker-row" key={`${item.field_id}-${index}`}><strong>Missing: {item.field_label||item.label||item.tab}</strong><p>{item.message||item.error||'The readiness check is incomplete.'}</p><small>Next action: Review {item.tab||TABS.find(tab=>tab.code===item.tab_code)?.label||'the required field'} and save the CAM tab.</small><small>Owner: {data.assigned_analyst_name||'Assigned Credit Analyst or Credit Manager'}</small><button type="button" className="secondary" onClick={()=>{setActive(item.tab_code);window.requestAnimationFrame(()=>{const field=document.getElementById(item.field_id);if(field&&!field.disabled)field.focus();else document.querySelector('.cam-tab-content')?.scrollIntoView?.({block:'nearest'});});}}>Missing: {item.field_label||item.label||item.tab} - Go to</button></div>):<p>CAM checks could not be confirmed. Reload the case and retry.</p>}</section>}
    <div className="cam-checklist">
      <nav ref={camRail} className="cam-tabs" aria-label="CAM checklist">{TABS.map((tab,index)=><button type="button" key={tab.code} className={`${active===tab.code?'current':''} ${completed.includes(tab.code)?'done':''}`} aria-current={active===tab.code?'step':undefined} disabled={busy} onClick={()=>selectTab(tab.code)}><span>{completed.includes(tab.code)?'✓':active===tab.code?'●':'○'}</span>{tab.label}</button>)}</nav>
      <section className="panel entry enterprise-customer-card cam-tab-content"><div className="section-title"><h3>{activeTab.label}</h3></div><div className="cam-tab-fields">{renderTab()}</div></section>
      {canEdit&&<GuardedAction type="button" className="accent cam-next" disabled={busy||quoteLoading} reason={busy?'An action is in progress.':'Wait for the EMI and fee calculation.'} onClick={saveAndNext}>{busy?'Saving…':'Save and go to next tab'}</GuardedAction>}
    </div>
    {allDone?canEdit&&<GuardedAction type="button" className="accent cam-submit" disabled={busy||!readiness?.ready} reason={busy?'An action is in progress.':'Complete all required CAM tabs and readiness checks.'} onClick={submitCam}>{busy?'Submitting…':'Submit CAM'}</GuardedAction>:<GuardedAction type="button" className="secondary cam-pending" disabled={!readinessItems.length} reason={'Readiness is unavailable. Reload the case before continuing.'} onClick={()=>{const first=readinessItems.find(item=>!item.done);if(first){setActive(first.tab_code);}}}>{readinessItems.length===TABS.length?`${missingCount} tab${missingCount===1?'':'s'} pending · Go to first pending`:'Readiness unavailable · Retry case load'}</GuardedAction>}
    {currentStep&&data.assigned_analyst_id&&<p className="muted-copy">Assigned analyst: {data.assigned_analyst_name||'Assigned analyst'}</p>}
  </div>;
}

export {TABS as CAM_TABS};
