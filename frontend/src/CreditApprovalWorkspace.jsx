import {GuardedAction} from './WorkflowUI.jsx';
import React, {useEffect, useState} from 'react';
import {formatDate, formatIndianAmount} from './formatters';
import TechnicalErrorDetails from './TechnicalErrorDetails.jsx';

const ROLE_LABEL={CREDIT_MANAGER:'Credit Manager',REGIONAL_CREDIT:'Regional Credit Head',CHIEF_CREDIT_OFFICER:'Chief Credit Officer'};
const money=value=>value==null?'—':formatIndianAmount(value);
const dateTime=value=>value?formatDate(value):'—';

export default function CreditApprovalWorkspace({request,applicationId,data,session,rejectionOptions=[],onUpdated}) {
  const [inbox,setInbox]=useState([]);const [inboxLoading,setInboxLoading]=useState(false);const [inboxError,setInboxError]=useState('');
  const [inboxFailure,setInboxFailure]=useState(null);
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');const [retryDecision,setRetryDecision]=useState('APPROVE');
  const [actionFailure,setActionFailure]=useState(null);
  const [remarks,setRemarks]=useState('');const [reasonCode,setReasonCode]=useState('');const [target,setTarget]=useState('ANALYST');
  const [condition,setCondition]=useState('');const [validity,setValidity]=useState(30);
  const [showDelegation,setShowDelegation]=useState(false);const [delegates,setDelegates]=useState([]);const [delegateId,setDelegateId]=useState('');
  const [delegateFrom,setDelegateFrom]=useState(new Date().toISOString().slice(0,10));const [delegateTo,setDelegateTo]=useState('');const [delegateReason,setDelegateReason]=useState('');
  const roleCodes=session?.role_codes||[];const current=data?.current_approval;const appraisal=data?.appraisals?.[0];
  const recommendation=data?.recommendation;const payload=appraisal?.recommendation||{};
  const canAct=Boolean(current&&roleCodes.includes(current.role_code));
  const makerBlocked=Boolean(appraisal?.created_by===session?.employee_id||recommendation?.maker_id===session?.employee_id);
  const readOnly=['Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'].includes(data?.stage)||Boolean(data?.decision_locked_at);

  async function loadInbox(){setInboxLoading(true);setInboxError('');setInboxFailure(null);try{const response=await request('/los/credit/approval-inbox');setInbox(response.items||[]);}catch(e){setInbox([]);setInboxFailure(e);setInboxError('The approval list could not be loaded. Please retry.');}finally{setInboxLoading(false);}}
  useEffect(()=>{loadInbox();},[applicationId]);
  async function act(decision){setRetryDecision(decision);setBusy(true);setError('');setNotice('');try{
    const conditions=condition.trim()?[{description:condition.trim(),condition_type:'SANCTION',owner_role:'SANCTION',due_stage:'Sanction Decision'}]:[];
    const result=await request(`/los/credit/cases/${applicationId}/final-approval`,{
      decision,comment:remarks.trim(),reason_code:decision==='REJECT'?reasonCode:null,
      target:decision==='SEND_BACK'?target:null,conditions,validity_days:Number(validity),
    },'POST');
    setNotice(result.status==='APPROVED'?`Credit approved. Loan number: ${result.loan_number||'being issued'}.`:result.status==='FORWARDED'?`Sent to ${ROLE_LABEL[result.next_role]||result.next_role}.`:result.status==='ESCALATED'?`Escalated to ${ROLE_LABEL[result.next_role]||result.next_role}.`:result.status==='REJECTED'?'Case rejected with reason.':`Sent back to ${result.next_step||'the previous step'}.`);
    await loadInbox();onUpdated?.();
  }catch(e){setActionFailure(e);setError(e.message||'The approval action could not be saved. Retry.');}finally{setBusy(false);}}
  async function openDelegation(){setShowDelegation(value=>!value);if(showDelegation)return;try{const options=await request(`/los/credit/approval-delegates?branch_id=${data.branch_id}&role_code=${current.role_code}`);setDelegates(options.items||[]);}catch(e){setActionFailure(e);setError('Delegate options could not be loaded. Retry to choose a delegate.');}}
  async function saveDelegation(event){event.preventDefault();setBusy(true);setError('');try{await request('/los/credit/delegations',{
    branch_id:data.branch_id,product_code:data.product_code,role_code:current.role_code,delegate_id:Number(delegateId),
    effective_from:`${delegateFrom}T00:00:00`,effective_to:`${delegateTo}T23:59:59`,reason:delegateReason.trim(),
  },'POST');setNotice('Delegation saved and audited.');setShowDelegation(false);}catch(e){setActionFailure(e);setError(e.message||'Delegation could not be saved. Retry.');}finally{setBusy(false);}}

  const amount=payload.amount??payload.approved_amount;const tenure=payload.tenure_months??payload.approved_tenure_months;const rate=payload.annual_rate_pct;
  const tatDue=data?.current_approval_banner?.tat_due_at||data?.tat_due_at;
  const tatLeft=tatDue?(()=>{const ms=new Date(tatDue).getTime()-Date.now();if(ms<=0)return 'TAT breached';const hours=Math.floor(ms/3600000);return `${hours}h ${Math.floor((ms%3600000)/60000)}m left`;})():'TAT not configured';
  return <div className="credit-approval-workspace">
    <section className="panel credit-approval-title">
        <div><span className="eyebrow">CREDIT APPROVAL</span><h3>Credit Approval</h3><p>{data.application_number} · {data.product_name} · {money(amount??data.requested_amount)}{data.loan_number?.loan_number?` · Loan ${data.loan_number.loan_number}${data.loan_number.status==='VOID'?' (VOID)':''}`:''}</p>
        <div className="credit-owner-banner">{current?`With: ${ROLE_LABEL[current.role_code]||current.role_code}, ${current.approver_name} since ${dateTime(current.started_at)} · ${tatLeft}`:'No approval is waiting right now'}</div>
      </div><span className={'checklist-status '+(readOnly?'completed':'in_progress')}>{readOnly?'Done':current?'Ready':'Not ready'}</span>
    </section>

    {error&&<div className="error-banner" role="alert"><span>{error}</span><TechnicalErrorDetails failure={actionFailure}/><button type="button" className="secondary" disabled={busy} onClick={()=>act(retryDecision)}>Retry</button></div>}
    {notice&&<p className="success-banner" role="status">{notice}</p>}

    <section className="panel credit-approval-inbox">
      <div className="section-title"><div><span className="eyebrow">MY WORK</span><h3>Waiting for my approval</h3></div><button className="secondary" type="button" disabled={inboxLoading} onClick={loadInbox}>{inboxLoading?'Loading…':'Refresh'}</button></div>
      {inboxError&&<div className="field-error" role="alert">{inboxError}<TechnicalErrorDetails failure={inboxFailure}/> <button className="secondary" type="button" disabled={inboxLoading} onClick={loadInbox}>Retry</button></div>}
      {inbox.length>0?<div className="credit-approval-inbox-list">{inbox.map(row=><article key={row.id}><strong>{row.application_number}</strong><span>{ROLE_LABEL[row.role_code]||row.role_code}</span><b>{money(row.requested_amount)}</b><small>{row.tat_due_at?`TAT due ${dateTime(row.tat_due_at)}`:'TAT active'}</small></article>)}</div>:!inboxLoading&&!inboxError&&<p className="empty">No cases are waiting for your approval.</p>}
    </section>

    {!appraisal&&<section className="panel credit-data-card"><h3>Credit details are not ready</h3><p className="muted-copy">Complete Credit Appraisal and Recommendation before approval can start.</p></section>}
    {appraisal&&<>
      <section className="panel credit-approval-summary"><div className="section-title"><div><span className="eyebrow">APPROVAL CHAIN</span><h3>Required approval levels</h3></div><span className="checklist-status in_progress">{current?`With ${ROLE_LABEL[current.role_code]||current.role_code}`:'No pending level'}</span></div>
        <ol className="credit-approval-chain">{(data.approval_chain||[]).filter(row=>row.chain_version===current?.chain_version||!current).map(row=><li key={row.id} className={`credit-approval-level ${String(row.status||'').toLowerCase()}`}><span className="credit-approval-level-icon">{row.status==='APPROVED'?'✓':row.status==='SKIPPED'?'–':row.status==='PENDING'?'●':'!'}</span><div><strong>{ROLE_LABEL[row.role_code]||row.role_code}</strong><span>{row.approver_name||ROLE_LABEL[row.role_code]||row.role_code}</span></div><span className="credit-approval-status">{row.status==='SKIPPED'?'Skipped':row.status==='APPROVED'?'Approved':row.status==='PENDING'?'Pending':row.status.replaceAll('_',' ')}</span><small>{row.decided_at?dateTime(row.decided_at):row.started_at?`Since ${dateTime(row.started_at)}`:'—'}</small></li>)}</ol>
      </section>
      <section className="panel credit-approval-summary"><span className="eyebrow">RECOMMENDATION</span><h3>{recommendation?.decision||'Recommendation unavailable'}</h3><p>{recommendation?.payload?.remarks||'No recommendation remarks recorded.'}</p></section>
      <section className="panel credit-approval-summary"><div className="section-title"><div><span className="eyebrow">PROPOSED TERMS</span><h3>CAM version {appraisal.version}</h3></div><a className="secondary credit-memo-link" href={`/api/los/credit/cases/${applicationId}/memo.pdf`} target="_blank" rel="noreferrer" download>Download CAM PDF</a></div><div className="credit-approval-terms"><span>Amount <b>{money(amount)}</b></span><span>Tenure <b>{tenure||'—'} months</b></span><span>Rate <b>{rate==null?'—':`${rate}% p.a.`}</b></span></div><h4>Deviations</h4>{(data.deviations||[]).length?<ul className="credit-approval-deviations">{data.deviations.map(item=><li key={item.id}><strong>{item.rule_code}</strong><span>Actual {String(item.actual_value)} · policy {String(item.policy_value)}</span><small>{item.status} · authority {ROLE_LABEL[item.approver_role]||item.approver_role}</small>{item.mitigant&&<p>{item.mitigant}</p>}</li>)}</ul>:<p className="empty">No deviations recorded.</p>}</section>
      {data.final_approval?.payload&&<section className="panel credit-approval-summary"><span className="eyebrow">FROZEN CREDIT DECISION</span><h3>Approved decision</h3><div className="credit-approval-terms"><span>Validity <b>{data.final_approval.payload.validity_days} days</b></span><span>CAM version <b>{data.final_approval.payload.cam_version}</b></span><span>Loan number <b>{data.loan_number?.loan_number?`${data.loan_number.loan_number}${data.loan_number.status==='VOID'?' · VOID':''}`:'Being issued'}</b></span></div><h4>Sanction conditions</h4>{data.final_approval.payload.conditions?.length?<ul>{data.final_approval.payload.conditions.map((row,index)=><li key={index}>{row.description} · {row.condition_type} · {row.owner_role} · {row.due_stage}</li>)}</ul>:<p className="empty">No sanction conditions were added.</p>}</section>}
    </>}

    {current&&!readOnly&&<section className="panel credit-approval-action"><span className="eyebrow">YOUR ACTION</span><h3>{ROLE_LABEL[current.role_code]||current.role_code}</h3>
      {makerBlocked&&<p className="field-error">You prepared the CAM or recommendation, so you cannot approve this case.</p>}
      <label>Approval remarks<textarea id="credit-approval-remarks" rows="3" value={remarks} onChange={e=>setRemarks(e.target.value)} placeholder="Required for every action"/></label>
      <div className="form-grid"><label>Sanction conditions (optional)<input id="credit-approval-condition" value={condition} onChange={e=>setCondition(e.target.value)} placeholder="Add one condition"/></label><label>Sanction validity (days)<input type="number" min="1" max="3650" value={validity} onChange={e=>setValidity(e.target.value)}/></label></div>
      {canAct&&!makerBlocked&&<div className="credit-approval-actions"><GuardedAction className="accent" type="button" disabled={busy||!remarks.trim()} reason={busy?'An action is in progress.':'Enter decision remarks to continue.'} title={busy?'Saving approval':!remarks.trim()?'Enter approval remarks':undefined} onClick={()=>act('APPROVE')}>{busy?'Saving…':(current?.role_code===data.final_approval_role||current?.details?.escalated_from)?'Approve and generate LAN':'Approve'}</GuardedAction><label>Rejection reason<select id="credit-approval-rejection-reason" value={reasonCode} onChange={e=>setReasonCode(e.target.value)}><option value="">Choose reason</option>{rejectionOptions.map(row=><option key={row.code} value={row.code}>{row.label||row.description||row.code}</option>)}</select></label><GuardedAction type="button" disabled={busy||!remarks.trim()||!reasonCode} reason={busy?'An action is in progress.':!remarks.trim()?'Enter decision remarks.':'Choose a rejection reason.'} onClick={()=>act('REJECT')}>Reject</GuardedAction><label>Send back to<select id="credit-approval-send-back-target" value={target} onChange={e=>setTarget(e.target.value)}><option value="ANALYST">Analyst</option><option value="PREVIOUS" disabled={current.level_order===1}>Previous approval level</option></select></label><GuardedAction type="button" disabled={busy||!remarks.trim()} reason={busy?'An action is in progress.':'Enter decision remarks to continue.'} onClick={()=>act('SEND_BACK')}>Send back</GuardedAction>{current.role_code!=='CHIEF_CREDIT_OFFICER'&&<GuardedAction type="button" disabled={busy||!remarks.trim()} reason={busy?'An action is in progress.':'Enter decision remarks to continue.'} onClick={()=>act('ESCALATE')}>Escalate</GuardedAction>}</div>}
      {!canAct&&<p className="muted-copy">This case is read-only for your role. It is waiting for {ROLE_LABEL[current.role_code]||current.role_code}.</p>}
      {canAct&&!makerBlocked&&<><button type="button" className="secondary" onClick={openDelegation}>{showDelegation?'Close delegation':'Set a dated delegation'}</button>{showDelegation&&<form className="credit-delegation-form" onSubmit={saveDelegation}><label>Delegate<select id="credit-approval-delegate" required value={delegateId} onChange={e=>setDelegateId(e.target.value)}><option value="">Choose an active {ROLE_LABEL[current.role_code]||current.role_code}</option>{delegates.map(person=><option key={person.id} value={person.id}>{person.full_name} · {person.employee_code}</option>)}</select></label><label>From<input required type="date" value={delegateFrom} onChange={e=>setDelegateFrom(e.target.value)}/></label><label>Through<input required type="date" min={delegateFrom} value={delegateTo} onChange={e=>setDelegateTo(e.target.value)}/></label><label>Reason<input id="credit-approval-delegation-reason" required minLength={5} value={delegateReason} onChange={e=>setDelegateReason(e.target.value)}/></label><GuardedAction className="accent" disabled={busy||!delegateId||!delegateTo||delegateReason.trim().length<5} reason={busy?'An action is in progress.':!delegateId||!delegateTo?'Choose the approval and delegate.':'Enter a delegation reason of at least five characters.'}>Save delegation</GuardedAction></form>}</>}
    </section>}
    {readOnly&&<p className="success-banner">Credit decision is frozen. Loan number: {data.loan_number?.loan_number||'being issued'}.</p>}
  </div>;
}
