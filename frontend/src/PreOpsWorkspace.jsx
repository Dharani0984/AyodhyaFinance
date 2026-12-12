import React, { useCallback, useEffect, useMemo, useState } from 'react';

const PREOPS_STEPS = ['Document Scrutiny', 'KYC Verification', 'Screening (dedupe, bureau, CERSAI)', 'Query Clearance'];

export default function PreOpsWorkspace({ request, base, number, branch, detail, step, session, onUpdated }) {
  const [readiness, setReadiness] = useState(null);
  const [state, setState] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [queries, setQueries] = useState([]);
  const [reasons, setReasons] = useState([]);
  const [overrideReasons, setOverrideReasons] = useState([]);
  const [duplicateReasons, setDuplicateReasons] = useState([]);
  const [overrideDraft, setOverrideDraft] = useState({ check: 'pan', reason_code: '', reason: '' });
  const [rejectionCodes, setRejectionCodes] = useState({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [previewId, setPreviewId] = useState(null);
  const [previewZoom, setPreviewZoom] = useState(1);
  const [previewRotation, setPreviewRotation] = useState(0);
  const [aadhaarMethod, setAadhaarMethod] = useState('OTP');
  const [mockControls, setMockControls] = useState(null);
  const ops = (session?.roles || session?.role_codes || []).some(role => ['PREOPS', 'ADMIN', 'SUPER_ADMIN'].includes(typeof role === 'string' ? role : role.code));
  const admin = (session?.roles || session?.role_codes || []).some(role => ['ADMIN', 'SUPER_ADMIN'].includes(typeof role === 'string' ? role : role.code));
  const endpoint = `${base}/cases/${encodeURIComponent(number)}/preops`;
  const isCurrent = detail?.stage === 'Pre-Ops' && detail?.sub_stage === step;

  const refresh = useCallback(async () => {
    setReadiness(null);
    const load = (label, path, migrationHint = '') => request(path).catch(failure => {
      const hint = String(failure.message).includes('HTTP 500') ? migrationHint : '';
      throw new Error(`${label}: ${failure.message}${hint ? ` · ${hint}` : ''}`);
    });
    try {
      const [ready, current, docs, qs, reasonResponse, kycReasonResponse, duplicateReasonResponse] = await Promise.all([
        load('Pre-Ops readiness', `${endpoint}/readiness?step=${encodeURIComponent(step)}`, 'Check that LOS migration 0033_preops_workspaces is applied.'),
        load('Pre-Ops case state', `${endpoint}/state`, 'Check that LOS migration 0033_preops_workspaces is applied.'),
        request(`${base}/cases/${encodeURIComponent(number)}/documents`),
        request(`${base}/cases/${encodeURIComponent(number)}/queries`),
        request(`${endpoint}/reason-codes/DOCUMENT_REJECTION`).catch(() => []),
        request(`${endpoint}/reason-codes/KYC_OVERRIDE`).catch(() => []),
        request(`${endpoint}/reason-codes/DUPLICATE_OVERRIDE`).catch(() => []),
      ]);
      setReadiness(ready); setState(current); setDocuments(docs || []); setQueries(qs || []);
      setReasons(Array.isArray(reasonResponse) ? reasonResponse : reasonResponse?.items || []);
      setOverrideReasons(Array.isArray(kycReasonResponse) ? kycReasonResponse : []);
      setDuplicateReasons(Array.isArray(duplicateReasonResponse) ? duplicateReasonResponse : []);
      setError(ready?.error || '');
    } catch (failure) { setReadiness({ items: [], ready: false, error: failure.message }); setError(failure.message); }
  }, [request, endpoint, base, number, step]);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (!admin) return;
    request('/integration/mock-control').then(setMockControls).catch(() => setMockControls(null));
  }, [request, admin]);
  const action = async (url, payload, method) => {
    setBusy(true); setError(''); setMessage('');
    try { const result = await request(url, payload, method); setMessage(result?.status || 'Saved'); await refresh(); await onUpdated?.(); return result; }
    catch (failure) { setError(failure.message); return null; }
    finally { setBusy(false); }
  };
  const missing = readiness?.items?.filter(item => !item.done) || [];
  const accepted = useMemo(() => new Set(documents.filter(item => item.review_status === 'VERIFIED').map(item => item.category)), [documents]);
  const mandatory = detail?.document_checklist || detail?.configuration?.document_checklist || [];
  const preview = documents.find(item => String(item.id) === String(previewId));
  const goTo = item => {
    const target = document.getElementById(item.field);
    target?.focus(); target?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };
  const complete = async () => {
    const slug = step === 'Document Scrutiny' ? 'document-scrutiny' : step === 'KYC Verification' ? 'kyc-verification' : step === 'Query Clearance' ? 'query-clearance' : 'screening-dedupe-bureau-cersai';
    await action(`${endpoint}/${slug}/complete`, { remarks: `${step} completed` });
  };
  const setConsent = async event => {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    await action(`${endpoint}/kyc/consent`, { consented: true, purpose: String(form.get('purpose')), consent_mode: String(form.get('mode')), source: 'CUSTOMER' });
  };
  const kyc = async (kind, form) => {
    const values = Object.fromEntries(new FormData(form));
    if (kind === 'pan') values.pan = values.pan.toUpperCase();
    await action(`${endpoint}/kyc/${kind === 'bank_account' ? 'bank-account' : kind}`, values);
  };
  const reviewDoc = async (doc, status) => {
    let reason_code, remarks;
    if (status === 'REJECTED') {
      reason_code = rejectionCodes[doc.id];
      if (!reason_code) { setError('Choose an active rejection reason code from Masters.'); return; }
      remarks = window.prompt('Explain why this document is rejected or needs re-upload');
      if (!remarks) return;
    }
    await action(`${base}/cases/${encodeURIComponent(number)}/documents/${doc.id}`, { review_status: status, reason_code, remarks }, 'PATCH');
  };
  const raiseQuery = async event => {
    event.preventDefault(); const form = event.currentTarget; const values = Object.fromEntries(new FormData(form));
    const due_at = values.due_at ? new Date(values.due_at).toISOString() : null;
    const result = await action(`${base}/cases/${encodeURIComponent(number)}/queries`, { ...values, due_at, linked_field: values.linked_field || null, linked_document_id: values.linked_document_id ? Number(values.linked_document_id) : null });
    if (result) form.reset();
  };

  return <div className="preops-workspace">
    <section className="panel preops-readiness" aria-label={`${step} readiness`}>
      <div className="section-title"><div><span className="eyebrow">PRE-OPS · READINESS</span><h2>{step}</h2></div><span className="status-pill">{!readiness ? 'Checking…' : readiness.error ? 'Unavailable' : `${readiness.complete} / ${readiness.required} complete`}</span></div>
      {readiness?.error && <p className="field-error" role="alert">Readiness unavailable. Actions are disabled. {readiness.error}</p>}
      <ul>{(readiness?.items || []).map(item => <li key={item.rule_code} className={item.done ? 'readiness-done' : 'readiness-missing'}><span>{item.done ? 'Done' : 'Missing'} · {item.label}</span>{!item.done && <button type="button" className="text-button" onClick={() => goTo(item)}>Go to</button>}</li>)}</ul>
      {error && <p className="field-error" role="alert">{error}</p>}{message && <p role="status">{message}</p>}
      {isCurrent && <button className="accent" type="button" disabled={busy || !readiness?.ready || Boolean(readiness?.error)} onClick={complete}>{step === 'Query Clearance' ? 'Clear queries and send to Credit' : `Complete ${step}`}</button>}
    </section>

    {step === 'Document Scrutiny' && <section className="panel entry">
      <div className="section-title"><div><span className="eyebrow">DOCUMENT REVIEW · OPS</span><h3>Required document checklist</h3></div><span>{accepted.size} accepted</span></div>
      {!mandatory.length && <p className="field-error">Document master has no required document checklist for this product. Configure it before completing scrutiny.</p>}
      <div id="preops-documents-ready" tabIndex={-1} className="preops-documents-layout"><div className="preops-doc-list">
        {(mandatory.length ? mandatory : documents.map(item => ({ code: item.category, label: item.category, mandatory: true }))).map(item => {
          const code = item.document_code || item.code || item.category; const matching = documents.filter(doc => doc.category === code && doc.stage === 'Application');
          return <article className="preops-document" key={code}><strong>{item.label || code}{item.mandatory && ' · Required'}</strong><span>{matching.at(-1)?.review_status || 'Not uploaded'}</span>{matching.map(doc => <div key={doc.id} className="preops-document-row"><button type="button" onClick={() => setPreviewId(doc.id)}>{doc.file_name}</button><span>{doc.review_status}</span>{doc.review_status !== 'VERIFIED' && <><button type="button" disabled={busy || !ops} onClick={() => reviewDoc(doc, 'VERIFIED')}>Accept</button>{reasons.length>0&&<select aria-label={`Rejection reason for ${doc.category}`} value={rejectionCodes[doc.id]||''} onChange={event=>setRejectionCodes({...rejectionCodes,[doc.id]:event.target.value})}><option value="">Choose reason</option>{reasons.map(reason=><option key={reason.code} value={reason.code}>{reason.text} · {reason.code}</option>)}</select>}<button type="button" disabled={busy || !ops || !reasons.length} onClick={() => reviewDoc(doc, 'REJECTED')}>Reject / Request re-upload</button></>}</div>)}</article>;
        })}
      </div><div className="preops-preview">{preview ? <><div className="preops-preview-tools"><strong>{preview.file_name}</strong><div><button type="button" onClick={()=>setPreviewZoom(value=>Math.max(.5,value-.25))} aria-label="Zoom out">−</button><span>{Math.round(previewZoom*100)}%</span><button type="button" onClick={()=>setPreviewZoom(value=>Math.min(2.5,value+.25))} aria-label="Zoom in">+</button><button type="button" onClick={()=>setPreviewRotation(value=>(value+90)%360)} aria-label="Rotate preview">Rotate</button><a href={`/api${base}/cases/${encodeURIComponent(number)}/documents/${preview.id}/download`} target="_blank" rel="noreferrer">Open full screen</a></div></div><div className="preops-preview-stage">{preview.mime_type?.startsWith('image/') ? <img style={{transform:`scale(${previewZoom}) rotate(${previewRotation}deg)`}} src={`/api${base}/cases/${encodeURIComponent(number)}/documents/${preview.id}/download`} alt={preview.file_name} /> : <iframe style={{transform:`scale(${previewZoom}) rotate(${previewRotation}deg)`}} title={preview.file_name} src={`/api${base}/cases/${encodeURIComponent(number)}/documents/${preview.id}/download`} />}</div></> : <p>Select a document to preview.</p>}</div></div>
    </section>}

    {step === 'KYC Verification' && <section className="panel entry">
      <div className="section-title"><div><span className="eyebrow">CUSTOMER CONSENT REQUIRED</span><h3>KYC verification</h3></div><span>{state?.kyc_consent?.consented_at ? 'Consent recorded' : 'Consent missing'}</span></div>
      {!state?.kyc_consent?.consented_at && <form id="preops-kyc-run" className="form-grid preops-consent-form" onSubmit={setConsent}><label className="field-wide">Purpose<input name="purpose" minLength="3" required defaultValue="Identity and bank account verification for loan application" /></label><label>Consent mode<select name="mode"><option>IN_PERSON</option><option>OTP</option><option>DIGITAL</option></select></label><label className="preops-consent-check"><input id="preops-kyc-consent" type="checkbox" required /> Customer consent captured</label><button className="accent">Record consent</button></form>}
      {state?.kyc_consent?.consented_at && <div id="preops-kyc-run" tabIndex={-1} className="preops-check-grid">
        <form id="preops-pan" onSubmit={event => {event.preventDefault();kyc('pan', event.currentTarget);}}><h4>PAN verification</h4><label>PAN<input name="pan" required pattern="[A-Za-z]{5}[0-9]{4}[A-Za-z]" defaultValue={detail.product_fields?.pan_number || ''}/></label><label>Name<input name="name" required defaultValue={detail.customer_name || ''}/></label><label>Date of birth<input name="date_of_birth" required placeholder="DD-MM-YYYY" /></label><button disabled={busy || !ops}>Verify PAN</button><Status result={state?.kyc_results?.pan}/></form>
        <form id="preops-aadhaar" onSubmit={event => {event.preventDefault();kyc('aadhaar', event.currentTarget);}}><h4>Aadhaar eKYC / offline</h4><label>Aadhaar last 4 digits<input name="aadhaar_last_four" inputMode="numeric" minLength="4" maxLength="4" pattern="[0-9]{4}" required/></label><label>Method<select name="method" value={aadhaarMethod} onChange={event=>setAadhaarMethod(event.target.value)}><option>OTP</option><option>OFFLINE</option></select></label>{aadhaarMethod==='OFFLINE'&&<label>Verified Aadhaar document<select name="offline_document_id" required defaultValue=""><option value="">Choose verified Aadhaar upload</option>{documents.filter(doc=>['aadhaar','aadhar','aadhaar_card','aadhar_card'].includes(String(doc.category).toLowerCase())&&doc.review_status==='VERIFIED').map(doc=><option key={doc.id} value={doc.id}>{doc.file_name}</option>)}</select></label>}{aadhaarMethod==='OFFLINE'&&!documents.some(doc=>['aadhaar','aadhar','aadhaar_card','aadhar_card'].includes(String(doc.category).toLowerCase())&&doc.review_status==='VERIFIED')&&<p className="field-error">Upload and verify an Aadhaar document in Documents Upload before offline KYC.</p>}<button disabled={busy || !ops}>Verify Aadhaar</button><Status result={state?.kyc_results?.aadhaar}/></form>
        <form id="preops-address" onSubmit={event => {event.preventDefault();kyc('address', event.currentTarget);}}><h4>Address match</h4><label>Address on proof<textarea name="document_address" minLength="5" required /></label><button disabled={busy || !ops}>Compare address</button><Status result={state?.kyc_results?.address}/></form>
        <form id="preops-bank" onSubmit={event => {event.preventDefault();kyc('bank_account', event.currentTarget);}}><h4>Bank account penny drop</h4><label>Beneficiary name<input name="beneficiary_name" required defaultValue={detail.customer_name || ''}/></label><label>Bank name<input name="bank_name" required/></label><label>Account last 4 digits<input name="account_last_four" pattern="[0-9]{4}" maxLength="4" required/></label><button disabled={busy || !ops}>Verify bank account</button><Status result={state?.kyc_results?.bank_account}/></form>
      </div>}
      {state?.kyc_consent?.consented_at && <form className="form-grid preops-override" onSubmit={async event=>{event.preventDefault();await action(`${endpoint}/kyc/override`, overrideDraft);}}><strong>Manual override · reason required and audited</strong><label>Check<select value={overrideDraft.check} onChange={event=>setOverrideDraft({...overrideDraft,check:event.target.value})}>{['pan','aadhaar','address','bank_account'].map(value=><option key={value}>{value}</option>)}</select></label><label>Reason code<select required value={overrideDraft.reason_code} onChange={event=>setOverrideDraft({...overrideDraft,reason_code:event.target.value})}><option value="">Choose active reason</option>{overrideReasons.map(reason=><option key={reason.code}>{reason.code}</option>)}</select></label><label>Reason<textarea required minLength="5" value={overrideDraft.reason} onChange={event=>setOverrideDraft({...overrideDraft,reason:event.target.value})}/></label><button disabled={busy||!ops||!overrideReasons.length}>Record audited override</button></form>}
    </section>}

    {step === 'Screening (dedupe, bureau, CERSAI)' && <Screening request={request} endpoint={endpoint} base={base} number={number} detail={detail} state={state} action={action} busy={busy} ops={ops} />}

    {step === 'Query Clearance' && <section className="panel entry"><div className="section-title"><div><span className="eyebrow">QUERY LIFECYCLE</span><h3>Raise and clear queries</h3></div></div>
      {ops && <form className="form-grid" onSubmit={raiseQuery}><label>Subject<input id="query-subject" name="subject" required minLength="2" /></label><label>Assigned role<select name="assigned_role"><option>SM</option><option>BM</option></select></label><label>Linked field<input name="linked_field" placeholder="e.g. field-employer_name" /></label><label>Linked document<select name="linked_document_id"><option value="">No linked document</option>{documents.map(doc => <option key={doc.id} value={doc.id}>{doc.category} · {doc.file_name}</option>)}</select></label><label>Due date<input name="due_at" type="datetime-local" required /></label><label className="field-wide">Query details<textarea name="query_text" required minLength="2" /></label><button className="accent" disabled={busy}>Raise query</button></form>}
      <div className="table-scroll"><table><thead><tr><th>Subject</th><th>Linked item</th><th>Assignee</th><th>Due</th><th>Status</th><th>Response</th><th>Ops action</th></tr></thead><tbody>{queries.map(query => <tr key={query.id}><td>{query.subject}</td><td>{query.linked_field || query.linked_document_id || '—'}</td><td>{query.assigned_role}</td><td>{query.due_at || '—'}</td><td>{query.status}</td><td>{query.response_text || '—'}</td><td>{query.status === 'RESPONDED' && ops && <button type="button" onClick={() => action(`${base}/cases/${encodeURIComponent(number)}/queries/${query.id}/clear`, {}, 'POST')}>Clear</button>}{['RESPONDED', 'CLEARED'].includes(query.status) && ops && <button type="button" onClick={() => action(`${base}/cases/${encodeURIComponent(number)}/queries/${query.id}/reopen`, {}, 'POST')}>Reopen</button>}</td></tr>)}</tbody></table></div>
    </section>}

    {admin && <MockControl request={request} controls={mockControls} onUpdated={() => request('/integration/mock-control').then(setMockControls)}/>}
    {admin && <NegativeListControl request={request}/>}
  </div>;
}

