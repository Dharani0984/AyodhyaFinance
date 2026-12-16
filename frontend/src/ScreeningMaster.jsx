import React, {useCallback, useEffect, useState} from 'react';

export default function ScreeningMaster({request,session}) {
  const [items,setItems]=useState([]); const [error,setError]=useState(''); const [notice,setNotice]=useState(''); const [busy,setBusy]=useState(false);
  const roles=session?.role_codes||[]; const canManage=roles.includes('SUPER_ADMIN')||roles.includes('ADMIN');
  const load=useCallback(()=>request('/integration/negative-list').then(result=>{setItems(result.items||[]);setError('');}).catch(failure=>setError(`Negative list: ${failure.message}`)),[request]);
  useEffect(()=>{load();},[load]);
  const add=async event=>{event.preventDefault();const form=event.currentTarget;const values=Object.fromEntries(new FormData(form));setBusy(true);setError('');try{await request('/integration/negative-list',values);setNotice('Entry added.');if(form.isConnected)form.reset();await load();}catch(failure){setError(failure.message);}finally{setBusy(false);}};
  const upload=async event=>{const file=event.target.files?.[0];if(!file)return;const form=new FormData();form.append('file',file);setBusy(true);setError('');try{const response=await fetch('/api/integration/negative-list/bulk',{method:'POST',credentials:'include',body:form});const data=await response.json();if(!response.ok)throw new Error(data.detail||'CSV upload failed');setNotice(`${data.created} entries uploaded.`);await load();}catch(failure){setError(failure.message);}finally{setBusy(false);event.target.value='';}};
  const remove=async id=>{setBusy(true);setError('');try{await request(`/integration/negative-list/${id}`,undefined,'DELETE');await load();}catch(failure){setError(failure.message);}finally{setBusy(false);}};
  return <section className="admin-master-page screening-master-page">
    <div className="page-heading"><div><span className="eyebrow">MASTERS · SCREENING</span><h1>Negative list</h1><p>Manage masked PAN and mobile matches used by the product screening configuration.</p></div><span className="status-pill">{items.length} active</span></div>
    {error&&<p className="alert" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    {canManage&&<section className="panel entry"><h2>Add screening entry</h2><form className="form-grid preops-negative-list-form" onSubmit={add}>
      <label>Match type<select name="match_type"><option>PAN</option><option>MOBILE</option></select></label><label>Value<input name="value" required minLength="10" maxLength="24" autoComplete="off"/></label><label>Reason<input name="reason" required minLength="3" maxLength="500"/></label><button className="accent" disabled={busy}>Add entry</button>
    </form><label className="preops-negative-upload">Bulk upload CSV (match_type,value,reason)<input type="file" accept=".csv,text/csv" disabled={busy} onChange={upload}/></label></section>}
    <section className="panel entry"><div className="section-title"><h2>Active screening entries</h2><span>{items.length} active</span></div><div className="table-scroll"><table><thead><tr><th>Type</th><th>Masked value</th><th>Reason</th><th>Created</th>{canManage&&<th>Action</th>}</tr></thead><tbody>{items.map(item=><tr key={item.id}><td>{item.match_type}</td><td>{item.value_masked}</td><td>{item.reason}</td><td>{item.created_at}</td>{canManage&&<td><button type="button" disabled={busy} onClick={()=>remove(item.id)}>Remove</button></td>}</tr>)}</tbody></table>{items.length===0&&<p className="empty">No active entries. The empty negative list passes screening when this check is enabled.</p>}</div></section>
  </section>;
}
