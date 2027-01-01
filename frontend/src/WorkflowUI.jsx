import React, {createContext, useCallback, useContext, useEffect, useId, useRef, useState} from 'react';
import './workflow-ui.css';

import {subscribeApiFeedback} from './apiClient';
import {safeMessage} from './apiError';
import TechnicalErrorDetails from './TechnicalErrorDetails';

const Feedback = createContext(()=>{});
export const useToast = () => useContext(Feedback);

function Toast({item, dismiss}) {
  useEffect(()=>{
    if(item.type==='error')return;
    const timer=setTimeout(()=>dismiss(item.id),5000);
    return ()=>clearTimeout(timer);
  },[item,dismiss]);
  return <div className={'feedback-item '+item.type} role={item.type==='error'?'alert':'status'}>
    <strong>{item.label?item.label+' failed':item.type}</strong><div className="feedback-copy"><span>{item.text}</span>
      {item.referenceId&&<small>Reference: {item.referenceId}</small>}</div>
    <button type="button" aria-label="Dismiss message" onClick={()=>dismiss(item.id)}>×</button>
  </div>;
}

function BlockingAlert({item,onClose}) {
  const ref=useRef(null),id=useId();
  useEffect(()=>{
    const dialog=ref.current,previous=document.activeElement;
    if(dialog.showModal)dialog.showModal();else dialog.setAttribute('open','');
    dialog.querySelector('button')?.focus();
    return ()=>{dialog.close?.();if(previous?.isConnected)previous.focus();};
  },[]);
  return <dialog ref={ref} className="workflow-confirm feedback-modal" role="alertdialog" aria-labelledby={id}
    aria-describedby={id+'-message'} onCancel={event=>{event.preventDefault();onClose();}}>
    <h2 id={id}>{item.label?item.label+' failed':'Unable to complete action'}</h2>
    <p id={id+'-message'}>{item.text}</p>
    <p className="feedback-reference">Reference: {item.referenceId}</p>
    <TechnicalErrorDetails failure={item.failure}/>
    <footer><button type="button" className="accent" onClick={onClose}>Close alert</button></footer>
  </dialog>;
}

// Attach fallback field errors only to matching, named controls in the initiating form.
// Existing React field errors still render normally, and input changes clear these hints.
function attachFieldErrors(form,fields) {
  if(!form?.isConnected)return;
  for(const [name,message] of Object.entries(fields||{})){
    const input=Array.from(form.elements).find(control=>control.name===name);
    if(!input||!input.isConnected||input.getAttribute('aria-invalid')==='true')continue;
    const id='api-field-'+(globalThis.crypto?.randomUUID?.()||Math.random().toString(16).slice(2));
    const hint=document.createElement('small');hint.id=id;hint.className='field-error';hint.textContent=safeMessage(message);
    const old=input.getAttribute('aria-describedby');
    input.setAttribute('aria-invalid','true');input.setAttribute('aria-describedby',[old,id].filter(Boolean).join(' '));
    input.after(hint);
    const clear=()=>{hint.remove();input.removeAttribute('aria-invalid');if(old)input.setAttribute('aria-describedby',old);else input.removeAttribute('aria-describedby');input.removeEventListener('input',clear);input.removeEventListener('change',clear);};
    input.addEventListener('input',clear);input.addEventListener('change',clear);
  }
}

