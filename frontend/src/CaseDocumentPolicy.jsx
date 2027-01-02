import React,{useEffect,useState} from 'react';
import {queryRoles,queryRoleLabel} from './queryRoles.js';

const stageCode=stage=>String(stage||'').toUpperCase().replaceAll('-','_').replaceAll(' ','_');
export default function CaseDocumentPolicy({request,applicationId,stage,onQuery,onRequest,partyOptions,compact=false}){
  const [showRequest,setShowRequest]=useState(false),[requestBusy,setRequestBusy]=useState(false),[requestError,setRequestError]=useState(''),[notice,setNotice]=useState('');
  const [language,setLanguage]=useState('EN'),[policy,setPolicy]=useState(null),[error,setError]=useState('');
  useEffect(()=>{
    let active=true;setPolicy(null);setError('');
    if(!applicationId)return ()=>{active=false;};
    request('/documents/applications/'+applicationId+'/workflow-configuration?language='+language).then(result=>{if(active)setPolicy(result);}).catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[applicationId,language]);
  const rules=(policy?.rules||[]).filter(r=>r.generation_stage===stageCode(stage)||r.verification_stage===stageCode(stage));
  return <section className="panel entry">
    <div className="section-title"><h3>{compact?'Document requirements and requests':'Documents configured for '+stage}</h3><button type="button" onClick={()=>setShowRequest(v=>!v)}>Request or add document</button></div>
    {showRequest&&<form className="form-grid" onSubmit={async e=>{
      e.preventDefault();const form=e.currentTarget;const data=Object.fromEntries(new FormData(form));
      setRequestBusy(true);setRequestError('');setNotice('');
      try{await onRequest({subject:'Document request: '+data.document_name,linked_field:partyOptions?(data.party?'document-party-ref:'+data.party:null):'document-party:'+data.party,
        linked_document_id:null,assigned_role:data.assigned_role,query_text:data.reason,due_at:new Date(data.due_at).toISOString()});
        setNotice('Document request raised. Open Query to follow the response.');setShowRequest(false);
      }catch(error){setRequestError(error.message);}finally{setRequestBusy(false);}
    }}>
      <label>Document needed<input name="document_name" required maxLength="120"/></label>
      <label>Party<select name="party">{partyOptions?<><option value="">Case-level document</option>{partyOptions.map(party=><option key={party.value} value={party.value}>{party.label}</option>)}</>:<option>Borrower</option>}</select></label>
      <label>Assign to role<select name="assigned_role">{queryRoles.map(role=><option key={role} value={role}>{queryRoleLabel(role)}</option>)}</select></label>
      <label>Due date<input name="due_at" type="datetime-local" required/></label>
      <label>Reason<textarea name="reason" required minLength="2" maxLength="2000"/></label>
      <button type="submit" disabled={requestBusy} title={requestBusy?'Sending request':''}>Raise document query</button>
      {requestError&&<p role="alert">{requestError}</p>}
    </form>}
    {notice&&<p role="status">{notice} <button type="button" onClick={onQuery}>Open Query</button></p>}
    <p>Reuse the customer documents in the case repository below. Raise a query for additional evidence instead of uploading existing documents again.</p>
    <label>Document language<select value={language} onChange={e=>setLanguage(e.target.value)}><option value="EN">English</option><option value="TE">Telugu</option></select></label>
    {error?<p role="alert">{error}</p>:!policy?<p role="status">Loading configured documents…</p>:<><p>{policy.message}</p>{rules.length?<ul>{rules.map((r,i)=><li key={i}>{r.name} · {r.requirement}{r.condition!=='ALWAYS'?' · '+r.condition.replaceAll('_',' '):''} · {r.signing_method==='NONE'?'Unsigned':r.signing_method+' signing'}{r.applicable===false?' · Not applicable':r.applicable===true?' · Applicable':''}</li>)}</ul>:<p>No configured documents for this stage.</p>}</>}
  </section>;
}
