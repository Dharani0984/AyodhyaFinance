import React, {useEffect, useState} from 'react';
import AccordionSidebar from './AccordionSidebar';
import logo from './assets/ayodhya-finance.webp';
import './lms-workspace.css';

const money = value => value==null?'—':new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(Number(value));
const labelRole = role => ({borrower:'Applicant',co_borrower:'Co-applicant',guarantor:'Guarantor'})[role]||role;
const dateLabel = value => value ? String(value).slice(0,10).split('-').reverse().join('-') : '—';

function LoanLedger({detail,request}) {
  const [data,setData]=useState(null);
  const [error,setError]=useState('');
  const [attempt,setAttempt]=useState(0);
  useEffect(()=>{
    let active=true;setData(null);setError('');
    request('/lms/accounts/'+encodeURIComponent(detail.application_id)+'/ledger')
      .then(result=>{if(active)setData(result);})
      .catch(failure=>{if(active)setError(failure.message||'Unable to load the loan ledger.');});
    return ()=>{active=false;};
  },[detail.application_id,request,attempt]);
  if(error)return <div role="alert"><p>{error}</p><button className="secondary" onClick={()=>setAttempt(n=>n+1)}>Retry ledger</button></div>;
  if(!data)return <p role="status">Loading opening ledger…</p>;
  return <div className="lms-ledger">
    <h3>Principal ledger</h3>
    <p>{data.simulated?'TEST · No live funds. ':''}Opening principal only. Collections and live outstanding balances are not enabled.</p>
    <div className="lms-field-grid">
      {[['Opening principal',money(data.opening_principal)],['Net disbursal',money(data.net_disbursal)],
        ['Deducted fees',money(data.deducted_fees)],['Current outstanding','Not available'],['Days past due','Not available']].map(([label,value])=>
        <div key={label}><small>{label}</small><strong>{value}</strong></div>)}
    </div>
    <div className="lms-table-wrap" tabIndex={0} aria-label="Principal ledger entries">
      <table><thead><tr><th>Date</th><th>Entry</th><th>Reference</th><th>Principal debit</th><th>Principal credit</th><th>Balance after entry</th></tr></thead>
      <tbody>{data.entries.map(row=><tr key={row.type}><td>{dateLabel(row.effective_date)}</td><td>Loan opening</td><td>{row.reference}</td>
        <td>{money(row.principal_debit)}</td><td>{money(row.principal_credit)}</td><td>{money(row.balance_after_entry)}</td></tr>)}</tbody></table>
    </div>
    <h3>Contractual repayment schedule</h3>
    {data.calendar_message&&<p className={data.calendar_status==='DATES_REQUIRED'?'lms-calendar-warning':''} role="status">{data.calendar_message}</p>}
    <div className="lms-field-grid">
      {[['Total scheduled principal',money(data.scheduled_principal)],['Total scheduled interest',money(data.scheduled_interest)],
        ['Total scheduled payments',money(data.scheduled_payment)],['Principal rounding difference',money(data.principal_rounding_difference)]].map(([label,value])=>
        <div key={label}><small>{label}</small><strong>{value}</strong></div>)}
    </div>
    <div className="lms-table-wrap" tabIndex={0} aria-label="Contractual instalments">
      <table><thead><tr><th>Period</th><th>Due date</th><th>Payment</th><th>Principal</th><th>Interest</th><th>Scheduled balance</th></tr></thead>
      <tbody>{data.instalments.map(row=><tr key={row.period}><td>{row.period}</td><td>{row.due_date?dateLabel(row.due_date):'Not confirmed'}</td>
        <td>{money(row.payment)}</td><td>{money(row.principal)}</td><td>{money(row.interest)}</td><td>{money(row.balance)}</td></tr>)}</tbody></table>
    </div>
  </div>;
}

