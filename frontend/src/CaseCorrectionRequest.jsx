import React,{useRef,useState} from 'react';
import CaseOverlayDialog from './CaseOverlayDialog.jsx';

// These are existing application correction section codes, not workflow destinations.
export const correctionSections=[
  ['borrower','Customer details'],
  ['co_applicants_guarantors','Co-applicants and guarantors'],
  ['employment_income','Employment and income'],
  ['loan_details','Loan details'],
  ['product_details','Product details'],
  ['customer_documents','Documents'],
  ['bank_accounts','Bank accounts'],
  ['bank_summary','Bank summary'],
  ['bureau','Bureau'],
  ['communication','Nominee and communication'],
  ['psr','PSR / field visit'],
  ['psr_business','PSR business'],
  ['psr_residence','Residential data'],
  ['psr_address','PSR address'],
  ['guarantor','Guarantor'],
  ['references','References'],
];

export default function CaseCorrectionRequest({canRequest,assignee,assigneeId,onSubmit,onSuccess,onClose,initialSection='',direct=false,otpMode='',sectionOptions=correctionSections}){
  const [section,setSection]=useState(sectionOptions.some(([code])=>code===initialSection)?initialSection:''),[reason,setReason]=useState(''),[otp,setOtp]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const inFlight=useRef(false);
  async function submit(event){
    event.preventDefault();
    if(!canRequest||inFlight.current||!sectionOptions.some(([code])=>code===section)||reason.trim().length<3||direct&&!/^\d{6}$/.test(otp))return;
    inFlight.current=true;setBusy(true);setError('');
    let result;
    try{result=await onSubmit({section_code:section,reason:reason.trim(),...(direct?{customer_otp:otp}:{})});}
    catch(failure){setError(failure.message||'Could not request the correction.');return;}
    finally{inFlight.current=false;setBusy(false);}
    onSuccess(result);
  }
  return <CaseOverlayDialog title="Request application correction" closeLabel="Close correction request" className="customer-correction-dialog" busy={busy} onClose={onClose}>
    {!canRequest?<div className="entry">
      <p>Only the current assigned officer can request a correction.</p>
      <p><strong>Current assigned officer:</strong> {assignee|| (assigneeId!=null?'Employee '+assigneeId:'Not assigned')}</p>
      <p className="muted-copy">Sign in as the assigned officer, or use the authorized allocation process if the case needs to be reassigned.</p>
    </div>:<form className="case-correction-request" onSubmit={submit}>
      <label>Application data section<select required value={section} disabled={busy} onChange={e=>{setSection(e.target.value);setError('');}}><option value="">Choose section</option>{sectionOptions.map(([code,label])=><option key={code} value={code}>{label}</option>)}</select></label>
      <label>Reason for requesting change<textarea required minLength={3} maxLength={500} disabled={busy} value={reason} onChange={e=>setReason(e.target.value)}/></label>
      {direct&&<label>Customer OTP<input type="password" inputMode="numeric" autoComplete="off" pattern="[0-9]{6}" maxLength={6} required value={otp} disabled={busy} onChange={e=>{setOtp(e.target.value);setError('');}}/><small className="muted-copy">{otpMode==='TEST'?'Test mode · Enter the configured OTP. No SMS is sent.':'The customer OTP provider must be configured before editing.'}</small></label>}
      <p className="muted-copy">{direct?'Edit the selected section in the current stage. On successful OTP-verified save, affected approvals and signed documents will be retired and the case returned for fresh review. Nothing changes until you save.':'The case will return to the appropriate correction stage. Affected approvals and signed documents will be retired and require fresh review. Existing history is retained. The authorized officer must verify the customer OTP before saving corrected data.'}</p>
      {error&&<p role="alert" className="error-banner">{error}</p>}
      <div className="button-row"><button type="button" className="secondary" disabled={busy} onClick={onClose}>Cancel</button><button type="submit" className="accent" disabled={busy||!section||reason.trim().length<3||direct&&!/^\d{6}$/.test(otp)}>{busy?'Submitting…':direct?'Verify OTP & continue':'Submit correction request'}</button></div>
    </form>}
  </CaseOverlayDialog>;
}
