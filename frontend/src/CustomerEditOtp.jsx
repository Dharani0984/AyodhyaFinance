import React,{useEffect,useRef,useState} from 'react';
import CaseOverlayDialog from './CaseOverlayDialog.jsx';

const stages=new Set(['Application','Pre-Ops','Post-Ops']);
const sections=new Set(['borrower','co_applicants_guarantors','guarantor','co_borrower','employment_income','financial','loan_details','product_details','bank_accounts','bank_details','bank_summary','bureau','communication','references','psr','psr_business','psr_residence','psr_address']);
export function requiresCustomerEditOtp(detail,code,previous,payload){
  const required=code==='customer_documents'?detail?.document_correction_otp_required:detail?.customer_edit_otp_required;
  if(!sections.has(code)&&code!=='customer_documents')return false;
  if(!required&&(!detail?.customer_edit_otp_mode||detail.customer_edit_otp_mode==='OFF'||!stages.has(detail.stage||'Application')||!sections.has(code)||!Object.keys(previous||{}).length))return false;
  const normalize=value=>value==null||value===''?null:typeof value==='number'?String(value):value;
  return Object.keys(payload||{}).some(key=>JSON.stringify(normalize(previous[key]))!==JSON.stringify(normalize(payload[key])));
}

export function useCustomerEditOtp(context){
  const pending=useRef(null);
  const [shown,setShown]=useState(false);
  function finish(value){
    const resolve=pending.current;pending.current=null;setShown(false);resolve?.(value);
  }
  useEffect(()=>{setShown(false);return ()=>{pending.current?.(null);pending.current=null;};},[context]);
  function ask(){
    if(pending.current)return Promise.resolve(null);
    setShown(true);
    return new Promise(resolve=>{pending.current=resolve;});
  }
  const popup=shown&&<CaseOverlayDialog title="Customer edit OTP" closeLabel="Cancel customer OTP" className="customer-edit-otp-dialog" onClose={()=>finish(null)}>
    <form className="customer-edit-otp-form" onSubmit={event=>{event.preventDefault();finish(new FormData(event.currentTarget).get('otp'));}}>
      <p>Test mode · Enter the configured test OTP to save the correction. No SMS is sent.</p>
      <label>Customer OTP<input name="otp" type="password" inputMode="numeric" autoComplete="off" pattern="[0-9]{6}" minLength={6} maxLength={6} required/></label>
      <div className="button-row"><button type="button" className="secondary" onClick={()=>finish(null)}>Cancel</button><button className="accent" type="submit">Verify and save</button></div>
    </form>
  </CaseOverlayDialog>;
  return {ask,popup};
}
