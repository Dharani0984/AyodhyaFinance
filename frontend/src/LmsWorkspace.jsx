import React, {useEffect, useState} from 'react';
import AccordionSidebar from './AccordionSidebar';
import logo from './assets/ayodhya-finance.webp';
import './lms-workspace.css';

export default function LmsWorkspace({session, request, onSignOut, onExitViewAs, onSwitchLos}) {
  const [data, setData] = useState(null);
  const [branch, setBranch] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [page, setPage] = useState('dashboard');
  useEffect(() => {
    let current = true;
    setLoading(true); setError('');
    request('/lms/workspace' + (branch ? '?branch_id=' + encodeURIComponent(branch) : ''))
      .then(result => { if (current) setData(result); })
      .catch(failure => { if (current) { setData(null); setError(failure.message || 'Unable to open LMS. Please retry.'); } })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [branch, refresh, request]);
  const available = data?.branches || [];
  const items = [
    {id:'dashboard', label:'Dashboard', icon:'dashboard', onSelect:()=>setPage('dashboard')},
    {id:'accounts', label:'Loan accounts', icon:'register', onSelect:()=>setPage('accounts')},
  ];
  return <div className="lms-shell">
    <header className="lms-header">
      <div className="wordmark"><img src={logo} alt="Ayodhya Finance"/><span>Ayodhya Finance</span></div>
      <strong className="lms-module-label">LMS</strong>
      <div className="lms-header-actions">
        {session.modules?.includes('LOS') && <button type="button" className="secondary" onClick={onSwitchLos}>Switch to LOS</button>}
        {session.view_as && <button type="button" className="secondary" onClick={onExitViewAs}>Exit user view</button>}
        <span className="lms-profile">{session.full_name || session.employee_code}</span>
        <button type="button" className="secondary" onClick={onSignOut}>Sign out</button>
      </div>
    </header>
    <div className="lms-body">
      <aside className="lms-navigation"><AccordionSidebar items={items} activeId={page} ariaLabel="LMS navigation"/></aside>
      <main className="lms-main">
        <div className="page-heading"><div><h1>{page==='dashboard'?'LMS dashboard':'Loan accounts'}</h1>
          <p>Loan management workspace</p></div>
          <label>Branch<select aria-label="LMS branch" value={branch} disabled={loading || !available.length}
            onChange={event=>setBranch(event.target.value)}>
            <option value="">All assigned branches</option>
            {available.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}
          </select></label>
          {(loading||!available.length)&&<small>{loading?'Checking your access…':'No active LMS branch assigned.'}</small>}
        </div>
        {loading ? <div className="panel" role="status">Loading workspace…</div> : error ?
          <section className="panel" role="alert"><p>{error}</p><button className="secondary" onClick={()=>{setBranch('');setRefresh(v=>v+1);}}>Retry</button></section> :
          <><section className="panel lms-access-summary"><h2>Workspace access</h2>
            <div className="lms-stat"><span>Assigned branches</span><strong>{available.length}</strong></div>
            <div className="lms-stat"><span>Role</span><strong>{(data?.role_codes||[]).join(', ')||'No role'}</strong></div>
            {!available.length&&<p>Ask your administrator to assign an active LMS branch role.</p>}
          </section>
          <section className="panel lms-empty"><h2>{page==='dashboard'?'Portfolio':'Loan account list'}</h2>
            <p>Loan boarding is not available yet. Portfolio and financial records will appear after Phase 2 is enabled.</p>
          </section></>}
      </main>
    </div>
  </div>;
}
