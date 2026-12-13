import React, {useEffect, useState} from 'react';
import {formatIndianAmount} from './formatters';

const TABS = [
  {code:'applicant', label:'Applicant'},
  {code:'income', label:'Income and obligations'},
  {code:'bureau', label:'Bureau'},
  {code:'bank_analysis', label:'Bank analysis'},
  {code:'eligibility', label:'Eligibility'},
  {code:'proposed_terms', label:'Proposed terms'},
  {code:'risks', label:'Risks and mitigants'},
];

const amount = value => value === '' || value == null ? '' : String(value);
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
    income:{assessed_values:{monthly_salary:financial.net_salary||financial.monthly_salary||'',other_income:financial.other_income??0,declared_obligations:financial.existing_emis??financial.existing_obligations??'',employment_type:financial.employer_type||financial.employment_type||'',months_with_current_employer:financial.employment_months??''},adjustment_reason:'',...(saved.income||{})},
    bureau:{reviewed:false,...(saved.bureau||{})},
    bank_analysis:{average_balance:'',salary_credit_months:'',bounce_count:'',...(saved.bank_analysis||{})},
    eligibility:{preview:null,deviations:[],...(saved.eligibility||{})},
    proposed_terms:{terms:{amount:data.requested_amount,tenure_months:data.tenure_months,annual_rate_pct:data.product_limits?.rate_min_pa||''},quote:null,...(saved.proposed_terms||{})},
    risks:{risks:'',mitigants:'',...(saved.risks||{})},
  };
}

