import React, {useEffect, useState} from 'react';

export default function DeveloperTools({request, session}) {
  const [controls,setControls]=useState(null); const [error,setError]=useState(''); const [saving,setSaving]=useState('');
  const isSuperAdmin=(session?.role_codes||[]).includes('SUPER_ADMIN');
  useEffect(()=>{let active=true;if(!isSuperAdmin)return;request('/integration/mock-control').then(value=>{if(active)setControls(value);}).catch(failure=>{if(active)setError(failure.message);});return()=>{active=false;};},[request,isSuperAdmin]);
  if(!isSuperAdmin||controls?.available===false)return null;
  const update=async(provider,outcome)=>{setSaving(provider);setError('');try{await request(`/integration/mock-control/${provider}`,{outcome},'PUT');const value=await request('/integration/mock-control');setControls(value);}catch(failure){setError(failure.message);}finally{setSaving('');}};
  return <section className="developer-tools-page">
    <div className="page-heading"><div><span className="eyebrow">SETTINGS · DEVELOPER TOOLS</span><h1>Developer tools</h1><p>Testing only · mock provider outcomes for non-production verification.</p></div><span className="status-pill">Testing only</span></div>
    {error&&<p className="alert" role="alert">{error}</p>}
    {!controls&&<section className="panel"><p>Loading test provider configuration…</p></section>}
    {controls?.available&&<section className="panel entry developer-mock-controls"><h2>Mock control</h2><p>Changing outcomes affects MOCK providers only. Production provider outcomes cannot be edited.</p>
      {Object.entries(controls.providers||{}).map(([provider,info])=><label key={provider}>{provider.replaceAll('_',' ')} · {info.configuration.mode}
        <select disabled={saving===provider||info.configuration.mode!=='MOCK'} value={info.outcome} onChange={event=>update(provider,event.target.value)}>{info.outcomes.map(outcome=><option key={outcome} value={outcome}>{outcome}</option>)}</select>
        {info.configuration.mode==='PROD'&&<small>Unavailable for PROD provider mode.</small>}
      </label>)}
    </section>}
  </section>;
}
