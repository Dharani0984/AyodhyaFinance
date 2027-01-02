import React,{useId} from 'react';
import {AlertCircle,Check,Clock3,Info} from 'lucide-react';
import CaseInfoPopup from './CaseInfoPopup.jsx';

// Presentation only: the workspace supplies its existing live step and timing
// values. Never infer workflow readiness from the indicator's colour.
export default function FloatingStepStatus({step,status,tat,attention=false,critical=false,readOnlyReason,children}){
  const description=useId();
  const code=String(status||'').toLowerCase().replaceAll('_',' ');
  const failed=critical||['rejected','cancelled','declined','lapsed','expired','blocked','rework','needs redo','not ready','failed'].includes(code);
  const complete=!failed&&!attention&&['done','completed','approved','skipped','disbursed'].includes(code);
  const pending=!failed&&!complete&&(attention||['in progress','pending','pending review','ready','query raised','submitted'].includes(code));
  const tone=failed?'critical':complete?'complete':pending?'pending':'neutral';
  const Icon=failed||attention?AlertCircle:complete?Check:pending?Clock3:Info;
  return <CaseInfoPopup label="Step details" title={step+' · Details'} triggerClassName={'floating-step-status tone-'+tone}
    triggerDescription={description} dialogClassName="floating-step-dialog" triggerContent={<>
      <Icon size={21} aria-hidden="true"/>
      <span className="floating-step-preview" id={description}><strong>{step}</strong>{status&&<span>{status}</span>}{tat&&<small>{tat}</small>}{readOnlyReason&&<><strong>Read-only view</strong><small>{readOnlyReason}</small></>}</span>
    </>}>
    {readOnlyReason&&<div role="note" className="floating-step-access"><strong>Read-only view</strong><p>{readOnlyReason}</p></div>}
    {children}
  </CaseInfoPopup>;
}
