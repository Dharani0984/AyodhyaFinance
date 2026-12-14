import React,{useCallback,useEffect,useState} from 'react';

export default function AllocationOverview({request}){
  const [data,setData]=useState(null);const [error,setError]=useState('');const [loading,setLoading]=useState(false);
  const load=useCallback(async()=>{setLoading(true);setError('');try{setData(await request('/los/allocation/overview'));}catch(e){setError(e.message||'Allocation overview could not be loaded.');}finally{setLoading(false);}},[request]);
  useEffect(()=>{load();},[load]);
  return <section className="allocation-overview"><header className="page-heading"><div><span className="eyebrow">GLOBAL WORK QUEUE</span><h1>Allocation</h1><p>Read-only view of case owners and current team workload.</p></div><button className="secondary" onClick={load} disabled={loading}>{loading?'Loading…':'Refresh'}</button></header>
    {error&&<div className="alert" role="alert">{error} <button className="secondary" onClick={load} disabled={loading}>Retry</button></div>}
    {!error&&loading&&!data&&<section className="panel"><p>Loading allocation…</p></section>}
    {!error&&data&&<><section className="panel"><div className="section-title"><div><span className="eyebrow">TEAM WORKLOAD</span><h2>Open cases by employee</h2></div></div>{data.workload?.length?<div className="org-table-wrap"><table><thead><tr><th>Employee</th><th>Weighted open cases</th></tr></thead><tbody>{data.workload.map(row=><tr key={row.user_id}><td><strong>{row.name}</strong><small>{row.employee_code}</small></td><td>{row.weighted_open_cases}</td></tr>)}</tbody></table></div>:<p className="empty">No active allocation team members were found.</p>}</section>
      <section className="panel"><div className="section-title"><div><span className="eyebrow">CASE OWNERS</span><h2>{data.cases?.length||0} cases</h2></div></div>{data.cases?.length?<div className="org-table-wrap"><table><thead><tr><th>Application</th><th>Stage</th><th>Owning team</th><th>Assigned employee</th><th>Status</th></tr></thead><tbody>{data.cases.map((row,index)=><tr key={`${row.application_id}-${index}`}><td><strong>{row.application_number}</strong></td><td>{row.stage}</td><td>{row.team_name||'—'}</td><td>{row.assigned_user||'—'}{row.employee_code&&<small>{row.employee_code}</small>}</td><td>{row.assignment_status==='UNASSIGNED'?'Waiting in team queue':row.case_status}</td></tr>)}</tbody></table></div>:<p className="empty">No cases are available in the allocation view.</p>}</section>
      {data.alerts?.length>0&&<section className="panel"><div className="section-title"><div><span className="eyebrow">NEEDS ATTENTION</span><h2>Unassigned alerts</h2></div></div><ul>{data.alerts.map(alert=><li key={alert.id}>{alert.application_id} · {alert.stage_code} · {alert.message}</li>)}</ul></section>}</>}
  </section>;
}
