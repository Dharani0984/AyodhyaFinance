import React, {useEffect, useState} from 'react';
import {useDiscardGuard} from './admin/SharedComponents';
import {GuardedAction} from './WorkflowUI';

const emptyGrant=()=>({employee:'',role:''});

export default function EmployeeAccess({branch, branches=[], onBranchChange, request}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const [transfer, setTransfer] = useState(null);
  const [destination, setDestination] = useState(null);
  const [grantDraft,setGrantDraft]=useState(emptyGrant);
  const transferDirty=Boolean(transfer&&(transfer.to_branch_id||transfer.reporting_to_user_id||transfer.reason));
  const grantDirty=Boolean(grantDraft.employee||grantDraft.role);
  const clearDrafts=()=>{setTransfer(null);setGrantDraft(emptyGrant());};
  const guard=useDiscardGuard({open:Boolean(data)||saving,dirty:transferDirty||grantDirty,busy:saving,onClose:clearDrafts});
  function allowTransferDiscard(){return !saving&&(!transferDirty||window.confirm('Discard unsaved changes?'));}
  function openTransfer(item){
    if(transfer?.employee_id===item.user_id&&transfer?.role_id===item.role_id)return;
    if(!allowTransferDiscard())return;
    setError('');setTransfer({employee_id:item.user_id,role_id:item.role_id,to_branch_id:'',reporting_to_user_id:'',reason:''});
  }
  function changeBranch(next){if(next===Number(branch)||!guard.allowDiscard())return;clearDrafts();onBranchChange?.(next);}
  const route = '/branches/' + branch + '/employee-access';

  useEffect(() => {
    let active = true;
    setData(null); setError(''); setTransfer(null); setGrantDraft(emptyGrant()); setNotice('');
    if(branch) request(route).then(value => {if (active) setData(value);})
      .catch(failure => {if (active) setError(failure.message);});
    return () => {active = false;};
  }, [route, request, branch]);

  useEffect(()=>{
    let active=true; setDestination(null);
    if(transfer?.to_branch_id)request('/branches/'+transfer.to_branch_id+'/employee-access').then(value=>{if(active)setDestination(value);}).catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[transfer?.to_branch_id,request]);

  async function update(employee_id, role_id, grant) {
    if(saving)return;
    setSaving(true); setError(''); setNotice('');
    try {
      const result=await request(route, {employee_id, role_id, grant});
      if(grant)setGrantDraft(emptyGrant());
      setNotice(result.changed===false?'No change needed.':'Request submitted for approval. Existing access remains until a different administrator approves.');
      setData(await request(route));
    } catch (failure) {setError(failure.message);}
    finally {setSaving(false);}
  }

  async function submitTransfer(e){
    e.preventDefault(); if(saving||!transfer)return; setSaving(true); setError(''); setNotice('');
    try{
      await request('/branches/'+branch+'/employee-transfer',{...transfer,to_branch_id:Number(transfer.to_branch_id),reporting_to_user_id:transfer.reporting_to_user_id?Number(transfer.reporting_to_user_id):null});
      setTransfer(null); setNotice('Transfer submitted for approval. The original branch assignment remains active until approval.');
    }catch(e){setError(e.message);}finally{setSaving(false);}
  }
  const staff = new Map(data?.employees.map(employee => [employee.id, employee]));
  const roles = new Map(data?.roles.map(role => [role.id, role]));
  const staffLabel=id=>staff.get(id)?staff.get(id).full_name+' · '+staff.get(id).employee_code:'Employee '+id;
  const managers=(destination?.assignments||[]).filter(a=>destination.roles.some(r=>r.id===a.role_id&&r.code==='BM'))
    .map(a=>destination.employees.find(e=>e.id===a.user_id)).filter(e=>e?.status==='active');
  return <section className="org-masters-page">
    <div className="page-heading"><div><h1>Branch staff & access</h1><p>View staff, request branch roles or transfer Sales staff. Changes require a separate checker.</p></div></div>
    <section className="panel org-form"><label className="org-select">Staff branch<select value={branch||''} disabled={saving} onChange={e=>changeBranch(Number(e.target.value))}><option value="">Choose a branch</option>{branches.map(b=><option key={b.id} value={b.id}>{b.name} · {b.branch_code}</option>)}</select></label></section>
    {saving&&<p role="status">Submitting an access change. Please wait.</p>}
    {error && <p className="alert" role="alert">{error}</p>}{notice&&<p className="org-alert success" role="status">{notice}</p>}
    {!data ? !error && <p>{branch?'Loading employee access…':'Choose a branch to view staff.'}</p> : <>
      <section className="panel register">
        <div className="register-head"><h2>Branch assignments ({data.assignments.length})</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Employee</th><th>Role</th><th>Account status</th><th>Action</th></tr></thead>
          <tbody>{data.assignments.map(item => <tr key={item.user_id + ':' + item.role_id}><td>{staffLabel(item.user_id)}</td><td>{roles.get(item.role_id)?.display_name||roles.get(item.role_id)?.code||'Inactive role'}</td><td>{staff.get(item.user_id)?.status}</td><td>{roles.get(item.role_id)?.code!=='SUPER_ADMIN' && <><GuardedAction type="button" className="secondary" disabled={saving} reason="Wait for the current access request to finish." onClick={() => update(item.user_id, item.role_id, false)}>Request revoke</GuardedAction>{['SM','BM'].includes(roles.get(item.role_id)?.code)&&<GuardedAction type="button" className="secondary" disabled={saving} reason="Wait for the current access request to finish." onClick={()=>openTransfer(item)}>Transfer</GuardedAction>}</>}</td></tr>)}</tbody>
        </table></div>{!data.assignments.length&&<p>No branch roles are assigned.</p>}
      </section>
      {transfer&&<form className="panel org-form" onSubmit={submitTransfer}><h2>Transfer {staffLabel(transfer.employee_id)}</h2><p>From {branches.find(b=>b.id===branch)?.name||branch}. Reassign open cases and update source team memberships before requesting a transfer. Existing applications stay in their original branch.</p><div className="form-grid">
        <label>Destination branch<select required disabled={saving} value={transfer.to_branch_id} onChange={e=>setTransfer({...transfer,to_branch_id:e.target.value,reporting_to_user_id:''})}><option value="">Choose destination branch</option>{branches.filter(b=>b.id!==branch).map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
        {roles.get(transfer.role_id)?.code==='SM'&&<label>Destination reporting manager<select required disabled={saving} value={transfer.reporting_to_user_id} onChange={e=>setTransfer({...transfer,reporting_to_user_id:e.target.value})}><option value="">Choose Branch Manager</option>{managers.map(m=><option key={m.id} value={m.id}>{m.full_name} · {m.employee_code}</option>)}</select>{transfer.to_branch_id&&destination&&!managers.length&&<small>No active BM at destination.</small>}</label>}
        <label className="field-wide">Transfer reason<textarea required disabled={saving} minLength={5} value={transfer.reason} onChange={e=>setTransfer({...transfer,reason:e.target.value})}/></label></div><p>Effective when approved by a different administrator.</p><div className="button-row"><GuardedAction className="accent" disabled={saving} reason="Wait for the current access request to finish.">Submit transfer for approval</GuardedAction><GuardedAction type="button" className="secondary" disabled={saving} reason="Wait for the current access request to finish." onClick={()=>{if(allowTransferDiscard())setTransfer(null);}}>Cancel</GuardedAction></div></form>}
      <form className="panel org-form" onSubmit={event => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        update(Number(fields.get('employee')), Number(fields.get('role')), true);
      }}>
        <h2>Grant an additional branch role</h2><p>This does not remove the employee's existing assignments.</p>
        <div className="form-grid access-fields">
          <label>Employee<select required disabled={saving} name="employee" value={grantDraft.employee} onChange={e=>setGrantDraft(old=>({...old,employee:e.target.value}))}><option value="">Select employee</option>{data.employees.filter(e=>e.status==='active').map(employee => <option value={employee.id} key={employee.id}>{employee.full_name} · {employee.employee_code}</option>)}</select></label>
          <label>Role<select required disabled={saving} name="role" value={grantDraft.role} onChange={e=>setGrantDraft(old=>({...old,role:e.target.value}))}><option value="">Select role</option>{data.roles.filter(role => role.code !== 'SUPER_ADMIN').map(role => <option value={role.id} key={role.id}>{role.display_name||role.code}</option>)}</select></label>
          <GuardedAction className="accent" disabled={saving} reason="Wait for the current access request to finish.">Request access</GuardedAction>
        </div>
      </form>
      <section className="panel register">
        <div className="register-head"><h2>Access audit log</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Time (UTC)</th><th>Employee</th><th>Role</th><th>Changed by</th><th>Action / reason</th></tr></thead>
          <tbody>{data.audit.map(item => <tr key={item.id}><td>{item.created_at.replace('T', ' ')}</td><td>{staffLabel(item.employee_id)}</td><td>{roles.get(item.role_id)?.code||item.role_code||'—'}</td><td>{staffLabel(item.actor_id)}</td><td>{item.action}{item.destination_branch_id&&<small>To {branches.find(b=>b.id===item.destination_branch_id)?.name||'Destination branch'}</small>}{item.reason&&<small>{item.reason}</small>}</td></tr>)}</tbody>
        </table></div>
        {!data.audit.length && <p className="empty">No access changes recorded.</p>}
      </section>
    </>}
  </section>;
}