function LoanDetail({detail,onClose,request}) {
  const [tab,setTab]=useState('overview');
  return <section className="panel lms-detail">
    <div className="lms-section-header"><h2>{detail.loan_number}</h2><button className="secondary" onClick={onClose}>Back to list</button></div>
    <p>{detail.simulated?'TEST · Simulated payout, not a live loan':'Boarded loan'} · {detail.application_number}</p>
    <div className="lms-detail-tabs" aria-label="Loan detail sections">
      <button className="secondary" aria-pressed={tab==='overview'} onClick={()=>setTab('overview')}>Overview</button>
      <button className="secondary" aria-pressed={tab==='ledger'} onClick={()=>setTab('ledger')}>Loan ledger</button>
    </div>
    {tab==='ledger'?<LoanLedger detail={detail} request={request}/>:<>
    <div className="lms-field-grid">
      {[['Customer',detail.borrower_name],['Customer number',detail.customer_number],['Product',detail.product_code],
        ['Sanctioned principal',money(detail.gross_principal)],['Net disbursal',money(detail.net_disbursal)],['Disbursement date',dateLabel(detail.disbursement_date)],
        ['Annual nominal rate',detail.annual_interest_rate+'%'],['Tenure',detail.tenure_months+' months'],['Transaction reference',detail.utr],
        ['Mandate',(detail.mandate?.status||'Not recorded')+(detail.mandate?.mode?' · '+detail.mandate.mode:'')]].map(([name,value])=>
        <div key={name}><small>{name}</small><strong>{value}</strong></div>)}
    </div>
    <h3>Parties</h3><ul className="lms-party-list">{(detail.parties||[]).map((party,i)=><li key={party.party_id||i}>{labelRole(party.role)} · {party.name}</li>)}</ul>
    <h3>Issued repayment schedule</h3>
    <p>Read-only snapshot from LOS. Open Loan ledger for principal evidence and contractual calendar readiness.</p>
    <div className="lms-table-wrap" tabIndex={0} aria-label="Issued repayment schedule">
      <table><thead><tr><th>Period</th><th>Payment</th><th>Principal</th><th>Interest</th><th>Scheduled balance</th></tr></thead>
        <tbody>{(detail.repayment_schedule||[]).map(row=><tr key={row.period}><td>{row.period}</td><td>{money(row.payment)}</td><td>{money(row.principal)}</td><td>{money(row.interest)}</td><td>{money(row.balance)}</td></tr>)}</tbody>
      </table>
    </div>
    </>}
  </section>;
}

