import React from 'react';

export default function ApplicationDocumentChecklist({requirements, onChoose, locked}) {
  if (!Array.isArray(requirements) || !requirements.length) return <section className="application-document-checklist" aria-label="Document checklist">
    <h3>Document checklist</h3>
    <p className="document-checklist-count" role="status">No document checklist is available. Ask the product administrator to check the approved product configuration.</p>
  </section>;
  const mandatory = requirements.filter(item=>item.mandatory);
  const missing = mandatory.filter(item=>!item.uploaded);
  const optional = requirements.filter(item=>!item.mandatory);
  function rows(items) {
    return items.map(item=>{
      const uploadReady=Boolean(item.upload_code&&item.allowed_formats?.length&&Number(item.max_size_mb)>0);
      const status=item.uploaded?'Uploaded':item.review_status==='REJECTED'?'Rejected — upload again':'Not uploaded';
      const review=item.review_status==='VERIFIED'?'Verified':item.review_status==='PENDING'?'Pending Pre-Ops verification':item.review_status==='REJECTED'?'Rejected':'—';
      return <tr key={item.code}><td>{item.label}<small>{item.allowed_formats?.join(', ')}{item.max_size_mb?' · max '+item.max_size_mb+' MB':''}</small></td>
        <td><span className={item.uploaded?'tab-complete':'tab-pending'}>{status}</span></td><td>{review}</td>
        <td>{!uploadReady?<small>{item.configuration_reason||"Upload format or size limit needs configuration"}</small>:!item.uploaded?<button type="button" disabled={locked} onClick={()=>onChoose(item.upload_code)}>Select document</button>:null}{locked&&!item.uploaded&&uploadReady&&<small>Upload unavailable while the case is read-only or saving.</small>}</td></tr>;
    });
  }
  return <section className="application-document-checklist" aria-label="Document checklist">
    <h3>Mandatory documents checklist</h3>
    <p role="status">{mandatory.length-missing.length} of {mandatory.length} mandatory documents uploaded{missing.length?' · '+missing.length+' missing':''}</p>
    {mandatory.length>0&&<progress aria-label="Mandatory documents uploaded" value={mandatory.length-missing.length} max={mandatory.length}/>}
    {missing.length>0&&<p className="tab-pending">Missing: {missing.map(item=>item.label).join(', ')}</p>}
    {mandatory.length===0&&<p>No mandatory documents are listed in the current approved readiness rules.</p>}
    {mandatory.length>0&&<div className="table-scroll"><table><thead><tr><th>Document</th><th>Upload status</th><th>Review status</th><th>Action</th></tr></thead><tbody>{rows(mandatory)}</tbody></table></div>}
    {optional.length>0&&<><h3>Optional documents</h3><div className="table-scroll"><table><thead><tr><th>Document</th><th>Upload status</th><th>Review status</th><th>Action</th></tr></thead><tbody>{rows(optional)}</tbody></table></div></>}
    <small>Pre-Ops reviews uploaded documents after Sales Submission. Pending review does not mean the file is missing.</small>
  </section>;
}
