import React,{useState} from 'react';
import {FileText, ClipboardCheck, ShieldCheck, Wallet, UserRound, Coins, ChartNoAxesColumn, Landmark, MessageSquare, ArrowRight, CalendarDays, Clock, Tag} from 'lucide-react';
import {dashboardGroups,metricCount,dashboardStageCounts,unavailableDashboardMetrics} from './dashboardMetrics';
import {formatIndianAmount,formatDate} from './formatters';

const icons=[FileText,ShieldCheck,ClipboardCheck,Wallet,UserRound,Coins,ClipboardCheck,Clock,Tag,Coins,ClipboardCheck,ShieldCheck,FileText,ShieldCheck];
const choices=[['Today','Today'],['This month','Current month'],['Last month','Last month']];
const fmt=value=>value.toLocaleString('en-IN');
const periodLabel=period=>!period||period==='Select Period'||period==='All dates'?'All dates':period;

function DashboardCard({label,Icon,primary,period,rows,scopeRows,inPeriod,onOpen}){
  const unavailable=unavailableDashboardMetrics.has(label);
  const count=metricCount(rows,label);
  return <article className={'dashboard-stat enterprise-metric'+(primary?' primary-metric':'')} aria-label={label}>
    <div className="enterprise-metric-title"><Icon size={17} aria-hidden="true"/><h3>{label}</h3></div>
    {unavailable?<div className="enterprise-metric-unavailable"><strong>—</strong><span>Data unavailable</span></div>:<>
      <button type="button" className="enterprise-metric-figure" aria-label={label+' · '+periodLabel(period)+' · '+count+' records'} onClick={()=>onOpen(label,period)}>
        <strong>{fmt(count)}</strong><span>{periodLabel(period)}</span><ArrowRight size={15} aria-hidden="true"/>
      </button>
      <div className="enterprise-metric-periods">{choices.map(([value,caption])=>{
        const total=metricCount(scopeRows.filter(row=>inPeriod(row,value)),label);
        return <button type="button" key={value} className="dashboard-stat-count" aria-label={label+' · '+caption+' · '+total+' records'} onClick={()=>onOpen(label,value)}><span>{caption}</span><strong>{fmt(total)}</strong></button>;
      })}</div>
    </>}
  </article>;
}

function StageBreakdown({rows,stages,period,onOpen}){
  const [mode,setMode]=useState('graph');
  const data=dashboardStageCounts(rows,stages);
  const max=Math.max(1,...data.map(x=>x.count));
  return <article className="dashboard-widget enterprise-stage-breakdown">
    <h2><ChartNoAxesColumn size={18} aria-hidden="true"/> Current performance</h2>
    <div className="enterprise-widget-toolbar"><span>{fmt(rows.length)} records · {periodLabel(period)}</span><div className="chart-switch" aria-label="Performance display">{['graph','data'].map(value=><button key={value} type="button" aria-pressed={mode===value} onClick={()=>setMode(value)}>{value==='graph'?'Graph':'Data'}</button>)}</div></div>
    {mode==='graph'?<div className="enterprise-stage-bars">{data.map(({label,count})=><div className="enterprise-stage-bar" key={label}>
      <span>{label}</span><div className="enterprise-bar-track" aria-hidden="true"><span style={{width:(count/max*100)+'%'}}/></div>
      {label==='Not recorded'?<strong>{fmt(count)}</strong>:<button type="button" onClick={()=>onOpen(label,period)} aria-label={label+' stage · '+count+' records'}>{fmt(count)}</button>}
    </div>)}</div>:<div className="table-scroll"><table><thead><tr><th scope="col">Current stage</th><th scope="col">Records</th></tr></thead><tbody>{data.map(({label,count})=><tr key={label}><td>{label}</td><td>{label==='Not recorded'?fmt(count):<button type="button" className="enterprise-count-link" onClick={()=>onOpen(label,period)}>{fmt(count)}</button>}</td></tr>)}</tbody><tfoot><tr><th scope="row">Total</th><td>{fmt(rows.length)}</td></tr></tfoot></table></div>}
  </article>;
}

