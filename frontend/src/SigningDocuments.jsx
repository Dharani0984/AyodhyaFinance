import React,{useState} from 'react';
import {Eye,FileText} from 'lucide-react';
import CaseInfoPopup from './CaseInfoPopup.jsx';
import {formatDateTime} from './formatters.js';

export function signingStatus({original,signed,accepted=false,simulated=false,outdated=false,notApplicable=false,reviewed=false}){
  if(notApplicable)return {tone:'neutral',label:'Not applicable'};
  if(outdated&&original)return {tone:'pending',label:'Outdated'};
  if(simulated&&signed)return {tone:'neutral',label:'Test only'};
  if(accepted&&signed)return {tone:'complete',label:'Completed'};
  if(signed)return {tone:'progress',label:'In progress',detail:'Signed copy uploaded'};
  if(original)return {tone:'progress',label:'In progress',detail:reviewed?'Awaiting signature':'Awaiting review'};
  return {tone:'pending',label:'Pending'};
}

export function SigningStatus({status}){
  return <><span className={'signing-status '+status.tone}>{status.label}</span>{status.detail&&<small>{status.detail}</small>}</>;
}

function SigningPdfDetails({label,original,signed,acceptance,urlFor}){
  const [selected,setSelected]=useState(original?'original':'signed');
  const variants=[...(original?[{key:'original',label:'Original PDF',doc:original}]:[]),...(signed?[{key:'signed',label:acceptance?.simulated?'Test-only PDF':'Signed PDF',doc:signed}]:[])];
  const active=variants.find(item=>item.key===selected)||variants[0];
  const authenticatedSignerKeys=acceptance?.verified_signers||[];
  const roles=original?.signer_roles||[];
  const attestation=signed?.uploader_attestation;
  return <>
    <div className="signing-preview-tools">
      {variants.map(item=><button type="button" key={item.key} className={active?.key===item.key?'accent':'secondary'} aria-pressed={active?.key===item.key} onClick={()=>setSelected(item.key)}>{item.label}</button>)}
      {active&&<a href={urlFor(active.doc)} target="_blank" rel="noopener noreferrer">Open PDF in new tab</a>}
    </div>
    {signed&&<section className="signing-preview-evidence" aria-label="Signing information">
      <h3>Signing information</h3>
      {acceptance?.simulated&&<p>Test-only execution; not a legally signed document.</p>}
      <dl className="case-info-details">
        <div><dt>Signing date</dt><dd>{signed.signed_at?formatDateTime(signed.signed_at):'Not recorded'}</dd></div>
        {acceptance?.accepted_at&&<div><dt>Customer acceptance</dt><dd>{formatDateTime(acceptance.accepted_at)}</dd></div>}
        {acceptance?.verified_at&&<div><dt>Verified on</dt><dd>{formatDateTime(acceptance.verified_at)}</dd></div>}
        {acceptance?.verified_by!=null&&<div><dt>Verified by</dt><dd>Employee {acceptance.verified_by}</dd></div>}
        {attestation?.at&&<div><dt>Upload attested on</dt><dd>{formatDateTime(attestation.at)}</dd></div>}
        {attestation?.actor_id!=null&&<div><dt>Upload attested by</dt><dd>Employee {attestation.actor_id}</dd></div>}
      </dl>
      <div className="table-scroll"><table><thead><tr><th>Signer</th><th>Verification</th></tr></thead><tbody>
        {roles.map(role=>{const person=original.signers?.find(item=>item.key===role);return <tr key={role}><td>{person?.name||role.replaceAll('_',' ')}{person?.name&&<small>{person.role||role}</small>}</td><td>{!acceptance?.simulated&&authenticatedSignerKeys.includes(original.id+':'+role)?'Verified by officer':!acceptance?.simulated&&attestation?.all_required_signatures_and_stamp_verified?'Upload attested by officer':'Individual status not recorded'}</td></tr>;})}
        {!roles.length&&<tr><td colSpan={2}>Signer information not recorded.</td></tr>}
      </tbody></table></div>
    </section>}
    {active&&<div className="case-document-preview-frame signing-pdf-frame"><iframe title={active.label+' – '+label} src={urlFor(active.doc)}/></div>}
  </>;
}

export function SigningPreview({label,original,signed,acceptance,urlFor}){
  if(!original?.id&&!signed?.id)return <span aria-label="PDF not available">—</span>;
  return <CaseInfoPopup label={'Preview '+label} title={label} triggerClassName="supporting-document-preview" dialogClassName="case-document-preview-dialog" triggerContent={<Eye size={16} aria-hidden="true"/>}>
    <SigningPdfDetails label={label} original={original} signed={signed} acceptance={acceptance} urlFor={urlFor}/>
  </CaseInfoPopup>;
}

export function SigningDocumentsPopup({children}){
  return <CaseInfoPopup label="Documents" title="Loan documents & signing · Documents" icon={FileText} dialogClassName="case-wide-dialog signing-documents-dialog">{children}</CaseInfoPopup>;
}

export function ReadOnlySigningDocuments({rows,acceptance,urlFor,historicalDocs=[]}){
  return <SigningDocumentsPopup>
    <div className="table-scroll case-document-list signing-document-list" tabIndex={0} aria-label="Loan document records"><table><thead><tr><th>Document</th><th>Signing status</th><th>Signed on</th><th>View</th></tr></thead><tbody>
      {rows.map(row=><tr key={row.key}><td><span className="supporting-document-name"><FileText size={15} aria-hidden="true"/><span>{row.label}</span></span>{row.description&&<small>{row.description}</small>}</td><td><SigningStatus status={row.status}/></td><td>{row.signed?.signed_at?formatDateTime(row.signed.signed_at):'—'}</td><td><SigningPreview {...row} acceptance={acceptance} urlFor={urlFor}/></td></tr>)}
      {!rows.length&&<tr><td colSpan={4}>No loan documents available.</td></tr>}
    </tbody></table></div>
    {historicalDocs.length>0&&<details><summary>Earlier / alternate-language sanction PDFs ({historicalDocs.length})</summary>{historicalDocs.map(doc=><div className="signing-history-row" key={doc.id}><span>{doc.file_name||doc.title}</span><SigningPreview label={doc.title||doc.file_name} original={doc} urlFor={urlFor}/></div>)}</details>}
  </SigningDocumentsPopup>;
}
