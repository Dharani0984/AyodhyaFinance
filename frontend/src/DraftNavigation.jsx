import React,{createContext,useContext,useLayoutEffect,useMemo,useRef} from 'react';

// Workspace-local registration: no global mutable state or business writes.
// Forced session expiry is deliberately not intercepted.
const DraftNavigationContext=createContext(null);
export function DraftNavigationProvider({children}){
  const guards=useRef(new Map());
  const value=useMemo(()=>({
    register(key,guard){guards.current.set(key,guard);return ()=>guards.current.delete(key);},
    allowNavigation(onBusy){
      const entries=[...guards.current.values()].map(read=>read());
      if(entries.some(entry=>entry.busy)){onBusy?.();return false;}
      const dirty=entries.filter(entry=>entry.dirty);
      if(dirty.length&&!window.confirm('Discard unsaved changes?'))return false;
      dirty.forEach(entry=>entry.discard?.());
      return true;
    }
  }),[]);
  return <DraftNavigationContext.Provider value={value}>{children}</DraftNavigationContext.Provider>;
}
export function useWorkspaceNavigation(){
  const context=useContext(DraftNavigationContext);
  return onBusy=>context?.allowNavigation(onBusy)??true;
}
export function useRegisterDraftGuard({open,dirty,busy,discard}){
  const context=useContext(DraftNavigationContext),key=useRef(Symbol('draft')),current=useRef(null);
  current.current={dirty,busy,discard};
  useLayoutEffect(()=>{
    if(!context||!open)return;
    return context.register(key.current,()=>current.current);
  },[context,open]);
}