function Status({ result }) { return <p className={`preops-result result-${String(result?.status || 'pending').toLowerCase()}`}>{result?.status || 'Not run'}{result?.name_match_score != null ? ` · Name match ${result.name_match_score}%` : ''}{result?.aadhaar_last_four ? ` · ${result.aadhaar_last_four}` : ''}{result?.reason_code ? ` · ${result.reason_code}` : ''}</p>; }

function Screening({ request, endpoint, base, number, detail, state, action, busy, ops }) {
  const [dedupe, setDedupe] = useState(null);
  const [override, setOverride] = useState({ code: '', reason: '' });
  const [duplicateReasons, setDuplicateReasons] = useState([]);
  const [outcome, setOutcome] = useState('');
  useEffect(() => { request(`${endpoint}/screening/dedupe`).then(setDedupe).catch(() => setDedupe(null)); }, [request, endpoint]);
  useEffect(() => { request(`${endpoint}/reason-codes/DUPLICATE_OVERRIDE`).then(setDuplicateReasons).catch(() => setDuplicateReasons([])); }, [request, endpoint]);
  const result = state?.screening?.bureau;
  return <section className="panel entry"><div className="section-title"><div><span className="eyebrow">SCREENING · DEDUPE · BUREAU</span><h3>Screening outcome</h3></div><span>{result?.policy_decision || 'Not run'}</span></div>
    {!dedupe && <p>Checking dedupe…</p>}{dedupe?.checked && <div><h4>Dedupe re-check · {dedupe.matches.length ? 'Potential matches found' : 'No matching case'}</h4>{dedupe.matches.map(item => <p key={item.id}>{item.application_number} · {item.stage} · {item.status} · {item.mobile_masked}</p>)}{dedupe.matches.length > 0 && <div className="form-grid"><label>Override reason code<select value={override.code} onChange={event => setOverride({ ...override, code: event.target.value })}><option value="">Choose active reason</option>{duplicateReasons.map(reason=><option key={reason.code}>{reason.code} · {reason.text}</option>)}</select></label><label>Override reason<input value={override.reason} onChange={event => setOverride({ ...override, reason: event.target.value })} /></label></div>}</div>}
    <div className="preops-result-cards"><article><h4>Negative list</h4><p>{state?.screening?.negative_list_checked ? (state.screening.negative_list_match ? 'MATCH FOUND' : 'Clear') : 'Not run'}</p></article><article><h4>Credit bureau</h4><p>{result ? `${result.policy_decision} · Score ${result.score ?? '—'} · Policy ${result.policy_version}` : 'Not run'}</p>{result && <p>Active loans: {result.active_loans?.length || 0} · Enquiries: {result.enquiries?.length || 0} · Written off: {result.written_off ? 'Yes' : 'No'} · Settled: {result.settled ? 'Yes' : 'No'}</p>}</article><article><h4>CERSAI</h4><p>{state?.screening?.cersai_enabled ? state.screening.cersai_status : 'Disabled by product configuration'}</p></article></div>
    {ops && <div className="form-actions"><label>Bureau MOCK outcome<select value={outcome} onChange={event => setOutcome(event.target.value)}><option value="">Use Admin mock control</option>{['pass', 'refer', 'fail', 'mismatch', 'failure', 'timeout', 'retry'].map(value => <option key={value}>{value}</option>)}</select></label><button id="preops-screening-run" className="accent" disabled={busy || !dedupe?.checked || (dedupe?.matches?.length && (!override.code || !override.reason))} onClick={() => action(`${endpoint}/screening/run`, { duplicate_override_reason_code: override.code || null, duplicate_override_reason: override.reason || null, outcome: outcome || null })}>Run screening</button></div>}
    {result?.raw_response_encrypted && <p>Encrypted raw bureau response is stored. <button type="button" onClick={async () => {const value = await request(`${endpoint}/screening/bureau-raw`); window.alert(JSON.stringify(value, null, 2));}}>View raw response (authorized)</button></p>}
  </section>;
}

