import {salaryAccountSaveValue} from './salaryAccount.js';
import {useEffect, useRef, useState} from 'react';

export function readSection(form, code, previous={}) {
  const data = new FormData(form);
  const payload = Object.fromEntries(data);
  if (code === 'communication') payload.communication_channels = data.getAll('communication_channels');
  for (const input of form.querySelectorAll('input[type=checkbox]')) {
    if (input.name !== 'communication_channels') payload[input.name] = input.checked;
  }
  if(code==='employment_income'&&Object.hasOwn(payload,'salary_account'))payload.salary_account=salaryAccountSaveValue(payload.salary_account,previous?.salary_account);
  return payload;
}

// A final save waits for an in-flight draft, so a late draft cannot undo completion.
export function useEntryDraft(detail, request, setDetail, onError, changeReason) {
  const pending = useRef(new Map());
  const queue = useRef(Promise.resolve());
  const manual = useRef(new Map());
  const [message, setMessage] = useState('');
  const id = detail?.id;
  useEffect(() => {
    setMessage('');
    manual.current.clear();
    const jobs = pending.current;
    return () => { for (const job of jobs.values()) job.run(); };
  }, [id]);
  function schedule(code, payload) {
    if (!id || detail.sales_locked) return;
    clearTimeout(pending.current.get(code)?.timer);
    if(detail.customer_edit_otp_mode&&detail.customer_edit_otp_mode!=='OFF'){pending.current.delete(code);manual.current.set(id+':'+code,payload);setMessage('Save changes manually in customer OTP test mode.');return;}
    if (detail.sections?.some(s=>s.section_code===code&&Object.keys(s.payload||{}).length) && !changeReason?.trim()) {pending.current.delete(code);setMessage("Enter a reason and save your changes.");return;}
    setMessage('Saving…');
    const run = () => {
      clearTimeout(pending.current.get(code)?.timer);
      pending.current.delete(code);
      queue.current = queue.current.then(async () => {
        try {
          const completion_status = detail.sections?.find(s=>s.section_code===code)?.completion_status || 'DRAFT';
          const result = await request('/los/application/cases/'+id+'/sections/'+code,{payload,completion_status,change_reason:changeReason},'PUT');
          setDetail(current => current?.id !== id ? current : {...current,
            application_readiness:result.application_readiness || current.application_readiness,
            step:result.next_step || current.step, step_state:result.step_state || current.step_state,
            sections:[...current.sections.filter(s=>s.section_code!==code),{section_code:code,payload,completion_status}]});
          if (!pending.current.size) setMessage('Saved '+new Date().toTimeString().slice(0,5));
        } catch(error) {
          setMessage('Changes could not be saved. Check this tab.');
          onError(error);
        }
      });
    };
    pending.current.set(code,{run,timer:setTimeout(run,900)});
  }
  function flush(replaced) {
    clearTimeout(pending.current.get(replaced)?.timer);
    pending.current.delete(replaced);
    for (const job of pending.current.values()) job.run();
    return queue.current;
  }
  return {schedule,flush,message,setMessage,manualSection:code=>manual.current.get(id+':'+code),clearManual:code=>manual.current.delete(id+':'+code),hasManual:()=>[...manual.current.keys()].some(key=>key.startsWith(id+':'))};
}
