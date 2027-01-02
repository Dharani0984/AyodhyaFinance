import React, {useEffect, useState} from 'react';
import CaseInfoPopup from './CaseInfoPopup.jsx';

const humanize = key => key.split('.').slice(1).join(' · ').replaceAll('_',' ').replace(/\b\w/g,letter=>letter.toUpperCase());

export default function DocumentFieldCapture({request,applicationId,source,active=true,popup=false}) {
  const [data,setData]=useState(null);const [values,setValues]=useState({});
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [notice,setNotice]=useState('');
  useEffect(()=>{
    if(!applicationId)return undefined;
    let current=true;
    request(`/documents/applications/${applicationId}/template-fields?source=${source}`)
      .then(result=>{if(current){setData(result);setValues(result.values||{});setError('');}})
      .catch(failure=>{if(current)setError(failure.message||'Document fields could not be loaded.');});
    return()=>{current=false;};
  },[request,applicationId,source]);
  if(!applicationId)return null;
  if(!data?.fields?.length)return error?<p className="field-error" role="alert">{error}</p>:null;
  const save=async event=>{
    event.preventDefault();setBusy(true);setError('');setNotice('');
    try {
      const result=await request(`/documents/applications/${applicationId}/template-fields?source=${source}`,
        {values,expected_version:data.version},'PUT');
      setData(current=>({...current,...result,fields:current.fields}));setValues(result.values||{});
      setNotice(`Saved at ${new Date(result.updated_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}`);
    } catch(failure) {setError(failure.message||'Document fields could not be saved.');}
    finally {setBusy(false);}
  };
  const content=<section className="panel document-capture-panel" aria-label={`${source} document fields`}>
    <div className="section-title"><div><span className="eyebrow">CUSTOMER DOCUMENT VALUES</span><h3>Additional document details</h3></div>
      {data.version>0&&<small>Saved version {data.version}{data.updated_at?` · ${new Date(data.updated_at).toLocaleString()}`:''}</small>}</div>
    <p className="muted-copy">These values are collected for approved product documents and are stored with this application.</p>
    {error&&<p className="field-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
    <form className="form-grid" onSubmit={save}>
      {data.fields.map(field=><label key={field.key}>{field.label}<input aria-label={field.label} required={field.required}
        value={values[field.key]??''} disabled={!active||busy} onChange={event=>setValues(current=>({...current,[field.key]:event.target.value}))}/></label>)}
      <div className="button-row field-wide"><button className="accent" disabled={!active||busy}>{busy?'Saving…':'Save document details'}</button>
        {!active&&<small>Document details can be changed only while the application is in this workflow stage.</small>}</div>
    </form>
  </section>;
  return popup?<CaseInfoPopup label="Additional document details" dialogClassName="case-wide-dialog">{content}</CaseInfoPopup>:content;
}
