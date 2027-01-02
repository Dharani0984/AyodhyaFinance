import React,{useEffect,useId,useRef} from 'react';
import {X} from 'lucide-react';

// Opening case details is an overlay action, never a workflow-tab transition.
export default function CaseOverlayDialog({children,onClose,busy=false,title,closeLabel,className=""}){
  const dialog=useRef(null),id=useId();
  useEffect(()=>{
    const element=dialog.current,opener=document.activeElement;
    if(element.showModal)element.showModal();else element.setAttribute('open','');
    element.querySelector('button')?.focus();
    return ()=>{element.close?.();if(opener?.isConnected)opener.focus();};
  },[]);
  return <dialog ref={dialog} className={`workflow-confirm case-info-dialog ${className}`} aria-labelledby={id} onCancel={event=>{if(event.target!==event.currentTarget)return;event.preventDefault();event.stopPropagation();if(!busy)onClose();}}>
    <header className="case-info-dialog-header"><h2 id={id}>{title}</h2><button type="button" className="secondary case-info-close" aria-label={closeLabel} disabled={busy} onClick={onClose}><X size={18} aria-hidden="true"/></button></header>
    <div className="case-info-dialog-body">{children}</div>
  </dialog>;
}