export function FeedbackProvider({children}) {
  const [items,setItems]=useState([]),[blocking,setBlocking]=useState([]);
  const sequence=useRef(0);
  const dismiss=useCallback(id=>setItems(list=>list.filter(item=>item.id!==id)),[]);
  const add=useCallback(event=>{
    if(!event.text)return;
    const item={...event,text:safeMessage(event.text),id:++sequence.current,created:Date.now()};
    setItems(list=>{
      const existing=list.find(entry=>entry.type===item.type&&entry.text===item.text&&(!item.referenceId||entry.referenceId===item.referenceId));
      if(existing&&item.type==='error')return list; // keep errors until explicitly closed
      const retained=list.filter(entry=>entry.type!==item.type||entry.text!==item.text||(item.referenceId&&entry.referenceId!==item.referenceId));
      if(item.type==='success'&&!item.api){
        const index=retained.findLastIndex(entry=>entry.type==='success'&&entry.api&&item.created-entry.created<3000);
        if(index>=0)retained.splice(index,1);
      }
      return [...retained,item];
    });
    if(item.blocking)setBlocking(list=>[...list,item]);
    if(item.fields)attachFieldErrors(item.form,item.fields);
  },[]);
  useEffect(()=>subscribeApiFeedback(event=>add({...event,api:true})),[add]);
  useEffect(()=>{
    const invalid=()=>add({type:'warning',text:'Check the highlighted required or invalid fields.'});
    document.addEventListener('invalid',invalid,true);
    return ()=>document.removeEventListener('invalid',invalid,true);
  },[add]);
  const notify=useCallback((type,text)=>add({type,text}),[add]);
  return <Feedback.Provider value={notify}>{children}
    <div className="feedback-stack" aria-live="polite" aria-relevant="additions">
      {items.map(item=><Toast key={item.id} item={item} dismiss={dismiss}/>)}
    </div>
    {blocking.length>0&&<BlockingAlert key={blocking[0].id} item={blocking[0]} onClose={()=>setBlocking(list=>list.slice(1))}/>}
  </Feedback.Provider>;
}

export function ConfirmAction({title,children,onCancel,onConfirm,action}) {
  const ref=useRef(null);
  const id=useId();
  useEffect(()=>{
    const dialog=ref.current,previous=document.activeElement;
    if(dialog.showModal)dialog.showModal();
    else dialog.setAttribute("open","");
    dialog.querySelector("button")?.focus();
    return ()=>{dialog.close?.();if(previous?.isConnected)previous.focus();};
  },[]);
  return <dialog className="workflow-confirm" ref={ref} aria-labelledby={id} onCancel={event=>{event.preventDefault();onCancel();}}>
    <h2 id={id}>{title}</h2><p>{children}</p>
    <footer><button type="button" onClick={onCancel}>Cancel</button>
      <button type="button" className="danger" onClick={onConfirm}>{action}</button></footer>
  </dialog>;
}

export function StepLayout({children, ...props}) {
  return <section {...props} className={'workflow-step-panel '+(props.className||'')}>{children}</section>;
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

// Keep business predicates explicit: explanations never enable or disable
// the action independently of its original disabled value.
export function GuardedAction({disabled,reason,children,...props}) {
  const id=useId();
  const explanation=disabled&&reason;
  const description=[props['aria-describedby'],explanation?id:null].filter(Boolean).join(' ')||undefined;
  return <><button {...props} disabled={disabled} aria-describedby={description}>{children}</button>
    {explanation&&<small id={id} className="workflow-reason action-block-reason">{reason}</small>}</>;
}

// A presentation-only reminder of the server-reported workflow position.
// Inspecting another step never changes the current workflow or its access rules.
export function CurrentWorkflowPosition({stage,step,viewedStage,viewedStep,actions}) {
  if(!stage && !step)return null;
  const different=(a,b)=>Boolean(a&&b&&String(a).toLowerCase()!==String(b).toLowerCase());
  const inspecting=different(stage,viewedStage)||different(step,viewedStep);
  return <section className="workflow-position" aria-label="Current workflow position">
    <div className="workflow-position-current">
      <span className="workflow-position-label">Current workflow step</span>
      <strong>{[stage,step].filter(Boolean).join(' · ')}</strong>
    </div>
    {inspecting&&<div className="workflow-position-inspected">
      <span className="workflow-position-label">Viewing</span>
      <strong>{[viewedStage||stage,viewedStep].filter(Boolean).join(' · ')}</strong>
    </div>}
    {actions&&<div className="workflow-position-actions">{actions}</div>}
  </section>;
}
