import {GuardedAction} from './WorkflowUI';
import React,{useState} from 'react';
import {DataTable,DiffViewer,useModalFocus,useDraftBaseline,useDiscardGuard} from './admin/SharedComponents';

const types={KYC_PRE_SANCTION:'KYC and Pre-Sanction',POST_SANCTION:'Post-Sanction'};
const categories={KYC_PRE_SANCTION:['Identity','Address','Income','Bank','Property or Asset','Photographs','Other'],POST_SANCTION:['Agreement','Insurance','Welcome letter','Repayment schedule','Other']};
const parties={BORROWER:'Applicant',CO_BORROWER:'Co-applicant',GUARANTOR:'Guarantor'};
function inferCategory(code){
  if(/PHOTO|IMAGE/.test(code))return 'Photographs';
  if(/ADDRESS|RESIDEN/.test(code))return 'Address';
  if(/SALARY|INCOME|ITR|EMPLOY/.test(code))return 'Income';
  if(/BANK/.test(code))return 'Bank';
  if(/PROPERTY|ASSET|VEHICLE|COLLATERAL/.test(code))return 'Property or Asset';
  if(/PAN|AADHAAR|IDENTITY|PASSPORT|KYC/.test(code))return 'Identity';
  return 'Other';
}
function currentRows(documents){
  const byCode=new Map();
  for(const row of documents){
    const old=byCode.get(row.document_type);
    const priority=x=>x.master_config?3:x.status==='APPROVED'?2:0;
    if(!old||priority(row)>priority(old)||priority(row)===priority(old)&&row.version>old.version)byCode.set(row.document_type,row);
  }
  return [...byCode.values()].map(row=>{
    const links=documents.filter(d=>d.document_type===row.document_type).flatMap(d=>d.mapped_products||[]).filter(link=>link.effective&&link.upload_available!==false);
    const config=row.master_config||{phase:'KYC_PRE_SANCTION',category:inferCategory(row.document_type),sub_category:'',
      applies_to:[row.applicant_type||"BORROWER"],products:[...new Set(links.filter(link=>link.product_code).map(link=>link.product_code+'|'+link.sub_product_code))],
      active:row.status==='APPROVED'&&links.length>0};
    return {...row,...config,phase_label:types[config.phase],mandatory:row.mandatory||(!row.master_config&&links.some(link=>link.mandatory)),status:config.active?'ACTIVE':'INACTIVE'};
  });
}
const empty=()=>({name:'',phase:'KYC_PRE_SANCTION',category:'Identity',sub_category:'',applies_to:['BORROWER'],products:[],mandatory:false,active:true,change_reason:'Created document master record'});
export default function DocumentsMaster({documents,products,request,onSaved,canEdit}){
  const [editor,setEditor]=useState(null),[history,setHistory]=useState(null),[error,setError]=useState(''),[field,setField]=useState(''),[busy,setBusy]=useState(false),[productFilter,setProductFilter]=useState('');
  const draft=useDraftBaseline(editor,row=>row?{...row,applies_to:[...row.applies_to].sort(),products:[...row.products].sort()}:row);
  const {close}=useDiscardGuard({open:Boolean(editor),dirty:draft.dirty,busy,onClose:()=>setEditor(null)});
  const editorRef=useModalFocus(Boolean(editor),close);
  const variants=[...new Map(products.filter(p=>p.is_active).map(p=>[p.product_code+'|'+p.sub_product_code,p])).entries()];
  const productLabel=scope=>{const p=variants.find(([key])=>key===scope)?.[1];return p?p.product_name+' / '+p.sub_product_code:scope;};
  const rows=currentRows(documents).filter(row=>!productFilter||(!row.products.length&&row.active)||row.products.includes(productFilter)||row.products.includes(productFilter.split('|')[0]));
  const open=row=>{const next={...row,change_reason:row.change_reason||'Updated document master record'};draft.markClean(next);setEditor(next);setHistory(null);setError('');setField('');};
  const change=(key,value)=>setEditor(old=>({...old,[key]:value}));
  const toggle=(key,value,checked)=>change(key,checked?[...editor[key],value]:editor[key].filter(x=>x!==value));
  async function save(event){event.preventDefault();setBusy(true);setError('');setField('');
    try{
      const {id,name,mandatory,phase,category,sub_category,applies_to,products,active,change_reason}=editor;
      const document_type=editor.document_type||name.trim().toUpperCase().replace(/[^A-Z0-9]+/g,'_').replace(/^_+|_+$/g,'').slice(0,48);
      await request(id?'/masters/documents/'+id+'?direct=true':'/masters/documents?direct=true',{
        document_type,name,mandatory,applicant_type:applies_to[0],allowed_formats:editor.allowed_formats||['pdf','jpg','jpeg','png'],
        max_size_mb:editor.max_size_mb||10,needs_review:editor.needs_review??true,change_reason,
        master_config:{phase,category,sub_category,applies_to,products,active}
      },id?'PUT':'POST');await onSaved();setEditor(null);
    }catch(e){setError(e.message);setField(e.field||'');}finally{setBusy(false);}
  }
  return <section className="panel catalog-table"><div className="section-title"><div><h2>Documents</h2><p>Maintain reusable document requirements for all products. Signing is not configured here.</p></div>{canEdit&&<button className="accent" onClick={()=>open(empty())}>New document</button>}</div>
    {!canEdit&&<p>Only master administrators can add or edit documents.</p>}
    <label>Product filter<select value={productFilter} onChange={e=>setProductFilter(e.target.value)}><option value="">All products</option>{variants.map(([key,p])=><option key={key} value={key}>{p.product_name} / {p.sub_product_code}</option>)}</select></label>
    <DataTable rows={rows} currentOnly facets={[{key:'phase_label',label:'Type'},{key:'category',label:'Category'}]} columns={[
      {key:'name',label:'Document name'},{key:'phase_label',label:'Type'},{key:'category',label:'Category'},{key:'sub_category',label:'Sub-category'},
      {key:'applies_to',label:'Applies to',render:r=>r.applies_to.map(p=>parties[p]||p).join(', ')},
      {key:'mandatory',label:'Mandatory',render:r=>r.mandatory?'Yes':'No'},
      {key:'products',label:'Products',render:r=>r.products.length?r.products.map(productLabel).join(', '):r.active?'All products':'Not assigned'},
      {key:'status',label:'Status'}]} onOpen={open} pageSize={12} emptyText="No matching documents."/>
    {editor&&<div className="master-editor-backdrop"><form className="panel catalog-editor master-editor-modal" ref={editorRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Document details" onSubmit={save}>
      <div className="section-title"><h2>{editor.id?'Document details':'New document'}</h2><GuardedAction className="secondary" type="button" data-modal-initial-focus disabled={busy} reason="Wait for the current action to finish before closing." onClick={close}>Close</GuardedAction></div>
      {error&&<p role="alert" className="policy-error">{error}</p>}
      <div className="form-grid">
      <label>Document name<input name="name" required minLength={2} maxLength={180} readOnly={!canEdit} value={editor.name} onChange={e=>change('name',e.target.value)}/>{field==='name'&&error}</label>
      <label>Type<select name="phase" value={editor.phase} disabled={!canEdit} title={!canEdit?'Administrator access required':undefined} onChange={e=>setEditor({...editor,phase:e.target.value,category:categories[e.target.value][0]})}>{Object.entries(types).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
      <label>Category<select name="category" value={editor.category} disabled={!canEdit} onChange={e=>change('category',e.target.value)}>{categories[editor.phase].map(x=><option key={x}>{x}</option>)}</select></label>
      <label>Sub-category<input name="sub_category" readOnly={!canEdit} value={editor.sub_category} onChange={e=>change('sub_category',e.target.value)}/></label>
      <fieldset><legend>Applies to</legend>{[...new Set([...Object.keys(parties),...editor.applies_to])].map(key=><label className="check-row" key={key}><input type="checkbox" checked={editor.applies_to.includes(key)} disabled={!canEdit} onChange={e=>toggle('applies_to',key,e.target.checked)}/>{parties[key]||key}</label>)}{field==='applies_to'&&error}</fieldset>
      <fieldset><legend>Products (none selected = all)</legend><div className="catalog-check-list">{variants.map(([key,p])=><label key={key}><input type="checkbox" checked={editor.products.includes(key)} disabled={!canEdit} onChange={e=>toggle('products',key,e.target.checked)}/>{p.product_name} / {p.sub_product_code}</label>)}</div>{field==='products'&&error}</fieldset>
      <label className="check-row"><input name="mandatory" type="checkbox" checked={editor.mandatory} disabled={!canEdit} onChange={e=>change('mandatory',e.target.checked)}/> Mandatory</label>
      <label className="check-row"><input name="active" type="checkbox" checked={editor.active} disabled={!canEdit} onChange={e=>change('active',e.target.checked)}/> Active</label>
      {field==='mandatory'&&<p role="alert">{error}</p>}
      {canEdit&&<label className="field-wide">Change reason<input name="change_reason" required minLength={5} value={editor.change_reason} onChange={e=>change('change_reason',e.target.value)}/></label>}
      </div><div className="button-row">{canEdit&&<GuardedAction className="accent" disabled={busy||!editor.applies_to.length} reason={busy?'An action is in progress.':'Select at least one applicable party.'} title={busy?'Saving':!editor.applies_to.length?'Select at least one party':undefined}>{busy?'Saving…':'Save changes'}</GuardedAction>}{editor.id&&<button type="button" className="secondary" onClick={async()=>{try{setHistory((await request('/masters/documents/'+editor.document_type+'/history')).items||[]);}catch(e){setError(e.message);}}}>History</button>}</div>
      {history&&<section><h3>History</h3>{history.map((r,i)=><article key={r.id}><p>{r.created_at} · User {r.created_by} · {r.change_reason}</p><DiffViewer oldValue={history[i+1]||{}} newValue={r}/></article>)}</section>}
    </form></div>}
  </section>;
}
