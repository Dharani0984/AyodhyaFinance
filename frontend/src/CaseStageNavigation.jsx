import {ExplainedAction, FieldError} from './WorkflowUI.jsx';
import React, {useEffect, useId, useMemo, useRef, useState} from 'react';
import {AlertCircle, Check, ChevronLeft, ChevronRight, Circle, History, LockKeyhole, RotateCcw} from 'lucide-react';
import AccordionSidebar from './AccordionSidebar.jsx';

const statusLabel = item => item.status === 'completed' ? 'Completed' : item.status === 'locked' ? 'Locked' : item.status === 'query' ? 'Query raised' : item.status === 'rework' ? 'Needs verification' : 'In progress';
const safeRead = (key, fallback) => { try { const value = localStorage.getItem(key); return value == null ? fallback : value === 'true'; } catch { return fallback; } };

export function stageNavigationDefaultCollapsed(width = typeof window === 'undefined' ? 1920 : window.innerWidth) { return width <= 1440; }
export function activeLabelContrast() { const rgb = [49,95,232].map(value => { const channel=value/255; return channel<=0.04045?channel/12.92:((channel+0.055)/1.055)**2.4; }); return 1.05/(0.2126*rgb[0]+0.7152*rgb[1]+0.0722*rgb[2]+0.05); }

// The native modal top layer is independent of the scrollable workspace and
// sidebar, so a return form cannot be hidden behind the collapsed navigation.
function ReturnCaseDialog({children, onCancel, busy, triggerRef}) {
  const ref=useRef(null), titleId=useId();
  useEffect(()=>{
    const dialog=ref.current;
    if(dialog.showModal)dialog.showModal();else dialog.setAttribute('open','');
    dialog.querySelector('select')?.focus();
    return ()=>{dialog.close?.();if(triggerRef.current?.isConnected)triggerRef.current.querySelector('button')?.focus();};
  },[triggerRef]);
  return <dialog ref={ref} className="workflow-confirm case-return-dialog" aria-labelledby={titleId}
    onCancel={event=>{event.preventDefault();if(!busy)onCancel();}}>
    <h2 id={titleId}>Return to an earlier step</h2>
    {children}
  </dialog>;
}

