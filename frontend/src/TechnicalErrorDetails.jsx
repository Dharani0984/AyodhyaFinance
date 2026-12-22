import React from 'react';

export default function TechnicalErrorDetails({failure}) {
  if(!import.meta.env.DEV||!failure?.technicalDetails)return null;
  const details=failure.technicalDetails;
  const type=/^[A-Za-z_][A-Za-z0-9_]{0,79}$/.test(details.exception_summary||'')?details.exception_summary:null;
  return <details className="technical-error-details">
    <summary>Show technical details</summary>
    <p><strong>Reference:</strong> {failure.requestId||'Unavailable'}</p>
    {details.method&&<p><strong>Method:</strong> {details.method}</p>}
    {Number.isInteger(details.status)&&<p><strong>HTTP status:</strong> {details.status}</p>}
    {type&&<p><strong>Error type:</strong> {type}</p>}
    <p>Use the reference to locate the detailed server log.</p>
  </details>;
}
