import React,{useEffect,useState} from 'react';
import {GuardedAction} from './WorkflowUI';

const scopes={BRANCH:'Assigned branches',CLUSTER:'Assigned clusters',REGION:'Assigned regions',ALL_BRANCHES:'All active branches'};
export const scopeLabel=value=>scopes[value]||'Not recorded';

export default function RoleAccessScopeEditor({role,request,onRefresh,onSubmitted,onClose}){
  const approved=role.access_scope||'BRANCH';
  const [proposed,setProposed]=useState(approved);
  const [reason,setReason]=useState('');
  const [pending,setPending]=useState([]);
  const [loading,setLoading]=useState(true);
  const [saving,setSaving]=useState(false);
  const [error,setError]=useState('');
  const route='/org/roles/'+role.id+'/access-scope';
  const query='/audit/pending-changes?'+new URLSearchParams({
    module:'identity_org',entity:'role',entity_id:String(role.id),
    approval_url:'/api'+route,page_size:'200',
  });
  useEffect(()=>{setProposed(approved);},[approved]);
  useEffect(()=>{
    let active=true;
    request(query).then(result=>{if(active)setPending(result.items||[]);})
      .catch(()=>{if(active)setError('Could not check existing requests. Refresh status before submitting.');})
      .finally(()=>{if(active)setLoading(false);});
    return ()=>{active=false;};
  },[query,request]);

  async function refresh(){
    setLoading(true);setError('');
    try{
      await onRefresh();
      const result=await request(query);setPending(result.items||[]);
    }catch{setError('Could not refresh the scope and request status. Please retry.');}
    finally{setLoading(false);}
  }
  async function submit(event){
    event.preventDefault();
    if(blocked)return;
    setSaving(true);setError('');
    try{
      const result=await request(route,{access_scope:proposed,reason:reason.trim()},'PUT');
      setPending([result]);setReason('');
      await onSubmitted();
    }catch{setError('Could not submit the scope change. Review the alert or refresh to check if it was saved.');}
    finally{setSaving(false);}
  }
  const blocked=loading||saving||Boolean(error)||pending.length>0||proposed===approved||reason.trim().length<3;
  const disabledReason=loading?'Checking approval status…':saving?'Submitting request…':
    error?'Refresh status first.':pending.length?'A scope request is already awaiting approval.':
    proposed===approved?'Choose a different scope.':'Enter a reason (at least three characters).';
  return <section className="panel org-form role-scope-editor" aria-label="Role access scope">
    <div><h3>Access scope · {role.display_name?.trim()||role.code}</h3><small>{role.code}</small></div>
    <dl className="role-scope-summary"><div><dt>Current approved scope</dt><dd>{scopeLabel(approved)}</dd></div>
      <div><dt>Access status</dt><dd>{loading?'Checking requests…':error?'Request status unavailable':pending.length?'Change awaiting approval':'Approved scope in effect'}</dd></div></dl>
    <p>Scope applies to all employees holding this role. Their existing assignments and workflow permissions remain unchanged.</p>
    {loading&&<p role="status">Checking existing scope requests…</p>}
    {error&&<p role="alert" className="org-alert error">{error}</p>}
    {pending.map((item,index)=><article className="role-scope-pending" key={item.id??index}>
      <strong>Pending approval{item.id?' · Request #'+item.id:''}</strong>
      <dl><div><dt>Previous scope</dt><dd>{scopeLabel(item.old_value?.access_scope||approved)}</dd></div>
        <div><dt>Requested scope</dt><dd>{scopeLabel(item.new_value?.access_scope)}</dd></div>
        <div><dt>Submitted reason</dt><dd>{item.reason||'Not recorded'}</dd></div></dl>
      <p>Current access stays unchanged until a different administrator approves in the Approvals inbox.</p>
    </article>)}
    {!pending.length&&<form onSubmit={submit} className="form-grid role-scope-fields">
      <label>New access scope<select value={proposed} onChange={e=>setProposed(e.target.value)}>{Object.entries(scopes).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
      <label>Reason for change<textarea required maxLength={500} value={reason} onChange={e=>setReason(e.target.value)} placeholder="Explain why access needs to change"/></label>
      <GuardedAction className="accent" disabled={blocked} reason={disabledReason}>Request scope change</GuardedAction>
    </form>}
    <div className="button-row"><GuardedAction type="button" className="secondary" disabled={loading||saving} reason="Wait for the current request." onClick={refresh}>Refresh status</GuardedAction>
      <GuardedAction type="button" className="secondary" disabled={saving} reason="Wait for submission to finish." onClick={onClose}>Close</GuardedAction></div>
  </section>;
}
