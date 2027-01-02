import React from 'react';
import CaseOverlayDialog from './CaseOverlayDialog.jsx';

export default function CaseQueryPopup({children,onClose,busy=false}){
  return <CaseOverlayDialog title="Internal queries" closeLabel="Close internal queries" className="case-query-popup" onClose={onClose} busy={busy}>{children}</CaseOverlayDialog>;
}
