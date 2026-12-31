import React,{useState} from 'react';
import DocumentsMaster from './DocumentsMaster';
import DocumentTemplateStudio from './DocumentTemplateStudio';
import WorkflowDocumentConfiguration from './WorkflowDocumentConfiguration';

// One Documents navigation destination; three distinct operations on existing
// records. Keep visited panes mounted so switching does not discard rule edits.
export default function DocumentsWorkspace({documents,products,request,onSaved,canEdit,session}){
  const [pane,setPane]=useState('requirements');
  const [visited,setVisited]=useState(['requirements']);
  const admin=Boolean(session?.role_codes?.some(role=>['ADMIN','SUPER_ADMIN'].includes(role)));
  const current=admin?pane:'requirements';
  function open(next){
    if(next!=='requirements'&&!admin)return;
    setVisited(old=>old.includes(next)?old:[...old,next]);setPane(next);
  }
  return <section aria-label="Documents master">
    {admin&&<nav className="catalog-master-tabs" aria-label="Document master sections">
      {[['requirements','Upload requirements'],['rules','Generated PDF rules'],['templates','Template library']].map(([key,label])=><button type="button" className={current===key?'selected':''} aria-pressed={current===key} key={key} onClick={()=>open(key)}>{label}</button>)}
    </nav>}
    <div hidden={current!=='requirements'}><DocumentsMaster documents={documents} products={products} request={request} onSaved={onSaved} canEdit={canEdit}/></div>
    {admin&&visited.includes('rules')&&<div hidden={current!=='rules'}><WorkflowDocumentConfiguration request={request} products={products} session={session} onTemplates={()=>open('templates')} onCustomerDocuments={()=>open('requirements')}/></div>}
    {admin&&visited.includes('templates')&&<div hidden={current!=='templates'}><DocumentTemplateStudio request={request} products={products} session={session} independentApproval/></div>}
  </section>;
}
