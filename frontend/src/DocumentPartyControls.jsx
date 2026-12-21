import React from 'react';
import {normalizeApplicationParties} from './applicationNominee';

export function documentPartyOptions(payload) {
  const parties=normalizeApplicationParties(payload||{}).filter(party=>['CO_APPLICANT','GUARANTOR'].includes(party.party_type));
  return [{value:'BORROWER',label:'Borrower'},...parties
    .filter(party=>parties.filter(p=>p.party_id===party.party_id).length===1)
    .map(party=>({value:'party:'+party.party_id,label:`${party.party_type==='GUARANTOR'?'Guarantor':'Co-applicant'} · ${party.full_name}`}))];
}

export function evidenceForParty(document,filter) {
  return filter==='ALL'||(filter==='UNASSIGNED'?!document.party_reference:document.party_reference===filter);
}

export function evidencePartyLabel(reference,options) {
  return reference?(options.find(party=>party.value===reference)?.label||'Former or unknown case party'):'Case-level or unassigned';
}

export function DocumentPartySelect({options,disabled,defaultValue=''}) {
  return <label>Document party<select name="party_reference" disabled={disabled} defaultValue={defaultValue}><option value="">Case-level document</option>{options.map(item=><option key={item.value} value={item.value}>{item.label}</option>)}</select></label>;
}

export function DocumentPartyFilter({options,value,onChange}) {
  return <label className="document-filter">Filter by party<select value={value} onChange={e=>onChange(e.target.value)}>
    <option value="ALL">All parties</option><option value="UNASSIGNED">Case-level or unassigned</option>
    {options.map(item=><option key={item.value} value={item.value}>{item.label}</option>)}
  </select></label>;
}
