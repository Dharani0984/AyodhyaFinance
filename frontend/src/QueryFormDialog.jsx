import React,{useEffect,useId,useRef,useState} from 'react';
import {MessageSquarePlus,MessageSquareReply,X} from 'lucide-react';

// The caller retains its existing validation, payload and authorization.
// A false return keeps the draft open; only a confirmed save closes it.
export default function QueryFormDialog({children,onSubmit,busy=false,label='Raise query',title=label,submitLabel=label,reply=false,errorText=''}){
  const [open,setOpen]=useState(false),[saving,setSaving]=useState(false),[failure,setFailure]=useState('');
  const trigger=useRef(null),dialog=useRef(null),inFlight=useRef(false),id=useId();
  const locked=busy||saving;
  useEffect(()=>{
    if(!open||!dialog.current)return;
    const element=dialog.current,button=trigger.current;
    if(element.showModal)element.showModal();else element.setAttribute('open','');
    element.querySelector('input:not([type=hidden]), select, textarea')?.focus();
    return ()=>{element.close?.();if(button?.isConnected)button.focus();};
  },[open]);
  function close(){if(!locked&&!inFlight.current){setOpen(false);setFailure('');}}
  async function save(event){
    event.preventDefault();
    if(locked||inFlight.current)return;
    inFlight.current=true;setSaving(true);setFailure('');
    try{
      if(await onSubmit(event)===true)setOpen(false);
      else setFailure('Could not save the query. Review the details and retry.');
    }catch(error){setFailure(error.message||'Could not save the query. Please retry.');}
    finally{inFlight.current=false;setSaving(false);}
  }
  const Icon=reply?MessageSquareReply:MessageSquarePlus;
  return <>
    <button ref={trigger} type="button" className={reply?'secondary query-dialog-trigger':'accent query-dialog-trigger'} disabled={busy} aria-haspopup="dialog" onClick={()=>{setFailure('');setOpen(true);}}><Icon size={16} aria-hidden="true"/>{label}</button>
    {open&&<dialog ref={dialog} className="workflow-confirm case-info-dialog query-form-dialog" aria-labelledby={id} onCancel={event=>{event.preventDefault();event.stopPropagation();close();}}>
      <header className="case-info-dialog-header"><h2 id={id}>{title}</h2><button type="button" className="secondary case-info-close" aria-label="Close query form" disabled={locked} onClick={close}><X size={18} aria-hidden="true"/></button></header>
      <form className="query-dialog-form" onSubmit={save}>
        {failure&&<p className="error-banner" role="alert">{errorText||failure}</p>}
        <fieldset className="query-dialog-fields" disabled={locked}>{children}</fieldset>
        <footer className="query-dialog-footer"><button type="button" className="secondary" onClick={close} disabled={locked}>Cancel</button><button type="submit" className="accent" disabled={locked}>{saving?'Saving…':submitLabel}</button></footer>
      </form>
    </dialog>}
  </>;
}