export default function DashboardWorkspace({children,scopeRows,period,inPeriod,stages,branchName,onOpen,linkFor,loading,error,onRefresh}){
  const rows=scopeRows.filter(row=>inPeriod(row,period));
  const recent=[...rows].sort((a,b)=>String(b.created_at||'').localeCompare(String(a.created_at||''))).slice(0,6);
  return <div className="reference-dashboard enterprise-dashboard">
    <section className="dashboard-toolbar" aria-label="Dashboard filters">{children}</section>
    {loading?<section className="panel enterprise-dashboard-state" role="status">Loading dashboard figures…</section>:error?<section className="panel enterprise-dashboard-state" role="alert">Dashboard data could not be loaded. <button type="button" className="secondary" onClick={onRefresh}>Retry</button></section>:<>
      <p className="enterprise-dashboard-scope"><CalendarDays size={16} aria-hidden="true"/> Metrics show current record state by creation date (IST), not historical stage events.</p>
      <section className="dashboard-stat-grid" aria-label="Application status metrics">{dashboardGroups.map((group,index)=><div className={'dashboard-stat-row row-'+group.length} key={index}>{group.map((label,i)=><DashboardCard key={label} label={label} primary={index===0} Icon={icons[(index===0?0:index===1?4:9)+i]} period={period} rows={rows} scopeRows={scopeRows} inPeriod={inPeriod} onOpen={onOpen}/>)}</div>)}</section>
      <section className="dashboard-chart-grid enterprise-dashboard-analytics" aria-label="Portfolio analytics">
        <StageBreakdown rows={rows} stages={stages} period={period} onOpen={onOpen}/>
        <div className="enterprise-dashboard-aside">
          <article className="dashboard-widget enterprise-branch-performance"><h2><Landmark size={18} aria-hidden="true"/> Branch performance</h2><div className="enterprise-branch-body"><strong>{branchName}</strong>
            <dl>{[[periodLabel(period),rows.length],['Current month',scopeRows.filter(row=>inPeriod(row,'This month')).length],['Last month',scopeRows.filter(row=>inPeriod(row,'Last month')).length]].map(([label,count],i)=><div key={i}><dt>{label}</dt><dd>{fmt(count)}</dd></div>)}</dl>
          </div></article>
          <article className="dashboard-widget enterprise-unavailable-widget"><h2><MessageSquare size={18} aria-hidden="true"/> Reporting availability</h2><p>Bureau, RTD, insurance, lending partner and query totals are not available from the current dashboard data source.</p></article>
        </div>
      </section>
      <article className="dashboard-table-widget enterprise-recent-applications"><h2><FileText size={18} aria-hidden="true"/> Recent applications</h2><div className="enterprise-widget-toolbar"><span>{fmt(recent.length)} of {fmt(rows.length)} records</span><button className="secondary" type="button" onClick={()=>onOpen('Logins',period)}>View register <ArrowRight size={14} aria-hidden="true"/></button></div>
      <div className="table-scroll"><table><thead><tr>{['Application','Product','Requested amount','Created','Current stage','Status'].map(label=><th key={label} scope="col">{label}</th>)}</tr></thead><tbody>{recent.map(row=><tr key={row._registerKey||'application-'+row.id}><td><a href={linkFor(row)} target="_blank" rel="noopener">{row.application_number}</a></td><td>{row.product_name||row.product_code||'—'}</td><td>{formatIndianAmount(row.requested_amount)}</td><td>{formatDate(row.created_at)}</td><td>{row.stage||'—'}</td><td><span className="status-pill">{row.status||'—'}</span></td></tr>)}</tbody></table></div>
      {!recent.length&&<p className="empty">No applications match the selected filters.</p>}</article>
    </>}
  </div>;
}
