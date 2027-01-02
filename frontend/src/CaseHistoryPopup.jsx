import React,{useState} from 'react';
import CaseOverlayDialog from './CaseOverlayDialog.jsx';
import {formatDate} from './formatters';

function recordedAt(value){
  if(!value)return '—';
  // MySQL audit timestamps are UTC, including ISO strings without an offset.
  const date=new Date(typeof value==='string'&&!/Z$|[+-]\d{2}:\d{2}$/i.test(value)?value+'Z':value);
  if(Number.isNaN(date.getTime()))return '—';
  return formatDate(date)+' · '+new Intl.DateTimeFormat('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:true,timeZone:'Asia/Kolkata'}).format(date)+' IST';
}
function step(stage,substage){return [stage,substage].filter(Boolean).join(' · ')||'—';}
function status(row){return (row.from_status||'—')+' → '+(row.to_status||'—');}

export default function CaseHistoryPopup({history=[],timeline=false,onClose}){
  const [search,setSearch]=useState('');
  const headers=timeline?['When','Action','Step','Status','Details','Actor']:['Moved at','From stage / sub-stage','To stage / sub-stage','Status','Remarks','Employee ID','Time in stage'];
  const rows=history.map(item=>({id:item.id,cells:timeline?[
    recordedAt(item.created_at),item.action||'Workflow update',
    (item.from_sub_stage||item.from_step||'—')+' → '+(item.to_sub_stage||item.to_step||'—'),status(item),item.remarks||'—',item.actor_id||'System'
  ]:[
    recordedAt(item.created_at),step(item.from_stage,item.from_sub_stage),step(item.to_stage,item.to_sub_stage),
    status(item),item.remarks||'—',item.actor_id??'—',item.elapsed_seconds==null?'—':item.elapsed_seconds+' s'
  ]}));
  const visible=rows.filter(row=>row.cells.some(cell=>String(cell).toLowerCase().includes(search.trim().toLowerCase())));
  return <CaseOverlayDialog title="Application history" closeLabel="Close application history" className={'case-history-popup'+(rows.length?'':' is-empty')} onClose={onClose}>
    {rows.length>0?<><div className="case-history-tools"><label>Search history<input type="search" value={search} onChange={event=>setSearch(event.target.value)} placeholder="Stage, status, remarks or employee"/></label><small role="status">{visible.length} of {rows.length} records</small></div>
      <div className="table-scroll" role="region" aria-label="Application history records" tabIndex={0}><table><thead><tr>{headers.map(title=><th key={title} scope="col">{title}</th>)}</tr></thead><tbody>{visible.map(row=><tr key={row.id}>{row.cells.map((cell,index)=><td key={index}>{cell}</td>)}</tr>)}</tbody></table></div>
      {visible.length===0&&<p className="query-empty">No matching history records.</p>}
    </>:<p className="query-empty">No stage movements recorded yet.</p>}
  </CaseOverlayDialog>;
}
