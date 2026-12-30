import React, {useCallback, useEffect, useState} from 'react';
import {useDiscardGuard} from './admin/SharedComponents';
import {GuardedAction} from './WorkflowUI';

const emptyEntry=()=>({match_type:'PAN',value:'',reason:''});

export default function ScreeningMaster({request,session}) {
  const [items,setItems]=useState([]); const [error,setError]=useState(''); const [notice,setNotice]=useState(''); const [busy,setBusy]=useState(false);
  const roles=session?.role_codes||[]; const canManage=roles.includes('SUPER_ADMIN')||roles.includes('ADMIN');
  const [entry,setEntry]=useState(emptyEntry);
  const dirty=entry.match_type!=='PAN'||Boolean(entry.value||entry.reason);
  useDiscardGuard({open:canManage,dirty,busy,onClose:()=>setEntry(emptyEntry())});
  const change=event=>{const {name,value}=event.target;setEntry(old=>({...old,[name]:value}));};
  const load=useCallback(()=>request('/integration/negative-list').then(result=>{setItems(result.items||[]);setError('');}).catch(failure=>setError(`Negative list: ${failure.message}`)),[request]);
  useEffect(()=>{load();},[load]);
  const add=async event=>{event.preventDefault();if(busy||!canManage)return;const values={...entry};setBusy(true);setError('');try{await request('/integration/negative-list',values);setNotice('Entry added.');setEntry(emptyEntry());await load();}catch(failure){setError(failure.message);}finally{setBusy(false);}};
  const upload=async event=>{const input=event.currentTarget;const file=input.files?.[0];if(!file||busy||!canManage)return;const form=new FormData();form.append('file',file);setBusy(true);setError('');try{const data=await request('/integration/negative-list/bulk',form,'POST');setNotice(`${data.created} entries uploaded.`);await load();}catch(failure){setError(failure.message);}finally{setBusy(false);input.value='';}};
  const remove=async id=>{if(busy||!canManage)return;setBusy(true);setError('');try{await request(`/integration/negative-list/${id}`,undefined,'DELETE');await load();}catch(failure){setError(failure.message);}finally{setBusy(false);}};
  return <section className="admin-master-page screening-master-page">
    <div className="page-heading"><div><span className="eyebrow">MASTERS · SCREENING</span><h1>Negative list</h1><p>Manage masked PAN and mobile matches used by the product screening configuration.</p></div><span className="status-pill">{items.length} active</span></div>
    {busy&&<p role="status">Updating screening entries. Please wait.</p>}
    {error&&<p className="alert" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    {canManage&&<section className="panel entry"><h2>Add screening entry</h2><form className="form-grid preops-negative-list-form" onSubmit={add}>
      <label>Match type<select disabled={busy} name="match_type" value={entry.match_type} onChange={change}><option>PAN</option><option>MOBILE</option></select></label><label>Value<input disabled={busy} name="value" value={entry.value} onChange={change} required minLength="10" maxLength="24" autoComplete="off"/></label><label>Reason<input disabled={busy} name="reason" value={entry.reason} onChange={change} required minLength="3" maxLength="500"/></label><GuardedAction className="accent" disabled={busy} reason="Wait for the current screening action to finish.">Add entry</GuardedAction>
    </form><label className="preops-negative-upload">Bulk upload CSV (match_type,value,reason)<input type="file" accept=".csv,text/csv" disabled={busy} onChange={upload}/></label></section>}
    <section className="panel entry"><div className="section-title"><h2>Active screening entries</h2><span>{items.length} active</span></div><div className="table-scroll"><table><thead><tr><th>Type</th><th>Masked value</th><th>Reason</th><th>Created</th>{canManage&&<th>Action</th>}</tr></thead><tbody>{items.map(item=><tr key={item.id}><td>{item.match_type}</td><td>{item.value_masked}</td><td>{item.reason}</td><td>{item.created_at}</td>{canManage&&<td><GuardedAction type="button" disabled={busy} reason="Wait for the current screening action to finish." onClick={()=>remove(item.id)}>Remove</GuardedAction></td>}</tr>)}</tbody></table>{items.length===0&&<p className="empty">No active entries. The empty negative list passes screening when this check is enabled.</p>}</div></section>
  </section>;
}
