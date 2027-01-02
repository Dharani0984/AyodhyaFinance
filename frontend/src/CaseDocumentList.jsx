import React from 'react';
import {Eye,FileText} from 'lucide-react';
import CaseInfoPopup from './CaseInfoPopup.jsx';
import {formatDateTime} from './formatters.js';

export function EvidencePreview({file,url}){
  const isImage=file.mime_type?.startsWith('image/')||/\.(png|jpe?g|webp)$/i.test(file.file_name||'');
  const isPdf=file.mime_type==='application/pdf'||/\.pdf$/i.test(file.file_name||'');
  return <CaseInfoPopup label={`Preview ${file.file_name}`} title={file.file_name} triggerClassName="supporting-document-preview" dialogClassName="case-document-preview-dialog" triggerContent={<Eye size={16} aria-hidden="true"/>}>
    <div className="case-document-preview-frame">{isImage?<img src={url} alt={file.file_name}/>:isPdf?<iframe title={`Preview ${file.file_name}`} src={url}/>:<p>Preview unavailable for this file type.</p>}</div>
    <a href={url} target="_blank" rel="noopener noreferrer">Open document</a>
  </CaseInfoPopup>;
}
export default function CaseDocumentList({files,urlFor,partyLabel,full=false,onReview,busy}){
  return <div className="table-scroll case-document-list" role="region" aria-label={full?'Document records':'Supporting document records'} tabIndex={0}><table><thead><tr><th>Document</th>{full&&<><th>Stage / step</th><th>Category / party</th><th>Size</th></>}<th>Status</th><th>Uploaded on</th>{onReview&&<th>Review</th>}<th>View</th></tr></thead><tbody>
    {files.map(file=><tr key={file.id}><td><span className="supporting-document-name"><FileText size={15} aria-hidden="true"/><span title={file.file_name}>{file.file_name}</span></span></td>{full&&<><td>{file.stage} · {file.sub_stage}</td><td>{file.category?.replaceAll('_',' ')}<small>{partyLabel?.(file)}</small></td><td>{file.size_bytes==null?'—':Math.ceil(file.size_bytes/1024)+' KB'}</td></>}<td><span className={`enterprise-document-status ${file.review_status==='VERIFIED'?'complete':file.review_status==='REJECTED'?'rejected':'pending'}`}>{file.review_status||'Pending'}</span>{full&&file.review_remarks&&<small>{file.review_remarks}</small>}</td><td>{formatDateTime(file.uploaded_at)}</td>{onReview&&<td>{file.review_status==='PENDING'&&<div className="button-row"><button type="button" disabled={busy} onClick={()=>onReview(file.id,'VERIFIED')}>Verify</button><button type="button" disabled={busy} onClick={()=>onReview(file.id,'REJECTED')}>Reject</button></div>}</td>}<td><EvidencePreview file={file} url={urlFor(file)}/></td></tr>)}
    {!files.length&&<tr><td colSpan={4+(full?3:0)+(onReview?1:0)}>No documents uploaded.</td></tr>}
  </tbody></table></div>;
}