export default function LmsWorkspace({session, request, onSignOut, onExitViewAs, onSwitchLos}) {
  const [data,setData]=useState(null);
  const [branch,setBranch]=useState('');
  const [error,setError]=useState('');
  const [loading,setLoading]=useState(true);
  const [refresh,setRefresh]=useState(0);
  const [page,setPage]=useState('dashboard');
  const [search,setSearch]=useState('');
  const [filter,setFilter]=useState('');
  const [mode,setMode]=useState('ALL');
  const [pageNumber,setPageNumber]=useState(1);
  const [list,setList]=useState(null);
  const [listError,setListError]=useState('');
  const [detailId,setDetailId]=useState(null);
  const [detail,setDetail]=useState(null);
  const [detailError,setDetailError]=useState('');
  const branchParam=branch?'branch_id='+encodeURIComponent(branch):'';
  useEffect(()=>{
    let current=true;
    setLoading(true);setError('');
    request('/lms/workspace'+(branchParam?'?'+branchParam:''))
      .then(result=>{if(current)setData(result);})
      .catch(failure=>{if(current){setData(null);setError(failure.message||'Unable to open LMS. Please retry.');}})
      .finally(()=>{if(current)setLoading(false);});
    return ()=>{current=false;};
  },[branchParam,refresh,request]);
  useEffect(()=>{
    if(page==='dashboard'||!data||loading||error)return;
    let current=true;
    setList(null);setListError('');
    const params=new URLSearchParams(branchParam);params.set('page',pageNumber);
    if(page==='accounts'&&filter)params.set('search',filter);
    if(page==='accounts'&&mode!=='ALL')params.set('mode',mode);
    request('/lms/'+(page==='accounts'?'accounts':'boarding-issues')+'?'+params.toString())
      .then(result=>{if(current)setList(result);})
      .catch(failure=>{if(current)setListError(failure.message||'Unable to load records. Please retry.');});
    return ()=>{current=false;};
  },[page,branchParam,pageNumber,filter,mode,refresh,request,data,loading,error]);
  useEffect(()=>{
    if(detailId==null)return;
    let current=true;setDetail(null);setDetailError('');
    request('/lms/accounts/'+encodeURIComponent(detailId))
      .then(result=>{if(current)setDetail(result);})
      .catch(failure=>{if(current)setDetailError(failure.message||'Unable to load loan details.');});
    return ()=>{current=false;};
  },[detailId,refresh,request]);
  const available=data?.branches||[];
  const summary=data?.summary||{};
  const go=(target,selectedMode='ALL')=>{setPage(target);setMode(selectedMode);setPageNumber(1);setSearch('');setFilter('');setDetailId(null);setList(null);};
  const items=[
    {id:'dashboard',label:'Dashboard',icon:'dashboard',onSelect:()=>go('dashboard')},
    {id:'accounts',label:'Loan accounts',icon:'register',onSelect:()=>go('accounts')},
    {id:'issues',label:'Boarding issues',icon:'query',onSelect:()=>go('issues')},
  ];
  const retry=()=>setRefresh(v=>v+1);
  const branchName=id=>available.find(row=>Number(row.id)===Number(id))?.name||'Branch '+id;
  return <div className="lms-shell">
    <header className="lms-header">
      <div className="wordmark"><img src={logo} alt="Ayodhya Finance"/><span>Ayodhya Finance</span></div>
      <strong className="lms-module-label">LMS</strong>
      <div className="lms-header-actions">
        {session.modules?.includes('LOS')&&<button type="button" className="secondary" onClick={onSwitchLos}>Switch to LOS</button>}
        {session.view_as&&<button type="button" className="secondary" onClick={onExitViewAs}>Exit user view</button>}
        <span className="lms-profile">{session.full_name||session.employee_code}</span>
        <button type="button" className="secondary" onClick={onSignOut}>Sign out</button>
      </div>
    </header>
    <div className="lms-body">
      <aside className="lms-navigation"><AccordionSidebar items={items} activeId={page} ariaLabel="LMS navigation"/></aside>
      <main className="lms-main">
        <div className="page-heading"><div><h1>{page==='dashboard'?'LMS dashboard':page==='accounts'?'Loan accounts':'Boarding issues'}</h1>
          <p>Loan management workspace</p></div>
          <label>Branch<select aria-label="LMS branch" value={branch} disabled={loading||!available.length}
            onChange={event=>{setBranch(event.target.value);setPageNumber(1);setDetailId(null);setList(null);}}>
            <option value="">All assigned branches</option>
            {available.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}
          </select></label>
          {(loading||!available.length)&&<small>{loading?'Checking your access…':'No active LMS branch assigned.'}</small>}
          <button className="secondary" onClick={retry}>Refresh</button>
        </div>
        {loading?<div className="panel" role="status">Loading workspace…</div>:error?
          <section className="panel" role="alert"><p>{error}</p><button className="secondary" onClick={()=>{setBranch('');retry();}}>Retry</button></section>:
          <>
            {page==='dashboard'?<>
              <section className="panel lms-access-summary"><h2>Workspace access</h2>
                <div className="lms-stat"><span>Assigned branches</span><strong>{available.length}</strong></div>
                <div className="lms-stat"><span>Role</span><strong>{(data?.role_codes||[]).join(', ')||'No role'}</strong></div>
                {!available.length&&<p>Ask your administrator to assign an active LMS branch role.</p>}
              </section>
              <section className="panel"><h2>Loan boarding</h2>
                <div className="lms-metrics">
                  <button className="secondary" onClick={()=>go('accounts','LIVE')}><small>Live accounts</small><strong>{summary.live_accounts??'—'}</strong></button>
                  <button className="secondary" onClick={()=>go('accounts','TEST')}><small>Test accounts</small><strong>{summary.test_accounts??'—'}</strong></button>
                  <button className="secondary" onClick={()=>go('issues')}><small>Needs attention</small><strong>{summary.boarding_issues??'—'}</strong></button>
                </div>
                <p>Only verified LOS test payouts can board in this release. Test accounts are separate from live funds. Opening principal evidence is available in each loan ledger. Collection posting and current outstanding are not enabled.</p>
              </section></>:detailId!=null?
              detail?<LoanDetail detail={detail} request={request} onClose={()=>setDetailId(null)}/>:<section className="panel" role={detailError?'alert':'status'}>
                <p>{detailError||'Loading loan details…'}</p><button className="secondary" onClick={()=>setDetailId(null)}>Back to list</button>
                {detailError&&<button className="secondary" onClick={retry}>Retry</button>}</section>:
              <section className="panel">
                <div className="lms-section-header"><h2>{page==='accounts'?'Loan account list':'Needs review in LOS'}</h2>
                {page==='accounts'&&<form className="lms-search" onSubmit={event=>{event.preventDefault();setPageNumber(1);setFilter(search.trim());}}>
                  <select aria-label="Loan account mode" value={mode} onChange={event=>{setMode(event.target.value);setPageNumber(1);}}><option value="ALL">All accounts</option><option value="TEST">Test</option><option value="LIVE">Live</option></select>
                  <input aria-label="Search loan accounts" placeholder="LAN, application, customer" value={search} maxLength={100} onChange={event=>setSearch(event.target.value)}/>
                  <button className="secondary">Search</button>
                  {filter&&<button type="button" className="secondary" onClick={()=>{setSearch('');setFilter('');setPageNumber(1);}}>Clear</button>}
                </form>}</div>
                {page==='issues'&&<p>Resolve the indicated payout evidence in LOS. The reconciliation worker retries automatically; this screen cannot create a loan or repeat a payment.</p>}
                {listError?<div role="alert"><p>{listError}</p><button className="secondary" onClick={retry}>Retry</button></div>:!list?<p role="status">Loading records…</p>:
                  !list.items?.length?<p>{page==='accounts'?'No boarded loans found. Qualifying LOS payout records will appear automatically.':'No unresolved boarding issues in your assigned branches.'}</p>:
                  <div className="lms-table-wrap" tabIndex={0} aria-label={page==='accounts'?'Loan accounts':'Boarding issues'}>
                    {page==='accounts'?<table><thead><tr><th>LAN</th><th>Customer</th><th>Branch</th><th>Principal</th><th>Net disbursal</th><th>Status</th><th>Action</th></tr></thead>
                      <tbody>{list.items.map(row=><tr key={row.application_id}><td>{row.loan_number}<small>{row.application_number}</small></td><td>{row.borrower_name}<small>{row.customer_number}</small></td>
                        <td>{branchName(row.branch_id)}</td><td>{money(row.gross_principal)}</td><td>{money(row.net_disbursal)}</td><td>{row.simulated?'TEST · Boarded':'Boarded'}</td>
                        <td><button className="secondary" onClick={()=>setDetailId(row.application_id)}>View {row.loan_number}</button></td></tr>)}</tbody></table>:
                    <table><thead><tr><th>Application</th><th>Branch</th><th>Reason</th></tr></thead><tbody>{list.items.map(row=><tr key={row.application_id}>
                      <td>{row.application_number}</td><td>{branchName(row.branch_id)}</td><td>{row.reason}</td></tr>)}</tbody></table>}
                  </div>}
                {!!list&&<div className="lms-pagination"><span>{list.total} records · Page {pageNumber}</span>
                  <button className="secondary" disabled={pageNumber===1} title={pageNumber===1?'You are on the first page':undefined} onClick={()=>setPageNumber(n=>n-1)}>Previous</button>
                  <button className="secondary" disabled={pageNumber*list.page_size>=list.total} title={pageNumber*list.page_size>=list.total?'No more records':undefined} onClick={()=>setPageNumber(n=>n+1)}>Next</button></div>}
              </section>}
          </>}
      </main>
    </div>
  </div>;
}
