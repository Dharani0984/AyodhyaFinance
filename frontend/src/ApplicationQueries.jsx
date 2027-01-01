import React,{useState} from 'react';
import {applicationErrorToast,mapApplicationFieldErrors} from './applicationFieldErrors';
import QueryFormDialog from './QueryFormDialog.jsx';
import {useToast} from './WorkflowUI';

export function Clock({clock,label}) {
  if(!clock)return null;
  let text=clock.status;
  if(text==='Running'&&clock.due_at)text='Due '+new Date(clock.due_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})+' IST · '+Math.ceil(clock.remaining_hours)+'h left';
  if(text==='Breached')text='Breached by '+Math.ceil(-clock.remaining_hours)+'h';
  return <span className={clock.warning?'application-field-error':''}>{label} · {text}{clock.warning&&clock.status==='Running'?' · 80% used':''}</span>;
}

export default function ApplicationQueries({detail,tab,roles,request,refresh,parties}) {
  const [busy,setBusy]=useState(false);
  const [errors,setErrors]=useState({});
  const [kind,setKind]=useState('Clarification');
  const notify=useToast();
  const queries=detail.queries||[];
  const pending=queries.filter(item=>item.status!=='CLEARED');
  const base='/branches/'+detail.branch_id+'/cases/'+encodeURIComponent(detail.application_number)+'/queries';
  const review=roles.some(role=>['ADMIN','SUPER_ADMIN','PREOPS'].includes(role));
  const sales=roles.some(role=>['SM','BM','SUPER_ADMIN'].includes(role));
  async function save(event,id,action) {
    event.preventDefault();
    const form=event.currentTarget;
    const values=Object.fromEntries(new FormData(form));
    let body={};
    if(!id) {
      body={subject:kind+' · '+tab,query_text:values.query_text.trim(),assigned_role:values.assigned_role,
        linked_field:values.party?'party:'+values.party:values.field||tab,
        linked_document_id:Number(values.linked_document_id)||null,due_at:new Date(values.due_at).toISOString()};
    } else if(action==='respond')body={response_text:values.response_text.trim()};
    setBusy(true);setErrors({});
    try {
      await request(base+(id?'/'+id+'/'+action:''),body,'POST');
      if(form.isConnected)form.reset();
      notify('success','Query updated.');
      await refresh();
      return true;
    } catch(error) {
      const fields=mapApplicationFieldErrors(error);
      setErrors({id,fields});
      notify('error',applicationErrorToast(fields)||error.message);
      form.elements.namedItem(Object.keys(fields)[0])?.focus();
      return false;
    } finally {setBusy(false);}
  }
  const hint=(field,id)=>errors.id===id&&<small className="application-field-error">{errors.fields?.[field]}</small>;
  return <details className="panel entry">
    <summary>Query inbox ({pending.length} pending) · Raise a query</summary>
    {pending.length>0&&<p>Sales Submission is paused until every query is cleared.</p>}
    <QueryFormDialog busy={busy} onSubmit={e=>save(e)}>
      <label>Query type<select value={kind} onChange={e=>setKind(e.target.value)}>
        <option>Clarification</option><option>Data</option><option>Document</option>
      </select></label>
      {kind==='Document'?<label>Linked document<select name="linked_document_id" required>
        <option value="">Choose an uploaded document</option>
        {(detail.documents||[]).filter(doc=>doc.canonical_id).map(doc=><option key={doc.id} value={doc.canonical_id}>{doc.file_name}</option>)}
      </select>{hint('linked_document_id')}</label>:<>
        <label>Party<select name="party"><option value="">Applicant</option>
          {parties.map(p=><option key={p.party_id} value={p.party_id}>{p.full_name}</option>)}</select></label>
        <label>Field<input name="field" maxLength="100" placeholder={tab}/>{hint('linked_field')}</label></>}
      <label>Assign to<select name="assigned_role"><option>BM</option><option>SM</option></select>{hint('assigned_role')}</label>
      <label>Due date and time<input name="due_at" type="datetime-local" required/>{hint('due_at')}</label>
      <label>Question<textarea name="query_text" minLength={2} maxLength={2000} required/>{hint('query_text')}</label>
    </QueryFormDialog>
    {busy&&<span role="status">Saving query…</span>}
    {queries.map(q=><article key={q.id}>
      <strong>{q.subject} · {q.status}</strong>
      <p>{q.query_text} · {q.assigned_role} · {q.linked_field} {q.linked_document_id&&' · Document '+q.linked_document_id} {q.due_at&&' · Due '+new Date(q.due_at+'Z').toLocaleString()}</p>
      {q.response_text&&<p>{q.response_text}</p>}
      {sales&&['OPEN','REOPENED'].includes(q.status)&&<form onSubmit={e=>save(e,q.id,'respond')}>
        <label>Response<textarea name="response_text" minLength={2} required/>{hint('response_text',q.id)}</label>
        <button disabled={busy}>Respond</button></form>}
      {review&&['RESPONDED','CLEARED'].includes(q.status)&&<form onSubmit={e=>save(e,q.id,e.nativeEvent.submitter.value)}>
        {q.status==='RESPONDED'&&<button value="clear" disabled={busy}>Clear</button>}
        <button value="reopen" disabled={busy}>Reopen</button></form>}
    </article>)}
  </details>;
}
