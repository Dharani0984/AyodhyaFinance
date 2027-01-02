import React,{useEffect,useState} from 'react';
import QueryFormDialog from './QueryFormDialog.jsx';
import {formatDate} from './formatters';

const queryRoles=['SM','BM','PREOPS','CREDIT','PRESANCTION','SANCTION','POSTOPS','QC','DISBURSEMENT'];

export default function ApplicationCaseQueries({request,branch,number,documents=[],onChanged,embedded=false,readOnly=false,raiseOnly=false}) {
  const path=branch&&number?`/branches/${branch}/cases/${encodeURIComponent(number)}/queries`:'';
  const [state,setState]=useState({path:'',items:null,error:''});
  const [pending,setPending]=useState(false);
  const [reply,setReply]=useState(null);
  const [notice,setNotice]=useState('');
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    if(!path||raiseOnly)return;
    let active=true;
    request(path).then(items=>{if(active)setState({path,items,error:''});})
      .catch(e=>{if(active)setState({path,items:null,error:e.message||'Could not load queries.'});});
    return()=>{active=false;};
  },[request,path,revision,raiseOnly]);
  async function update(url,payload,message,after) {
    setPending(true);setNotice('');setState(current=>({...current,path,error:''}));
    try {
      await request(url,payload,'POST');
      after?.();
      setNotice(message);
      setRevision(value=>value+1);
      await onChanged?.();
      return true;
    } catch(e) {
      setState(current=>({...current,error:e.message||'Could not save the query.'}));
      return false;
    } finally {
      setPending(false);
    }
  }
  if(!path)return <section className="panel entry"><h2>Internal queries</h2><p>Convert this lead to an application before raising a case query.</p></section>;
  const visible=state.path===path?state.items:null;
  const error=state.path===path?state.error:'';
  const raiseForm=<QueryFormDialog busy={pending||readOnly} errorText={error} onSubmit={e=>{
      e.preventDefault();const form=e.currentTarget;const data=Object.fromEntries(new FormData(form));
      return update(path,{subject:data.subject,assigned_role:data.assigned_role,
        linked_document_id:data.linked_document_id?Number(data.linked_document_id):null,
        query_text:data.query_text,due_at:data.due_at?new Date(data.due_at).toISOString():null},
      'Query raised.');
    }}>
      <label>Subject<input name="subject" minLength="2" maxLength="160" required/></label>
      <label>Assign to role<select name="assigned_role">{queryRoles.map(role=><option key={role}>{role}</option>)}</select></label>
      <label>Linked document<select name="linked_document_id"><option value="">None</option>{documents.filter(doc=>doc.canonical_id).map(doc=><option key={doc.canonical_id} value={doc.canonical_id}>{doc.file_name}</option>)}</select></label>
      <label>Due date<input name="due_at" type="datetime-local" required/></label>
      <label className="field-wide">Query<textarea name="query_text" required minLength="2" maxLength="2000"/></label>
    </QueryFormDialog>;
  if(raiseOnly)return raiseForm;
  return <section className={embedded?"internal-query-panel":"panel entry application-stage-form"}>
    <div className="section-title">{embedded?<small>{visible?visible.filter(item=>item.status!=='CLEARED').length+' pending · '+visible.length+' total':'Loading queries…'}</small>:<h2>Internal queries</h2>}{!embedded&&raiseForm}</div>
    {error&&<p role="alert">{error}</p>}
    {!visible&&<button type="button" onClick={()=>setRevision(value=>value+1)} disabled={pending||readOnly}>{error?'Retry loading queries':'Refresh queries'}</button>}
    {notice&&<p role="status">{notice}</p>}
    {visible?.length===0&&<p>No queries on this application.</p>}
    {visible?.map(item=><article className="panel entry" key={item.id}>
      <h3>{item.subject}</h3><p>{item.query_text}</p>
      <small>{item.assigned_role} · {item.status}{item.due_at?` · Due ${formatDate(item.due_at)}`:''}</small>
      {item.response_text&&<p><strong>Response:</strong> {item.response_text}</p>}
      <div className="button-row">
        {item.permissions?.respond&&<button type="button" disabled={pending||readOnly} onClick={()=>setReply(item.id)}>Respond</button>}
        {item.permissions?.clear&&<button type="button" disabled={pending||readOnly} onClick={()=>update(`${path}/${item.id}/clear`,{},'Query cleared.')}>Clear</button>}
        {item.permissions?.reopen&&<button type="button" disabled={pending||readOnly} onClick={()=>update(`${path}/${item.id}/reopen`,{},'Query reopened.')}>Reopen</button>}
      </div>
      {reply===item.id&&!readOnly&&item.permissions?.respond&&<form className="form-grid" onSubmit={e=>{
        e.preventDefault();const response_text=new FormData(e.currentTarget).get('response_text');
        update(`${path}/${item.id}/respond`,{response_text},'Response saved.',()=>setReply(null));
      }}>
        <label className="field-wide">Response<textarea name="response_text" required minLength="2" maxLength="2000"/></label>
        <button className="accent" type="submit" disabled={pending||readOnly}>Save response</button>
        <button type="button" disabled={pending||readOnly} onClick={()=>setReply(null)}>Cancel</button>
      </form>}
    </article>)}
  </section>;
}
