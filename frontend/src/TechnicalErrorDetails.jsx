import React from 'react';

export default function TechnicalErrorDetails({failure}) {
  if(!failure?.technicalDetails)return null;
  const details=failure.technicalDetails;
  return <details className="technical-error-details">
    <summary>Show technical details</summary>
    <p><strong>Reference:</strong> {details.reference_id||failure.requestId||'—'}</p>
    <p><strong>Request:</strong> {details.request_path||failure.requestPath||'—'}</p>
    <p><strong>Error:</strong> {details.exception_summary||'—'}</p>
    <textarea aria-label="Technical traceback" readOnly rows="8" value={details.traceback||''}/>
  </details>;
}