export default function CamWorkspace({request, data, session, stage, step, deviationOptions=[], onUpdated, onNavigateStep}) {
  const [payload,setPayload]=useState(()=>initializedPayload(data));
  const [completed,setCompleted]=useState(data.appraisal_draft?.completed_tabs||[]);
  const [active,setActive]=useState((data.appraisal_draft?.completed_tabs||[]).length<TABS.length?TABS.find(tab=>!(data.appraisal_draft?.completed_tabs||[]).includes(tab.code))?.code:'applicant');
  const [expanded,setExpanded]=useState((data.appraisal_draft?.completed_tabs||[]).length<TABS.length);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [retryKind,setRetryKind]=useState('');
  const [notice,setNotice]=useState('');
  const [quoteLoading,setQuoteLoading]=useState(false);
  const [quoteError,setQuoteError]=useState('');
  const [quoteRetry,setQuoteRetry]=useState(0);
  const assignedIds=[session?.employee_id,session?.user_id,session?.id].filter(value=>value!=null).map(Number);
  const assignedToMe=assignedIds.includes(Number(data.assigned_analyst_id));
  const camNames=['Credit Appraisal','CAM (Credit Appraisal Memo)'];
  const currentStep=stage==='Credit'&&data.stage==='Credit'&&camNames.includes(step)&&camNames.includes(data.step);
  const completedStep=['Completed','Done'].includes(data.step_state?.[step])||['Completed','Done'].includes(data.step_state?.['CAM (Credit Appraisal Memo)']);
  const canEdit=assignedToMe&&currentStep&&!completedStep;
  const applicant=data.sections?.borrower||{};
  const financial=data.sections?.employment_income||data.sections?.financial||{};
  const bureau=data.bureau_summary||{};
  const allDone=TABS.every(tab=>completed.includes(tab.code));
  const latestFirstPending=TABS.find(tab=>!completed.includes(tab.code));
  const activeTab=TABS.find(tab=>tab.code===active)||TABS[0];
  const incomeValues=payload.income?.assessed_values||{};
  const proposedTerms=payload.proposed_terms?.terms||{};
  const missingCount=TABS.filter(tab=>!completed.includes(tab.code)).length;
  const monthlyIncome=Number(incomeValues.monthly_salary||0)+Number(incomeValues.other_income||0);
  const monthlyObligations=Number(incomeValues.declared_obligations||0);
  const foir=monthlyIncome>0?(monthlyObligations*100/monthlyIncome).toFixed(2):'—';
  const updateTab=(tab,patch)=>setPayload(current=>({...current,[tab]:{...(current[tab]||{}),...patch}}));
  const updateIncome=(key,value)=>updateTab('income',{assessed_values:{...(payload.income?.assessed_values||{}),[key]:value}});
  const updateTerms=(key,value)=>updateTab('proposed_terms',{terms:{...(payload.proposed_terms?.terms||{}),[key]:value},quote:null});

  useEffect(()=>{
    const saved=data.appraisal_draft?.payload||{};
    const done=data.appraisal_draft?.completed_tabs||[];
    setPayload(initializedPayload(data));setCompleted(done);setExpanded(done.length<TABS.length);
    setActive(TABS.find(tab=>!done.includes(tab.code))?.code||'applicant');
    setError('');setNotice('');
  },[data.application_id,data.appraisal_draft?.updated_at]);

  useEffect(()=>{
    if(active!=='proposed_terms'||!canEdit)return;
    const amountValue=Number(proposedTerms.amount),tenure=Number(proposedTerms.tenure_months),rate=Number(proposedTerms.annual_rate_pct);
    if(!(amountValue>0&&tenure>0&&rate>0)){updateTab('proposed_terms',{quote:null});return;}
    let cancelled=false;
    const timer=setTimeout(async()=>{
      setQuoteLoading(true);setQuoteError('');
      try{const quote=await request(`/los/credit/cases/${data.application_id}/appraisal/terms-preview`,{amount:amountValue,tenure_months:tenure,annual_rate_pct:rate},'POST');if(!cancelled)updateTab('proposed_terms',{quote});}
      catch(failure){if(!cancelled){setQuoteError(failure.message||'Terms could not be calculated. Retry by changing a value.');updateTab('proposed_terms',{quote:null});}}
      finally{if(!cancelled)setQuoteLoading(false);}
    },350);
    return()=>{cancelled=true;clearTimeout(timer);};
  },[active,canEdit,proposedTerms.amount,proposedTerms.tenure_months,proposedTerms.annual_rate_pct,quoteRetry]);

  async function saveAndNext(){
    if(!canEdit){setError('Only the assigned Credit Analyst can edit this CAM.');return;}
    setBusy(true);setError('');setRetryKind('');setNotice('');
    try{
      let tabValues=payload[active]||{};
      if(active==='eligibility'){
        let preview=tabValues.preview;
        if(!preview){
          preview=await request(`/los/credit/cases/${data.application_id}/appraisal/eligibility-preview`,{
            proposal:payload.proposed_terms?.terms||{},assessed_values:payload.income?.assessed_values||{},
            manual_bank_summary:payload.bank_analysis||{}
          },'POST');
          const existing=tabValues.deviations||[];
          const failures=(preview.rules||[]).filter(rule=>!rule.passed);
          const deviations=failures.map(rule=>existing.find(item=>item.rule_code===rule.rule_code)||{
            rule_code:rule.rule_code,deviation_type:data.deviation_types?.[0]||'',
            actual_value:rule.actual_value,policy_value:rule.threshold,reason_code:'',mitigant:''
          });
          tabValues={...tabValues,preview,deviations};updateTab('eligibility',tabValues);
          if(failures.length){setError('Failed eligibility rules need a reason and mitigant before continuing.');return;}
        }
        const failures=(preview.rules||[]).filter(rule=>!rule.passed);
        const deviations=tabValues.deviations||[];
        if(failures.some(rule=>{const item=deviations.find(row=>row.rule_code===rule.rule_code);return !item?.reason_code||!String(item?.mitigant||'').trim();})){
          setError('Complete a reason and mitigant for each failed rule.');return;
        }
      }
      const result=await request(`/los/credit/cases/${data.application_id}/appraisal/draft`,{
        tab_code:active,values:tabValues
      },'POST');
      setPayload(current=>({...current,...result.payload}));setCompleted(result.completed_tabs||[]);
      const next=TABS.find(tab=>!(result.completed_tabs||[]).includes(tab.code));
      if(next){setActive(next.code);setExpanded(true);}else{setExpanded(false);setNotice('CAM complete. Submit it to create the versioned memo PDF.');}
      onUpdated?.();
    }catch(failure){setError(failure.status>=500?'This CAM tab could not be saved right now. Please retry.':(failure.message||'This CAM tab could not be saved. Please retry.'));setRetryKind('save');}
    finally{setBusy(false);}
  }

  async function submitCam(){
    if(!canEdit||!allDone){setError('Complete all seven CAM tabs before submitting.');return;}
    setBusy(true);setError('');setRetryKind('');setNotice('');
    try{
      const response=await request(`/los/credit/cases/${data.application_id}/appraisal`,{
        assessed_values:payload.income?.assessed_values||{},
        adjustment_reason:payload.income?.adjustment_reason||null,
        manual_bank_summary:payload.bank_analysis||{},
        bank_statement:{transactions:[],monthly_balances:[]},
        bureau_summary:bureau,
        proposal:payload.proposed_terms?.terms||{},
        risks:String(payload.risks?.risks||'').split(/\n+/).map(item=>item.trim()).filter(Boolean),
        mitigants:String(payload.risks?.mitigants||'').split(/\n+/).map(item=>item.trim()).filter(Boolean),
        comments:[payload.applicant?.analyst_remarks||''],
        deviations:(payload.eligibility?.deviations||[]).map(item=>({
          rule_code:item.rule_code,deviation_type:item.deviation_type||'',
          actual_value:item.actual_value,policy_value:item.policy_value,
          reason_code:item.reason_code,mitigant:item.mitigant
        }))
      },'POST');
      setNotice(`CAM submitted · version ${response.version}`);onUpdated?.();
      onNavigateStep?.(response.next_step||'Deviations');
    }catch(failure){setError(failure.status>=500?'CAM could not be submitted right now. Please retry.':(failure.message||'CAM submission failed. Please retry.'));setRetryKind('submit');}
    finally{setBusy(false);}
  }

  function openPending(){if(latestFirstPending){setExpanded(true);setActive(latestFirstPending.code);}}
  function renderTab(){
    if(active==='applicant')return <>
      <div className="cam-summary-grid"><p><span>Applicant</span><strong>{applicant.full_name||applicant.name||'—'}</strong></p><p><span>Age</span><strong>{ageOn(applicant.date_of_birth||applicant.dob)}{ageOn(applicant.date_of_birth||applicant.dob)!=='—'?' years':''}</strong></p><p><span>Employer</span><strong>{financial.employer_name||financial.employer||'—'}</strong></p><p><span>Residence</span><strong>{applicant.residential_address||applicant.address||data.sections?.residence?.address||'—'}</strong></p></div>
      <label>Analyst remarks<textarea rows="4" value={payload.applicant?.analyst_remarks||''} disabled={!canEdit} onChange={event=>updateTab('applicant',{analyst_remarks:event.target.value})}/></label>
    </>;
    if(active==='income')return <>
      <div className="table-scroll"><table><thead><tr><th>Income or obligation</th><th>Declared</th><th>Assessed</th></tr></thead><tbody>
        {[["Monthly salary","monthly_salary",financial.net_salary||financial.monthly_salary],["Other monthly income","other_income",financial.other_income||0],["Monthly obligations","declared_obligations",financial.existing_emis??financial.existing_obligations],["Employment type","employment_type",financial.employer_type||financial.employment_type],["Months with employer","months_with_current_employer",financial.employment_months]].map(([label,key,declared])=><tr key={key}><td>{label}</td><td>{key==='employment_type'||key==='months_with_current_employer'?(declared??'—'):money(declared)}</td><td><input aria-label={`Assessed ${label}`} type={key==='employment_type'?'text':'number'} min="0" value={amount(incomeValues[key])} disabled={!canEdit} onChange={event=>updateIncome(key,event.target.value)}/></td></tr>)}
      </tbody></table></div>
      <label>Reason for changed assessment<input value={payload.income?.adjustment_reason||''} disabled={!canEdit} onChange={event=>updateTab('income',{adjustment_reason:event.target.value})}/></label>
      <p className="cam-calculated">Monthly income {money(monthlyIncome)} · Monthly obligations {money(monthlyObligations)} · FOIR {foir}{foir!=='—'?'%':''}</p>
    </>;
    if(active==='bureau')return <>
      {bureau.score==null?<p className="field-error">No bureau result is available. Complete Screening before continuing.</p>:<div className="cam-summary-grid"><p><span>Score</span><strong>{bureau.score}</strong></p><p><span>Active loans</span><strong>{bureau.active_loans?.length||0}</strong></p><p><span>DPD records</span><strong>{bureau.dpd?.length||0}</strong></p><p><span>Recent enquiries</span><strong>{bureau.enquiries?.length||0}</strong></p><p><span>Written off</span><strong>{bureau.written_off?'Yes':'No'}</strong></p><p><span>Settled</span><strong>{bureau.settled?'Yes':'No'}</strong></p></div>}
      <label className="cam-check"><input type="checkbox" checked={Boolean(payload.bureau?.reviewed)} disabled={!canEdit||bureau.score==null} onChange={event=>updateTab('bureau',{reviewed:event.target.checked})}/> I reviewed the Pre-Ops bureau summary</label>
    </>;
    if(active==='bank_analysis')return <>
      <p className="muted-copy">Enter values from the bank statement reviewed for this application. Provider analysis can be added later.</p>
      <div className="form-grid"><label>Average balance<input aria-label="Average balance" type="number" min="0" value={amount(payload.bank_analysis?.average_balance)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{average_balance:event.target.value})}/></label><label>Months with salary credits<input aria-label="Months with salary credits" type="number" min="0" value={amount(payload.bank_analysis?.salary_credit_months)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{salary_credit_months:event.target.value})}/></label><label>Bank bounces<input aria-label="Bank bounces" type="number" min="0" value={amount(payload.bank_analysis?.bounce_count)} disabled={!canEdit} onChange={event=>updateTab('bank_analysis',{bounce_count:event.target.value})}/></label></div>
    </>;
    if(active==='eligibility'){
      const preview=payload.eligibility?.preview;const failures=(preview?.rules||[]).filter(rule=>!rule.passed);
      return <>
        {!preview&&<p className="muted-copy">Save and go to next tab will run the approved policy checks.</p>}
        {preview&&<div className="table-scroll"><table><thead><tr><th>Rule</th><th>Actual</th><th>Policy value</th><th>Result</th><th>Policy version</th></tr></thead><tbody>{(preview.rules||[]).map(rule=><tr key={rule.rule_code}><td>{rule.rule_code}</td><td>{rule.actual_value??'—'}</td><td>{rule.threshold??'—'}</td><td>{rule.passed?'Pass':'Fail · deviation required'}</td><td>{preview.policy_versions?.[rule.policy_key]||Object.values(preview.policy_versions||{}).join(', ')||'Approved policy'}</td></tr>)}</tbody></table></div>}
        {failures.map(rule=>{const deviation=(payload.eligibility?.deviations||[]).find(item=>item.rule_code===rule.rule_code)||{};const setDeviation=(key,value)=>updateTab('eligibility',{deviations:(payload.eligibility?.deviations||[]).map(item=>item.rule_code===rule.rule_code?{...item,[key]:value}:item)});return <section className="cam-deviation-item" key={rule.rule_code}><strong>{rule.rule_code} · {rule.actual_value??'—'} vs {rule.threshold??'—'}</strong><div className="form-grid"><label>Deviation type<select value={deviation.deviation_type||''} disabled={!canEdit} onChange={event=>setDeviation('deviation_type',event.target.value)}><option value="">Choose approval type</option>{(data.deviation_types||[]).map(type=><option key={type} value={type}>{type}</option>)}</select></label><label>Reason<select value={deviation.reason_code||''} disabled={!canEdit} onChange={event=>setDeviation('reason_code',event.target.value)}><option value="">Choose active reason</option>{deviationOptions.map(item=><option key={item.code} value={item.code}>{item.label||item.description||item.code}</option>)}</select></label><label>Mitigant<textarea rows="2" value={deviation.mitigant||''} disabled={!canEdit} onChange={event=>setDeviation('mitigant',event.target.value)}/></label></div></section>;})}
      </>;
    }
    if(active==='proposed_terms'){
      const limits=data.product_limits||{};const quote=payload.proposed_terms?.quote;
      return <>
        <div className="form-grid"><label>Amount <small>Min {money(limits.amount_min)} · Max {money(limits.amount_max)}</small><input aria-label="Proposed amount" type="number" min={limits.amount_min||0} max={limits.amount_max||undefined} value={amount(proposedTerms.amount)} disabled={!canEdit} onChange={event=>updateTerms('amount',event.target.value)}/></label><label>Tenure in months <small>Min {limits.tenure_min??'—'} · Max {limits.tenure_max??'—'}</small><input aria-label="Proposed tenure" type="number" min={limits.tenure_min||1} max={limits.tenure_max||undefined} value={amount(proposedTerms.tenure_months)} disabled={!canEdit} onChange={event=>updateTerms('tenure_months',event.target.value)}/></label><label>Annual rate (%) <small>Min {limits.rate_min_pa??'—'} · Max {limits.rate_max_pa??'—'}</small><input aria-label="Proposed annual rate" type="number" min={limits.rate_min_pa||0} max={limits.rate_max_pa||undefined} step="0.001" value={amount(proposedTerms.annual_rate_pct)} disabled={!canEdit} onChange={event=>updateTerms('annual_rate_pct',event.target.value)}/></label></div>
        {quoteLoading&&<p className="muted-copy">Calculating EMI and fees…</p>}{quoteError&&<div className="error-banner" role="alert"><span>{quoteError}</span><button type="button" className="secondary" disabled={quoteLoading} onClick={()=>setQuoteRetry(value=>value+1)}>Retry</button></div>}
        {quote&&<><div className="cam-summary-grid"><p><span>Monthly EMI</span><strong>{money(quote.emi)}</strong></p><p><span>Net disbursal</span><strong>{money(quote.fees?.net_disbursal)}</strong></p><p><span>Total fees</span><strong>{money(quote.fees?.total_fees)}</strong></p><p><span>APR</span><strong>{quote.apr_pct??quote.fees?.apr_pct??'—'}%</strong></p></div>{quote.fees?.charges?.length>0&&<div className="table-scroll"><table><thead><tr><th>Fee</th><th>Amount</th></tr></thead><tbody>{quote.fees.charges.map((fee,index)=><tr key={`${fee.charge_code||fee.name}-${index}`}><td>{fee.name||fee.charge_code}</td><td>{money(fee.total??fee.amount)}</td></tr>)}</tbody></table></div>}</>}
      </>;
    }
    return <div className="form-grid"><label>Risks<textarea rows="4" value={payload.risks?.risks||''} disabled={!canEdit} onChange={event=>updateTab('risks',{risks:event.target.value})}/></label><label>Mitigants<textarea rows="4" value={payload.risks?.mitigants||''} disabled={!canEdit} onChange={event=>updateTab('risks',{mitigants:event.target.value})}/></label></div>;
  }

  if(!currentStep&&!completedStep&&!data.appraisals?.length)return <div className="cam-workspace"><section className="panel"><h2>Credit Appraisal Memo</h2><p className="muted-copy">Complete Credit Allocation first. This CAM will open when an analyst is assigned.</p><button type="button" className="secondary" onClick={()=>onNavigateStep?.('Credit Allocation')}>Open Credit Allocation</button></section></div>;

  return <div className="cam-workspace">
    <section className="panel cam-header"><div><span className="eyebrow">CREDIT APPRAISAL</span><h2>Credit Appraisal Memo</h2><p>{data.application_number} · {data.product_name}</p></div><span className={`status-pill ${allDone?'status-success':''}`}>{allDone?'CAM complete':`In progress · ${completed.length} of ${TABS.length} done`}</span></section>
    {!assignedToMe&&<p className="muted-copy">This CAM is read-only. Only the assigned Credit Analyst can make changes.</p>}
    {completedStep&&<p className="muted-copy">This submitted CAM is read-only history.</p>}
    {data.appraisals?.[0]?.memo_pdf_sha256&&<p><a href={`/api/los/credit/cases/${data.application_id}/memo.pdf`} target="_blank" rel="noreferrer">Download submitted CAM · Version {data.appraisals[0].version}</a></p>}
    {error&&<div className="error-banner" role="alert"><span>{error}</span>{retryKind&&<button type="button" className="secondary" disabled={busy} onClick={retryKind==='submit'?submitCam:saveAndNext}>{busy?'Retrying…':'Retry'}</button>}</div>}{notice&&<p className="success-banner" role="status">{notice}</p>}
    {allDone&&!expanded?<section className="panel cam-done-line"><strong>CAM complete · 7 of 7 tabs</strong><button type="button" className="secondary" onClick={()=>setExpanded(true)}>View details</button></section>:<section className="panel cam-checklist">
      <nav className="cam-tabs" aria-label="CAM checklist">{TABS.map((tab,index)=><button type="button" key={tab.code} className={`${active===tab.code?'current':''} ${completed.includes(tab.code)?'done':''}`} aria-current={active===tab.code?'step':undefined} onClick={()=>setActive(tab.code)}><span>{completed.includes(tab.code)?'✓':active===tab.code?'●':'○'}</span>{tab.label}</button>)}</nav>
      <article className="cam-tab-content"><h3>{activeTab.label}</h3>{renderTab()}</article>
      {canEdit&&<button type="button" className="accent cam-next" disabled={busy||quoteLoading} onClick={saveAndNext}>{busy?'Saving…':'Save and go to next tab'}</button>}
    </section>}
    {allDone?canEdit&&<button type="button" className="accent cam-submit" disabled={busy} onClick={submitCam}>{busy?'Submitting…':'Submit CAM'}</button>:<button type="button" className="secondary cam-pending" disabled={!latestFirstPending} onClick={openPending}>{missingCount} tab{missingCount===1?'':'s'} pending · Go to first pending</button>}
    {currentStep&&data.assigned_analyst_id&&<p className="muted-copy">Assigned analyst: {data.assigned_analyst_name||`Employee ${data.assigned_analyst_id}`}</p>}
  </div>;
}

export {TABS as CAM_TABS};
