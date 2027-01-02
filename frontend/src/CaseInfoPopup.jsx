import React,{useEffect,useId,useRef,useState} from 'react';
import {X} from 'lucide-react';

// Read-only detail dialogs keep operational screens compact without
// losing server-reported financial, assignment or timing information.
export default function CaseInfoPopup({label,title=label,icon:Icon,children,triggerContent,triggerClassName="",triggerDescription,dialogClassName=""}){
  const [open,setOpen]=useState(false);
  const trigger=useRef(null),dialog=useRef(null),id=useId();
  useEffect(()=>{
    if(!open||!dialog.current)return;
    const element=dialog.current;
    if(element.showModal)element.showModal();else element.setAttribute('open','');
    element.querySelector('button')?.focus();
    return ()=>{element.close?.();if(trigger.current?.isConnected)trigger.current.focus();};
  },[open]);
  return <>
    <button ref={trigger} type="button" className={`secondary case-info-trigger ${triggerClassName}`} aria-label={triggerContent?label:undefined} aria-describedby={triggerDescription} aria-expanded={open} aria-haspopup="dialog" onClick={()=>setOpen(true)}>{triggerContent||<>{Icon&&<Icon size={15} aria-hidden="true"/>}{label}</>}</button>
    {open&&<dialog ref={dialog} className={`workflow-confirm case-info-dialog ${dialogClassName}`} aria-labelledby={id} onCancel={event=>{if(event.target!==event.currentTarget)return;event.preventDefault();event.stopPropagation();setOpen(false);}}>
      <header className="case-info-dialog-header"><h2 id={id}>{title}</h2><button type="button" className="secondary case-info-close" aria-label="Close details" onClick={()=>setOpen(false)}><X size={18} aria-hidden="true"/></button></header>
      <div className="case-info-dialog-body">{children}</div>
    </dialog>}
  </>;
}
