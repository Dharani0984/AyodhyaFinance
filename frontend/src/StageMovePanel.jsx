import React, {useEffect, useId, useImperativeHandle, useRef, useState} from 'react';
import {X} from 'lucide-react';
import './stageMove.css';

const stages=['Pre-Ops','Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'];
const label=stage=>stage==='Disbursal'?'Disbursement':stage;
const stamp=value=>value?new Date(/Z$|[+-]\d\d:\d\d$/.test(value)?value:value+'Z').toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}):'—';
const duration=value=>{const s=Math.max(0,Math.floor(value||0));return [Math.floor(s/86400)+'d',Math.floor(s%86400/3600)+'h',Math.floor(s%3600/60)+'m',s%60+'s'].join(' ');};
export default function StageMovePanel({request,path,record,onUpdated,onNavigate,ref}){
  const [data,setData]=useState(null),[error,setError]=useState(''),[tab,setTab]=useState('Stage'),[action,setAction]=useState(''),[target,setTarget]=useState('Pre-Ops'),[message,setMessage]=useState(''),[busy,setBusy]=useState(false),[pending,setPending]=useState([]),[notice,setNotice]=useState('');
  const key=useRef(null),locked=useRef(false);
  const [open,setOpen]=useState(false);
  const drawer=useRef(null),opener=useRef(null),titleId=useId(),drawerId=useId();
  function openPanel(value='Stage'){
    if(!open)opener.current=document.activeElement;
    setTab(value);setOpen(true);
    if(value==='TAT')refresh();
  }
  function closePanel(){setOpen(false);}
  useImperativeHandle(ref,()=>({open:openPanel}));
  useEffect(()=>{
    if(!open)return;
    const element=drawer.current;
    if(element.showModal)element.showModal();else element.setAttribute('open','');
    element.querySelector('.stage-move-close')?.focus();
    return ()=>{
      if(element.close)element.close();else element.removeAttribute('open');
      if(opener.current?.isConnected)opener.current.focus();
    };
  },[open]);
  function navigate(item){closePanel();onNavigate(item);}
  async function refresh(){
    try{
      const result=await request(path+'/stage-move');setData(result);setError('');
      if(result.active?.status==='OPEN'){setPending([]);return;}
      if(result.stage==='Pre-Ops'){
        const checks=await Promise.all(['Document Scrutiny','KYC Verification','Screening (dedupe, bureau, CERSAI)','Query Clearance'].map(async step=>({step,...await request(path+'/preops/readiness?step='+encodeURIComponent(step))})));
        setPending(checks.flatMap(check=>(check.items||[]).filter(item=>!item.done).map(item=>({...item,step:check.step,eligible_role:'PREOPS'}))));
      }else if(result.stage==='Credit'){
        const work=await request('/los/credit/cases/'+record.id);
        setPending((work.cam_readiness?.items||[]).filter(item=>!item.done).map(item=>({...item,step:'CAM (Credit Appraisal Memo)',eligible_role:'Credit'})));
      }else if(['Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'].includes(result.stage)){
        const work=await request('/los/post-sanction/cases/'+record.id);
        setPending([...(work.approved_credit_error?[{label:'Valid Credit Approval',step:result.step,eligible_role:'Credit'}]:[]),...(work.qc_checks||[]).filter(item=>!item.done && item.required!==false && item.status!=='VERIFIED').map(item=>({...item,step:result.step,eligible_role:'QC'}))]);
      }else setPending([]);
    }catch(e){setError(e.message);setPending([]);}
  }
  useEffect(()=>{setData(null);setAction('');setMessage('');key.current=null;refresh();},[path,record.stage,record.sub_stage,record.status,record.stage_move_open,record.stage_entered_at]);
  useEffect(()=>{const timer=setInterval(refresh,30000);return ()=>clearInterval(timer);},[path,record.stage,record.sub_stage]);
  async function submit(e){
    e.preventDefault();if(locked.current)return;locked.current=true;setBusy(true);setError('');setNotice('');
    try{
      const issues=message.split('\n').map(x=>x.trim()).filter(Boolean);
      let result;
      if(action==='raise'){
        key.current=key.current||globalThis.crypto?.randomUUID?.()||('move-'+Date.now()+'-'+Math.random().toString(36).slice(2));
        result=await request(path+'/stage-move',{target_stage:target,issues,request_id:key.current,expected_stage:data.stage,expected_step:data.step||''});
      }else result=await request(path+'/stage-move/'+data.active.id+'/'+action,action==='issues'?{version:data.active.version,issues}:{version:data.active.version,message:message.trim()});
      setNotice('Stage Move saved · '+String(result.status||'updated').replaceAll('_',' ')+'. If the case is no longer in your stage, return to the application register.');setAction('');setMessage('');key.current=null;await onUpdated();await refresh();
    }catch(e){setError(e.message);try{setData(await request(path+'/stage-move'));}catch{}}
    finally{locked.current=false;setBusy(false);}
  }
  const active=data?.active, current=data?.stage||record.stage;
  const items=[...(data?.pending_items||[]),...pending];
  const preopsSteps=['Document Scrutiny','KYC Verification','Screening (dedupe, bureau, CERSAI)','Query Clearance'];
  async function reopen(item){
    if(locked.current)return;
    locked.current=true;setBusy(true);
    try{await request(path+'/preops/recheck?step='+encodeURIComponent(item.step),{});await onUpdated();await refresh();navigate(item);}
    catch(e){setError(e.message);}
    finally{locked.current=false;setBusy(false);}
  }
  return <>
   <div className="stage-move-launchers" role="group" aria-label="Stage and TAT">
     {['Stage','TAT'].map(value=><button key={value} type="button" className="secondary" aria-haspopup="dialog" aria-expanded={open&&tab===value} aria-controls={open?drawerId:undefined} onClick={()=>openPanel(value)}>{value}</button>)}
   </div>
   {open&&<dialog ref={drawer} id={drawerId} className="workflow-confirm case-info-dialog case-details-drawer stage-move-drawer" aria-labelledby={titleId} onCancel={event=>{if(event.target!==event.currentTarget)return;event.preventDefault();event.stopPropagation();closePanel();}}>
    <header className="case-info-dialog-header stage-move-header"><h2 id={titleId}>Stage &amp; TAT</h2><button type="button" className="secondary case-info-close stage-move-close" aria-label="Close Stage and TAT" onClick={closePanel}><X size={18} aria-hidden="true"/></button></header>
    <section className="stage-move-panel">
    <nav className="stage-move-tabs" aria-label="Case progress">{['Stage','TAT'].map(value=><button type="button" className={tab===value?'accent':'secondary'} key={value} aria-pressed={tab===value} onClick={()=>{setTab(value);if(value==='TAT')refresh();}}>{value}</button>)}<button className="secondary" type="button" onClick={refresh}>Refresh</button></nav>
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert" className="stage-move-error">{error}</p>}
    {!data?(error?null:<p role="status">Loading workflow position…</p>):tab==='TAT'?<>
      <p><strong>Total elapsed:</strong> {duration(data.tat.total_seconds)}{data.status==='Completed'?'':' · includes time so far'}</p>
      <div className="stage-move-scroll"><table><thead><tr><th>Stage / visit</th><th>Entered (IST)</th><th>Elapsed</th></tr></thead><tbody>{data.tat.visits.map((visit,i)=><tr key={i}><td>{label(visit.stage)}{visit.open?' · current':''}</td><td>{stamp(visit.entered_at)}</td><td>{duration(visit.seconds)}</td></tr>)}</tbody></table></div>
      <dl>{Object.entries(data.tat.stage_totals).map(([stage,seconds])=><div key={stage}><dt>{label(stage)} total</dt><dd>{duration(seconds)}</dd></div>)}</dl>
    </>:<>
      <ol className="stage-move-track">{stages.map(stage=><li key={stage} className={stage===current?'current':''}>{label(stage)}</li>)}</ol>
      <dl><div><dt>Current stage</dt><dd>{label(current)} · {data.step}</dd></div><div><dt>Pending action</dt><dd>{data.pending_action}</dd></div><div><dt>Eligible role</dt><dd>{data.eligible_roles.join(', ')||'Existing application owner'}</dd></div><div><dt>Assigned to</dt><dd>{data.assignee_name||'Not assigned'}</dd></div><div><dt>Next stage</dt><dd>{label(data.next_stage)||'—'}</dd></div></dl>
      {data.no_eligible_user&&<p role="alert">No eligible user. Contact Admin to resolve assignment.</p>}
      {!!items.length&&<details><summary>Mandatory pending items ({items.length})</summary><ul>{items.map((item,i)=><li key={i}><button type="button" className="stage-item-link" onClick={()=>item.tab==='Stage Move'?setAction(data.permissions.reply?'reply':''):navigate(item)}>{item.label||item.error||item.rule_code||item.name}</button><small> · {item.eligible_role||data.eligible_roles.join(', ')}</small>{!active&&data.permissions.raise&&current==='Pre-Ops'&&preopsSteps.indexOf(item.step)>=0&&preopsSteps.indexOf(item.step)<preopsSteps.indexOf(data.step)&&<button type="button" className="secondary" disabled={busy} onClick={()=>reopen(item)}>Recheck</button>}</li>)}</ul></details>}
      {active&&<div className="stage-move-active"><strong>{active.status.replaceAll('_',' ')}: {label(active.source_stage)} → {label(active.target_stage)}</strong><ul>{active.issues.map(issue=><li key={issue}>{issue}</li>)}</ul>{active.reply&&<p>{active.reply}</p>}{!!active.changed_fields?.length&&<details><summary>Changed inputs</summary>{active.changed_fields.join(', ')}</details>}</div>}
      <div className="stage-move-actions">{Object.entries({raise:'Stage Move',reply:'Reply and return',cancel:'Cancel move',add_issues:'Add issues'}).map(([name,title])=>data.permissions[name]&&<button className={name==='raise'||name==='reply'?'accent':'secondary'} type="button" key={name} onClick={()=>{setAction(name==='add_issues'?'issues':name);setMessage('');key.current=null;}}>{title}</button>)}</div>
      {action&&<form className="stage-move-form" onSubmit={submit}>{action==='raise'&&<label>Target stage<select value={target} onChange={e=>setTarget(e.target.value)}>{['Pre-Ops','Credit','Post-Ops'].filter(value=>stages.indexOf(value)<=stages.indexOf(current)).map(value=><option key={value}>{value}</option>)}</select></label>}<label>{action==='raise'||action==='issues'?'Reason / issues (one per line)':action==='reply'?'Reply / changes completed':'Cancellation reason'}<textarea required minLength={3} maxLength={2000} value={message} onChange={e=>setMessage(e.target.value)}/></label><div className="button-row"><button className="accent" disabled={busy}>Submit</button><button type="button" className="secondary" disabled={busy} onClick={()=>setAction('')}>Close</button></div></form>}
      <details><summary>Stage history ({data.history.length})</summary><ol className="stage-move-history">{[...data.history].reverse().map(item=><li key={item.id}><strong>{label(item.to_stage)} · {item.to_sub_stage||item.to_status}</strong><small>{item.remarks||'Workflow updated'} · Verified by {item.actor_name} · {stamp(item.created_at)}</small></li>)}</ol></details>
      <details><summary>Query / reply history ({data.events.length})</summary><ol className="stage-move-history">{[...data.events].reverse().map(item=><li key={item.id}><strong>{item.action.replaceAll('_',' ')} · {item.actor_name}</strong><small>{item.message} · {stamp(item.created_at)}</small></li>)}</ol>{data.moves.map(move=><div key={move.id}><strong>{move.source_stage} → {move.target_stage} · {move.status}</strong><ul>{move.issues.map(issue=><li key={issue}>{issue}</li>)}</ul>{move.reply&&<p>Reply: {move.reply}</p>}</div>)}</details>
    </>}
   </section>
   </dialog>}
  </>;
}
