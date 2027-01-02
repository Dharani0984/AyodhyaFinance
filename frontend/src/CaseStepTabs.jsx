import React from 'react';
import {Check, LockKeyhole, AlertCircle, MessageSquare} from 'lucide-react';

export default function CaseStepTabs({steps=[], activeLabel, onQuery, queryActive=false, queryCount, raiseQuery}) {
  return <nav className="case-data-tabs case-step-tabs" aria-label="Workflow step tabs">
    {steps.map(step=><button key={step.id} type="button" disabled={step.locked} title={step.disabledReason} aria-pressed={activeLabel===step.label} onClick={step.onSelect}>
      {step.locked?<LockKeyhole size={15} aria-hidden="true"/>:step.status==='Completed'?<Check size={15} className="step-done" aria-hidden="true"/>: ['Rework','Needs Redo','Query Raised'].includes(step.status)?<AlertCircle size={15} aria-hidden="true"/>:null}
      <span>{step.label}</span>
    </button>)}
    <CaseQueryActions onQuery={onQuery} queryActive={queryActive} queryCount={queryCount} raiseQuery={raiseQuery}/>
  </nav>;
}

export function CaseQueryActions({onQuery,queryActive=false,queryCount,raiseQuery,requestChange}){
  return ((onQuery||raiseQuery||requestChange)&&<div className="case-query-actions">
      {onQuery&&<button type="button" className="secondary case-query-tab" aria-label="Query history" aria-haspopup="dialog" aria-expanded={queryActive} onClick={onQuery}><MessageSquare size={16} aria-hidden="true"/>Query history{queryCount>0&&<span className="case-query-count">{queryCount}</span>}</button>}
      {requestChange}{raiseQuery}
    </div>);
}