function MockControl({ request, controls, onUpdated }) { return <details className="panel entry preops-mock-control"><summary><strong>Admin · Mock control</strong></summary><p>Provider calls remain in MOCK mode until provider documentation and secrets are configured.</p>{controls && Object.entries(controls).map(([provider, info]) => <label key={provider}>{provider} · {info.configuration.mode}<select value={info.outcome} onChange={async event => {await request(`/integration/mock-control/${provider}`, { outcome: event.target.value }, 'PUT'); await onUpdated();}}>{info.outcomes.map(value => <option key={value}>{value}</option>)}</select></label>)}</details>; }

function NegativeListControl({ request }) {
  const [items, setItems] = useState([]); const [error, setError] = useState(''); const [notice, setNotice] = useState('');
  const load = useCallback(() => request('/integration/negative-list').then(value => setItems(value.items || [])).catch(failure => {
    const hint = String(failure.message).includes('HTTP 500') ? ' · Check INTEGRATION_ADAPTER_DATABASE_URL and apply integration_adapter migration 0001.' : '';
    setError(`Negative list: ${failure.message}${hint}`);
  }), [request]);
  useEffect(() => { load(); }, [load]);
  const add = async event => { event.preventDefault(); const form=event.currentTarget; const values=Object.fromEntries(new FormData(form)); setError(''); try { await request('/integration/negative-list', values); setNotice('Added to the negative list.'); form.reset(); await load(); } catch (failure) { setError(failure.message); } };
  const upload = async event => { const file=event.target.files?.[0]; if(!file)return; const form=new FormData(); form.append('file',file); setError(''); try {const response=await fetch('/api/integration/negative-list/bulk',{method:'POST',credentials:'include',body:form});const data=await response.json();if(!response.ok)throw new Error(data.detail||'CSV upload failed');setNotice(`${data.created} entries uploaded.`);await load();}catch(failure){setError(failure.message);}finally{event.target.value='';} };
  return <details className="panel entry preops-negative-list"><summary><span><span className="eyebrow">ADMIN · SCREENING MASTER</span><strong>Negative list</strong></span><small>{items.length} active</small></summary>
    <form className="form-grid preops-negative-list-form" onSubmit={add}><label>Match type<select name="match_type"><option>PAN</option><option>MOBILE</option></select></label><label>Value<input name="value" required minLength="10" maxLength="24" autoComplete="off"/></label><label>Reason<input name="reason" required minLength="3" maxLength="500"/></label><button className="accent">Add entry</button></form>
    <label className="preops-negative-upload">Bulk upload CSV (match_type,value,reason)<input type="file" accept=".csv,text/csv" onChange={upload}/></label>
    {error&&<p className="field-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    <div className="table-scroll"><table><thead><tr><th>Type</th><th>Masked value</th><th>Reason</th><th>Created</th><th>Action</th></tr></thead><tbody>{items.map(item=><tr key={item.id}><td>{item.match_type}</td><td>{item.value_masked}</td><td>{item.reason}</td><td>{item.created_at}</td><td><button type="button" onClick={async()=>{try{await request(`/integration/negative-list/${item.id}`,undefined,'DELETE');await load();}catch(failure){setError(failure.message);}}}>Remove</button></td></tr>)}</tbody></table></div>
  </details>;
}
