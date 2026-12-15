import React, {useEffect, useMemo, useState} from 'react';

const DONE = new Set(['VERIFIED', 'OVERRIDDEN', 'ACCEPTED', 'CLEARED', 'PASS']);

/** Shared case verification pattern. Domain screens own persistence and validation. */
export default function VerificationChecklist({title, checks, renderContent, onSave, onComplete, anchorId,
  consent, readOnly = false, readOnlyReason = '', completionLabel = 'Complete step', completionReady = true,
  completionReason = '', onGoToPending, choices = ['Verified', 'Mismatch', 'Cannot verify'],
  summaryLabel, readiness}) {
  const [activeId, setActiveId] = useState('');
  const [choice, setChoice] = useState('');
  const [remarks, setRemarks] = useState('');
  const [saving, setSaving] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const normalized = useMemo(() => checks || [], [checks]);
  const checksDone = normalized.length > 0 && normalized.every(item => DONE.has(String(item.status || '').toUpperCase()));
  const readinessAllowsCompletion = readiness === undefined || Boolean(readiness && !readiness.error && readiness.ready);
  const allDone = checksDone && readinessAllowsCompletion;
  const doneCount = normalized.filter(item => DONE.has(String(item.status || '').toUpperCase())).length;
  const current = normalized.find(item => item.id === activeId) || normalized.find(item => !DONE.has(String(item.status || '').toUpperCase())) || normalized[0];
  const saveDisabledReason = readOnly ? readOnlyReason || 'This verification is read-only.'
    : consent?.required && !consent?.recorded ? 'Record consent first.'
      : saving ? 'Saving this verification…'
        : !choice ? 'Choose a result before saving.'
          : ['Mismatch', 'Cannot verify', 'Reject'].includes(choice) && remarks.trim().length < 5
            ? 'Enter at least 5 characters of remarks for this result.' : '';

  useEffect(() => {
    if (!current) return;
    if (!activeId || !normalized.some(item => item.id === activeId)) setActiveId(current.id);
  }, [activeId, current, normalized]);

  useEffect(() => {
    if (allDone) setExpanded(false);
  }, [allDone]);

  useEffect(() => {
    setChoice(''); setRemarks('');
  }, [current?.id]);

  const chooseTab = id => { setActiveId(id); setExpanded(true); };
  const goToItem = item => {
    const targetCheck = normalized.find(check => check.field === item.field);
    if (targetCheck) chooseTab(targetCheck.id);
    setTimeout(() => { const target = document.getElementById(item.field); target?.focus(); target?.scrollIntoView({behavior:'smooth',block:'center'}); }, 0);
    onGoToPending?.(item);
  };
  const save = async () => {
    if (!current || readOnly || (consent?.required && !consent?.recorded)) return;
    if (['Mismatch', 'Cannot verify', 'Reject'].includes(choice) && !remarks.trim()) return;
    setSaving(true);
    try {
      const saved = await onSave?.(current, choice, remarks.trim());
      if (saved === false || saved == null) return;
      const next = normalized.find(item => item.id !== current.id && !DONE.has(String(item.status || '').toUpperCase()));
      if (next) { setActiveId(next.id); setExpanded(true); }
    } finally { setSaving(false); }
  };
  const statusLabel = item => item.status_label || ({VERIFIED:'Verified',OVERRIDDEN:'Override',MISMATCH:'Mismatch',FAILED:'Cannot verify',REJECTED:'Rejected',ACCEPTED:'Verified',PASS:'Verified'})[String(item.status || '').toUpperCase()] || (item.id === current?.id ? 'Current' : 'Pending');
  const iconFor = item => ({VERIFIED:'✓',OVERRIDDEN:'↗',MISMATCH:'!',FAILED:'×',REJECTED:'×',ACCEPTED:'✓',PASS:'✓'})[String(item.status || '').toUpperCase()] || (item.id === current?.id ? '●' : '○');
  const verified = normalized.filter(item => ['VERIFIED','ACCEPTED','PASS'].includes(String(item.status || '').toUpperCase())).length;
  const overrides = normalized.filter(item => String(item.status || '').toUpperCase() === 'OVERRIDDEN').length;
  const summary = summaryLabel || `${title} checks done (${doneCount} of ${normalized.length}) - Verified ${verified}, Overrides ${overrides}`;

  return <section id={anchorId} tabIndex={-1} className="panel verification-checklist" aria-label={`${title} verification checklist`}>
    <header className="verification-checklist-header">
      <div><span className="eyebrow">{title.toUpperCase()}</span><h3>{title}</h3></div>
      <span className="status-pill">{readiness?.error ? 'Unavailable' : readiness===null ? 'Checking…' : allDone ? `Done - ${doneCount} of ${normalized.length}` : `In progress - ${doneCount} of ${normalized.length} done`}</span>
    </header>
    {consent && <div className={`verification-consent ${consent.recorded ? 'is-recorded' : 'is-missing'}`}>
      {consent.recorded ? <span>Consent taken on {consent.date || 'recorded date unavailable'}{consent.by ? ` by ${consent.by}` : ''}</span> : <><span>{consent.message || 'Customer consent is required before verification.'}</span>{consent.action}</>}
    </div>}
    {consent?.required && !consent.recorded && <p className="muted-copy">Record consent first. KYC verification fields and actions remain disabled until then.</p>}
    {readiness?.error && <p className="field-error" role="alert">Readiness is unavailable. Actions are disabled. {readiness.error}</p>}
    {readiness?.items?.length > 0 && <ul className="verification-readiness-list">{readiness.items.map(item=><li key={item.rule_code} className={item.done?'readiness-done':'readiness-missing'}><span>{item.done?'Done':'Missing'} · {item.label}</span>{!item.done&&<button type="button" className="text-button" onClick={()=>goToItem(item)}>Go to</button>}</li>)}</ul>}
    {allDone && !expanded ? <div className="verification-done-line"><strong>{summary}</strong><button type="button" className="text-button" onClick={() => { setExpanded(true); setActiveId(normalized[0]?.id || ''); }}>View details</button></div> : <>
      <div className="verification-tabs" role="tablist" aria-label={`${title} checks`}>
        {normalized.map(item => <button key={item.id} id={`${title.replaceAll(' ','-')}-${item.id}-tab`} type="button" role="tab" aria-selected={current?.id === item.id} aria-controls={item.field || `${title.replaceAll(' ','-')}-check-panel`} className={current?.id === item.id ? 'is-current' : ''} onClick={() => chooseTab(item.id)}>
          <span className={`verification-status-icon status-${String(item.status || 'pending').toLowerCase()}`} aria-hidden="true">{iconFor(item)}</span>{item.label}<small>{statusLabel(item)}</small>
        </button>)}
      </div>
      {current && <div id={current.field || `${title.replaceAll(' ','-')}-check-panel`} role="tabpanel" aria-labelledby={`${title.replaceAll(' ','-')}-${current.id}-tab`} className="verification-check-panel">
        {renderContent?.(current, {readOnly: readOnly || Boolean(consent?.required && !consent?.recorded), choice, remarks})}
        <fieldset className="verification-choice" disabled={readOnly || Boolean(consent?.required && !consent?.recorded)}>
          <legend>Result</legend><div>{choices.map(value => <button type="button" key={value} aria-pressed={choice === value} className={choice === value ? 'is-selected' : ''} onClick={() => setChoice(value)}>{value}</button>)}</div>
        </fieldset>
        <label className="verification-remarks">Remarks{['Mismatch','Cannot verify','Reject'].includes(choice) && <span> required</span>}<textarea value={remarks} maxLength={500} required={['Mismatch','Cannot verify','Reject'].includes(choice)} disabled={readOnly || Boolean(consent?.required && !consent?.recorded)} onChange={event => setRemarks(event.target.value)} placeholder="Add remarks" /></label>
        <div className="verification-actions"><button type="button" className="accent" disabled={readOnly || saving || !choice || (['Mismatch','Cannot verify','Reject'].includes(choice) && remarks.trim().length < 5) || Boolean(consent?.required && !consent?.recorded)} onClick={save}>Save and go to next check</button>
          {allDone && <button type="button" className="text-button" onClick={() => setExpanded(false)}>Close details</button>}
        </div>
        {saveDisabledReason && <p className="muted-copy" role="status">{saveDisabledReason}</p>}
      </div>}
    </>}
    {!readOnly && allDone && onComplete && <div className="verification-complete-row"><span>{completionReady ? 'All checks are complete.' : completionReason || `${normalized.length - doneCount} checks pending.`}</span><button type="button" className="accent" disabled={!completionReady||Boolean(readiness?.error)} onClick={onComplete}>{completionLabel}</button></div>}
    {!readOnly && !allDone && completionReason && <button type="button" className="verification-pending-link" onClick={() => { const pending = normalized.find(item => !DONE.has(String(item.status || '').toUpperCase())); if (pending) chooseTab(pending.id); onGoToPending?.(pending); }}>{completionReason}</button>}
    {readOnly && allDone && !expanded && <p className="muted-copy" role="status">{readOnlyReason || 'This is a read-only verification history.'}</p>}
  </section>;
}