export default function CaseStageNavigation({items = [], activeId, permissions = [], employeeKey = 'guest', horizontal = false, position, actions, canReturn = false, onReturn, onOpenCorrection, canRequestCorrection = false}) {
  const storageKey = `ayodhya-case-stage-panel:${employeeKey}`;
  const [collapsed, setCollapsed] = useState(() => safeRead(storageKey, horizontal || stageNavigationDefaultCollapsed()));
  const [narrowViewport, setNarrowViewport] = useState(() => typeof window !== 'undefined' && window.innerWidth <= 1024);
  const [flyoutId, setFlyoutId] = useState(null);
  const [showReturnForm, setShowReturnForm] = useState(false);
  const [returnReason, setReturnReason] = useState('');
  const [returnTarget, setReturnTarget] = useState('');
  const [returnBusy, setReturnBusy] = useState(false);
  const [returnError, setReturnError] = useState('');
  const nodeRefs = useRef([]);
  const rootRef = useRef(null);
  const returnTriggerRef = useRef(null);
  const visible = useMemo(() => items.filter(item => item.id !== 'application-history'), [items]);
  const currentIndex = Math.max(0, visible.findIndex(item => item.status === 'current'));
  const activeStage = visible.find(item => item.status === 'current');
  const activeStep = activeStage?.children?.find(step => step.active);
  const activeStepIndex = activeStage?.children?.findIndex(step => step.active) ?? -1;
  const returnTargets = visible.flatMap((stage, stageIndex) => {
    if (stageIndex > currentIndex) return [];
    const steps = stage.children || [];
    const eligibleSteps = stageIndex < currentIndex ? steps : steps.slice(0, Math.max(0, activeStepIndex));
    return eligibleSteps.map(step => ({stage: stage.label, step: step.label,
      value: JSON.stringify([stage.label, step.label])}));
  });
  const trackerMode = horizontal || collapsed || narrowViewport;
  const historyItem=items.find(item=>item.id==='application-history');
  const modeToggle = () => {setFlyoutId(null);setCollapsed(current => { const next = !current; try { localStorage.setItem(storageKey, String(next)); } catch {} return next; });};

  useEffect(() => {
    const close = event => {
      if (event.key === 'Escape') {
        const opener=rootRef.current?.querySelector('.case-stage-node[aria-expanded="true"]');
        if(opener&&rootRef.current.contains(document.activeElement))opener.focus();
        setFlyoutId(null);
      }
      if (event.type === 'pointerdown' && !rootRef.current?.contains(event.target)) setFlyoutId(null);
    };
    document.addEventListener('keydown', close); document.addEventListener('pointerdown', close);
    return () => { document.removeEventListener('keydown', close); document.removeEventListener('pointerdown', close); };
  }, []);
  useEffect(() => setCollapsed(safeRead(storageKey, horizontal || stageNavigationDefaultCollapsed())), [storageKey,horizontal]);
  useEffect(() => { const resize=()=>setNarrowViewport(window.innerWidth<=1024); window.addEventListener('resize',resize); return()=>window.removeEventListener('resize',resize); }, []);

  useEffect(()=>{setFlyoutId(null);},[narrowViewport]);

  const moveFocus = (index, delta) => {
    const next = (index + delta + visible.length) % visible.length;
    nodeRefs.current[next]?.focus();
  };
  const openStage = item => { if(horizontal && (item.navigationDisabled || item.status==='locked'))return; item.onToggle?.(); if(!horizontal)setFlyoutId(current => current === item.id ? null : item.id); };
  const submitReturn = async event => {
    event.preventDefault();
    if (returnReason.trim().length < 3 || !returnTarget || !onReturn) return;
    setReturnBusy(true); setReturnError('');
    try {
      const [target_stage, target_sub_stage] = JSON.parse(returnTarget);
      await onReturn(returnReason.trim(), {target_stage, target_sub_stage});
      setReturnReason(''); setReturnTarget(''); setShowReturnForm(false);
    }
    catch (error) { setReturnError(error.message || 'The case could not be returned.'); }
    finally { setReturnBusy(false); }
  };

  return <aside ref={rootRef} className={`application-detail-menu case-stage-navigation ${horizontal ? 'enterprise-horizontal' : ''} ${trackerMode ? 'is-tracker' : 'is-expanded'}`} aria-label="Case workflow">
    {!horizontal&&<div className="case-stage-panel-head"><button type="button" className="case-stage-mode-toggle" onClick={modeToggle} aria-label={trackerMode ? 'Expand stage panel' : 'Collapse stage panel'} aria-expanded={!trackerMode} title={trackerMode ? 'Expand stages' : 'Collapse stages'}>{trackerMode ? <ChevronRight size={16}/> : <ChevronLeft size={16}/>}</button></div>}
    {trackerMode ? <nav className="case-stage-tracker" aria-label="Case workflow stages">
      <span className="case-stage-tracker-line" aria-hidden="true" style={{'--progress': `${visible.length ? (currentIndex + 0.5) / visible.length * 100 : 0}%`}}/>
      {visible.map((item, index) => {
        const current = item.status === 'current';
        const status = [statusLabel(item),...(item.queryRaised||item.children?.some(step=>step.status==='Query Raised')?['Query raised']:[]),...(item.children?.some(step=>step.status==='Rework')?['Rework']:[])].join(' · ');
        const activeName = item.children?.find(step => step.active)?.label;
        const stepIndex = item.children?.findIndex(step => step.active) ?? -1;
        const tooltipId = `stage-tooltip-${String(item.id).replace(/[^a-z0-9_-]/gi, '-')}`;
        const queryRaised = item.queryRaised || item.children?.some(step=>step.status==='Query Raised');
        const rework = item.children?.some(step=>step.status==='Rework');
        const Icon = item.status === 'completed' ? Check : item.status === 'locked' ? LockKeyhole : current ? Circle : Circle;
        return <div className={`case-stage-node-wrap stage-tone-${index % 8}`} key={item.id}>
          <button ref={node => { nodeRefs.current[index] = node; }} type="button" className={`case-stage-node ${queryRaised||rework||['query','rework'].includes(item.status)?'is-blocked':''} ${current ? 'is-current' : ''} ${item.status === 'completed' ? 'is-complete' : ''} ${item.status === 'locked' ? 'is-locked' : ''}`} aria-label={`${item.label}. ${status}${current && activeName ? `. Step ${Math.max(1, stepIndex + 1)} of ${item.children.filter(step => !step.id.startsWith('query-')).length} (${activeName})` : ''}`} aria-describedby={tooltipId} aria-current={current ? 'step' : undefined} aria-expanded={horizontal?undefined:flyoutId === item.id} aria-disabled={horizontal&&(item.navigationDisabled||item.status==='locked')?true:undefined} aria-pressed={horizontal?Boolean(item.selected):undefined} title={item.disabledReason} onClick={() => openStage(item)} onKeyDown={event => { if (event.key === 'ArrowDown' || event.key === 'ArrowRight') { event.preventDefault(); moveFocus(index, 1); } else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') { event.preventDefault(); moveFocus(index, -1); } else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openStage(item); } }}>
            <span className="case-stage-marker">{queryRaised || item.status === 'query' ? <AlertCircle size={15}/> : rework || item.status === 'rework' ? <RotateCcw size={15}/> : horizontal && item.status !== 'completed' ? (index+1) : <Icon size={14} fill={current ? 'currentColor' : 'none'}/>}</span>
            <span className="case-stage-narrow-label">{item.label}</span>
          </button>
          <span className="case-stage-tooltip" id={tooltipId} role="tooltip">{item.label} · {status}{item.disabledReason?' · '+item.disabledReason:''}{current && activeName ? ` · Step ${stepIndex + 1} of ${item.children.filter(step => !step.id.startsWith('query-')).length} (${activeName})` : ''}</span>
          {!horizontal && flyoutId === item.id && <div className="case-stage-flyout" role="group" aria-label={`${item.label} steps`}>
            <strong>{item.label} <small>· {status}</small></strong>
            {(item.children || []).map(step => <button type="button" key={step.id} className={`case-stage-flyout-step ${step.active ? 'active' : ''} ${step.locked ? 'locked' : ''}`} aria-current={step.active ? 'step' : undefined} aria-label={step.locked?`${step.label}. ${step.disabledReason||'Complete the required earlier steps before opening this step.'}`:undefined} title={step.locked?step.disabledReason||'Complete the required earlier steps before opening this step.':undefined} disabled={step.locked} onClick={() => { if(step.onSelect?.()===false)return; setFlyoutId(null);nodeRefs.current[index]?.focus(); }}><span>{step.status === 'Completed' ? <Check size={13}/> : step.locked ? <LockKeyhole size={13}/> : step.status === 'Rework' ? <RotateCcw size={13}/> : step.status === 'Query Raised' ? <AlertCircle size={13}/> : <Circle size={13}/>}</span>{step.label}<small>{step.locked?step.disabledReason||'Complete the required earlier steps before opening this step.':step.status||''}</small></button>)}
          </div>}
        </div>;
      })}
    </nav> : <AccordionSidebar items={items} ariaLabel="Case workflow stages" defaultOpenId={visible.find(item => item.status === 'current')?.id} activeId={activeId} permissions={permissions} className="case-workflow-accordion" onToggleCollapsed={modeToggle} collapsed={false}/>}
    <div className={horizontal?"case-stage-utilities":"case-stage-utilities-vertical"}>
    {horizontal&&position&&<div className="case-stage-current-position">{position}</div>}
    {(narrowViewport||horizontal&&trackerMode)&&historyItem&&<button type="button" className="case-stage-history text-button" aria-current={!historyItem.dialog&&historyItem.active?'page':undefined} aria-haspopup={historyItem.dialog?'dialog':undefined} aria-expanded={historyItem.dialog?Boolean(historyItem.active):undefined} onClick={()=>{if(historyItem.onSelect?.()!==false)setFlyoutId(null);}}><History size={15} aria-hidden="true"/>{historyItem.label}</button>}
    {canReturn&&<><div className="case-return-action" ref={returnTriggerRef}>
      <ExplainedAction type="button" className="text-button" reason={!returnTargets.length?'There is no earlier workflow step to return to.':undefined} aria-label="Return to an earlier step" aria-haspopup="dialog" title="Return to an earlier step" onClick={()=>{setReturnError('');setShowReturnForm(true);}}>{trackerMode?<><RotateCcw size={16}/>{horizontal&&<span>Return to earlier step</span>}</>:"Return to an earlier step"}</ExplainedAction>
    </div>
      {showReturnForm&&<ReturnCaseDialog triggerRef={returnTriggerRef} busy={returnBusy} onCancel={()=>setShowReturnForm(false)}>
        <form className="case-return-form" onSubmit={submitReturn}>
          <label>Return case to<select value={returnTarget} required onChange={event=>setReturnTarget(event.target.value)}>
            <option value="">Choose an earlier step</option>
            {returnTargets.map(target=><option key={target.value} value={target.value}>{target.stage} · {target.step}</option>)}
          </select></label>
          <label>Reason for return<textarea value={returnReason} maxLength={500} minLength={3} required onChange={event=>setReturnReason(event.target.value)}/></label>
          <small>Choose a step the case has already passed. Enter a reason of at least 3 characters. Saved data stays available and later steps are marked as needing redo.</small>
          <FieldError message={returnReason.length>0&&returnReason.trim().length<3?'Enter at least 3 characters.':''}/>
          {returnError&&<p className="field-error" role="alert">{returnError}</p>}
          {returnError.includes('Use Request change')&&<div className="entry">
            <small>Open the correction request and select the affected application data section. {canRequestCorrection?'The existing approvals and signatures will be retired through the correction workflow.':'Only the current assigned officer can submit the correction request.'}</small>
            {onOpenCorrection&&<button type="button" className="secondary" onClick={()=>{setShowReturnForm(false);setReturnError('');onOpenCorrection();}}>Open correction request</button>}
          </div>}
          <footer><button type="button" className="secondary" disabled={returnBusy} onClick={()=>setShowReturnForm(false)}>Cancel</button>
          <ExplainedAction type="submit" className="accent" reason={returnBusy?'Returning case…':!returnTarget?'Choose an earlier step.':returnReason.trim().length<3?'A reason is required.':''}>Return case</ExplainedAction></footer>
        </form>
      </ReturnCaseDialog>}
    </>}
    {horizontal&&actions}
    </div>
    <div className="case-stage-compact-summary" aria-live="polite">{activeStage?.label}{activeStep ? ` · ${activeStep.label}` : ''}</div>
  </aside>;
}
