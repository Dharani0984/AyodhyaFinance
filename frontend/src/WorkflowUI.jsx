import React, {createContext, useCallback, useContext, useEffect, useId, useRef, useState} from 'react';
import './workflow-ui.css';

const Feedback = createContext(()=>{});
export const useToast = () => useContext(Feedback);

function Toast({item, dismiss}) {
  useEffect(()=>{
    const timer=setTimeout(()=>dismiss(item.id), item.type==='error'?8000:5000);
    return ()=>clearTimeout(timer);
  },[item,dismiss]);
  return <div className={'feedback-item '+item.type} role={item.type==='error'?'alert':'status'}>
    <strong>{item.type}</strong><span>{item.text}</span>
    <button type="button" aria-label="Dismiss message" onClick={()=>dismiss(item.id)}>×</button>
  </div>;
}

export function FeedbackProvider({children}) {
  const [items,setItems]=useState([]);
  const sequence=useRef(0);
  const dismiss=useCallback(id=>setItems(list=>list.filter(item=>item.id!==id)),[]);
  const notify=useCallback((type,message)=>{
    if(!message)return;
    const text=typeof message==='string'&&!/^\s*[{[]/.test(message)?message:'The request could not be completed. Please retry.';
    const item={type,text,id:++sequence.current};
    setItems(list=>[...list.filter(entry=>entry.type!==type||entry.text!==text),item]);
  },[]);
  return <Feedback.Provider value={notify}>{children}
    <div className="feedback-stack" aria-live="polite" aria-relevant="additions">
      {items.map(item=><Toast key={item.id} item={item} dismiss={dismiss}/>)}
    </div>
  </Feedback.Provider>;
}

export function ConfirmAction({title,children,onCancel,onConfirm,action}) {
  const ref=useRef(null);
  const id=useId();
  useEffect(()=>{
    const dialog=ref.current;
    if(dialog.showModal)dialog.showModal();
    else dialog.setAttribute("open","");
    return ()=>dialog.close?.();
  },[]);
  return <dialog className="workflow-confirm" ref={ref} aria-labelledby={id} onCancel={onCancel}>
    <h2 id={id}>{title}</h2><p>{children}</p>
    <footer><button type="button" onClick={onCancel}>Cancel</button>
      <button type="button" className="danger" onClick={onConfirm}>{action}</button></footer>
  </dialog>;
}

export function StepLayout({children, ...props}) {
  return <section {...props} className={'workflow-step '+(props.className||'')}>{children}</section>;
}
export function StatusChip({done,children}) {
  return <span className={'status-pill'+(done?' is-done':'')}>{children}</span>;
}
export function PartyCard({title,children}) {
  return <fieldset className="application-party-card"><legend>{title}</legend>{children}</fieldset>;
}
export function ReadinessLine({readiness,onGoTo}) {
  if (readiness?.error) return <p className="field-error" role="alert">Readiness is unavailable. Actions are disabled. {readiness.error}</p>;
  if (!readiness?.items?.length) return null;
  return <ul className="verification-readiness-list">{readiness.items.map(item=>
    <li key={item.rule_code||item.field} className={item.done?'readiness-done':'readiness-missing'}>
      <span>{item.done?'Done':'Missing'} · {item.label}</span>
      {!item.done&&<button type="button" className="text-button" onClick={()=>onGoTo(item)}>Go to</button>}
    </li>)}</ul>;
}
export function LoadState({pending,error,onRetry,empty}) {
  if (pending) return <div className="workflow-skeleton" role="status" aria-busy="true">Loading…</div>;
  return <div className="panel workflow-retry" role={error?'alert':'status'}>
    {error||empty} <button type="button" onClick={onRetry}>Retry</button>
  </div>;
}
export function FieldError({message}) {
  return message?<small className="field-error" role="alert">{message}</small>:null;
}

export function ExplainedAction({reason,children,...props}) {
  const id=useId();
  return <><button {...props} disabled={Boolean(reason)} aria-describedby={reason?id:undefined}>{children}</button>
    {reason&&<small role="status" id={id} className="workflow-reason">{reason}</small>}</>;
}
