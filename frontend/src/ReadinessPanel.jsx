import React from 'react';
import {CheckCircle2, Clock3, ClipboardCheck} from 'lucide-react';
import {applicationReadinessState} from './applicationReadiness';

/** Read-only view of the existing server rule registry. No new eligibility rules. */
export default function ReadinessPanel({result,error='',onNavigate,title='Case Readiness',context,pending=false,action}) {
  const state=applicationReadinessState(result,error);
  const percent=state.required?Math.round(state.completed/state.required*100):null;
  return <section className="enterprise-readiness panel" aria-label="Application readiness">
    {action?<div className="readiness-heading"><h3><ClipboardCheck size={20} aria-hidden="true"/> {title}</h3><div className="readiness-action">{action}</div></div>:<h3><ClipboardCheck size={20} aria-hidden="true"/> {title}</h3>}
    {context&&<p className="enterprise-readiness-context">{context}</p>}
    {pending?<p role="status">Checking readiness…</p>:state.error?<p role="status">Readiness unavailable. {String(state.error)}</p>:<>
      <div className="enterprise-readiness-total"><span>Completion</span><strong>{percent}% <small>({state.completed} of {state.required})</small></strong></div>
      <progress value={state.completed} max={state.required} aria-label="Requirement completion"/>
      <ul>{state.items.map((item,index)=><li key={item.rule_code||index}>
        {item.done===true?<CheckCircle2 size={18} aria-hidden="true"/>:<Clock3 size={18} aria-hidden="true"/>}
        <div><strong>{item.label||item.tab||'Requirement'}</strong>{(item.reason||item.error)&&<small>{item.reason||item.error}</small>}</div>
        <span className={item.done===true?'complete':'pending'}>{item.done===true?'Completed':'Pending'}</span>
        {item.done!==true&&onNavigate&&<button type="button" className="text-button" onClick={()=>onNavigate(item)}>Go to {item.tab||item.label}</button>}
      </li>)}</ul>
    </>}
  </section>;
}
