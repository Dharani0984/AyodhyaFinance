import React, {useEffect, useId, useMemo, useRef, useState} from 'react';
import {useRegisterDraftGuard} from '../DraftNavigation';

export function StatusChip({value, needsReview=false}) {
  const raw = String(value || 'ACTIVE').toUpperCase();
  const label = needsReview ? 'Needs review' : ({ACTIVE:'Active', INACTIVE:'Inactive', DRAFT:'Draft',
    DRAFT_PENDING_APPROVAL:'Pending approval', PENDING:'Pending approval', APPROVED:'Active',
    REJECTED:'Inactive', DELETED:'Inactive'}[raw] || raw.replaceAll('_',' '));
  return <span className={`admin-status ${/DRAFT|PENDING/.test(raw)?'pending':/INACTIVE|REJECTED|DELETED/.test(raw)?'inactive':needsReview?'review':'active'}`}>{label}</span>;
}

function csvCell(value) {
  let text = value == null ? '' : typeof value === 'object' ? JSON.stringify(value) : String(value);
  if (typeof value === 'string' && /^[\s]*[=+@-]|^[\t\r\n]/.test(text)) text = "'" + text;
  return `"${text.replaceAll('"','""')}"`;
}

export function DataTable({rows=[], columns=[], rowKey='id', onOpen, onDelete, loading=false, emptyText='No records found.', pageSize=10, search='', onSearch, filters, actions, initialSortKey, facets=[], currentOnly=false}) {
  const [sort, setSort] = useState({key: initialSortKey===undefined?(columns[0]?.key||''):initialSortKey, direction: 'asc'});
  const [page, setPage] = useState(1);
  const [visible, setVisible] = useState(columns.map(column=>column.key));
  const [columnMenu, setColumnMenu] = useState(false);
  const [localSearch,setLocalSearch]=useState('');
  const [localStatus,setLocalStatus]=useState('');
  const [facetValues,setFacetValues]=useState({});
  const searchValue=onSearch?search:localSearch;
  const statusValue=filters?.onStatus?filters.status||'':localStatus;
  const filtered = useMemo(()=>{
    const needle=searchValue.trim().toLowerCase();
    let result=rows.filter(row=>!needle||JSON.stringify(row).toLowerCase().includes(needle));
    if(statusValue) result=result.filter(row=>{
      const status=String(row.approval_status||row.status||'ACTIVE').toUpperCase();
      if(statusValue==='ACTIVE')return ['ACTIVE','APPROVED'].includes(status);
      if(statusValue==='DRAFT_PENDING_APPROVAL')return ['DRAFT','PENDING','DRAFT_PENDING_APPROVAL'].includes(status);
      if(statusValue==='INACTIVE')return ['INACTIVE','REJECTED','DELETED'].includes(status);
      return status===statusValue.toUpperCase();
    });
    for(const facet of facets){
      if(facetValues[facet.key])result=result.filter(row=>String(row[facet.key]??'')===facetValues[facet.key]);
    }
    if(sort.key) result=[...result].sort((a,b)=>{
      const left=a[sort.key]??'', right=b[sort.key]??'';
      const comparison=typeof left==='number'&&typeof right==='number'?left-right:String(left).localeCompare(String(right),undefined,{numeric:true,sensitivity:'base'});
      return sort.direction==='asc'?comparison:-comparison;
    });
    return result;
  },[rows,columns,searchValue,statusValue,sort,facets,facetValues]);
  useEffect(()=>setPage(1),[searchValue,statusValue,rows.length,facetValues]);
  const maxPage=Math.max(1,Math.ceil(filtered.length/pageSize));
  const safePage=Math.min(page,maxPage);
  const current=filtered.slice((safePage-1)*pageSize,safePage*pageSize);
  useEffect(()=>{if(page>maxPage)setPage(maxPage);},[page,maxPage]);
  function exportCsv(){
    const chosen=columns.filter(column=>visible.includes(column.key));
    const content=[chosen.map(column=>csvCell(column.label)).join(','),...filtered.map(row=>chosen.map(column=>csvCell(row[column.key])).join(','))].join('\r\n');
    const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));link.download='master-export.csv';link.click();URL.revokeObjectURL(link.href);
  }
  return <section className="admin-table-card">
    <div className="admin-table-tools"><label className="admin-search">Search<input type="search" aria-label="Search records" value={searchValue} onChange={event=>onSearch?onSearch(event.target.value):setLocalSearch(event.target.value)} placeholder="Search by name, type, applicant or status" /></label>
      <label className="admin-filter">Status<select aria-label="Filter records by status" value={statusValue} onChange={event=>filters?.onStatus?filters.onStatus(event.target.value):setLocalStatus(event.target.value)}><option value="">All statuses</option><option value="ACTIVE">{currentOnly?"Active":"Active / approved"}</option><option value="INACTIVE">{currentOnly?"Inactive":"Inactive / rejected"}</option>{!currentOnly&&<option value="DRAFT_PENDING_APPROVAL">Draft / pending approval</option>}</select></label>
      {facets.map(facet=><label className="admin-filter" key={facet.key}>{facet.label}<select aria-label={`Filter by ${facet.label}`} value={facetValues[facet.key]||''} onChange={event=>setFacetValues(current=>({...current,[facet.key]:event.target.value}))}><option value="">All</option>{[...new Set(rows.map(row=>String(row[facet.key]??'')).filter(Boolean))].sort().map(value=><option key={value} value={value}>{facet.format?.(value)||value.replaceAll('_',' ')}</option>)}</select></label>)}
      <div className="admin-table-actions">{actions}<div className="admin-column-picker"><button type="button" className="secondary" aria-expanded={columnMenu} onClick={()=>setColumnMenu(value=>!value)}>Columns</button>{columnMenu&&<div className="admin-column-menu">{columns.map(column=><label key={column.key}><input type="checkbox" checked={visible.includes(column.key)} onChange={event=>setVisible(current=>event.target.checked?[...current,column.key]:current.filter(key=>key!==column.key))}/>{column.label}</label>)}</div>}</div><button type="button" className="secondary" onClick={exportCsv}>Export CSV</button></div>
    </div>
    {loading?<div className="admin-table-state" role="status">Loading records…</div>:!filtered.length?<div className="admin-table-state">{emptyText}</div>:<div className="admin-table-scroll"><table><thead><tr>{columns.filter(column=>visible.includes(column.key)).map(column=><th key={column.key}><button type="button" className="admin-sort" onClick={()=>setSort(current=>({key:column.key,direction:current.key===column.key&&current.direction==='asc'?'desc':'asc'}))}>{column.label}{sort.key===column.key?(sort.direction==='asc'?' ↑':' ↓'):''}</button></th>)}{(onOpen||onDelete)&&<th>Actions</th>}</tr></thead><tbody>{current.map(row=><tr key={row[rowKey]}>{columns.filter(column=>visible.includes(column.key)).map(column=><td key={column.key}>{column.render?column.render(row):row[column.key]??'—'}</td>)}{(onOpen||onDelete)&&<td className="admin-row-actions">{onOpen&&<button type="button" className="text-action" onClick={()=>onOpen(row)}>Open</button>}{onDelete&&<button type="button" className="text-action danger" onClick={()=>onDelete(row)}>Deactivate</button>}</td>}</tr>)}</tbody></table></div>}
    <div className="admin-table-footer"><span>{filtered.length?`${(page-1)*pageSize+1}–${Math.min(page*pageSize,filtered.length)} of ${filtered.length}`:'0 records'}</span><div><button type="button" className="secondary" disabled={page<=1} title={page<=1?"Already on the first page":undefined} onClick={()=>setPage(value=>value-1)}>Previous</button><span>Page {page} of {maxPage}</span><button type="button" className="secondary" disabled={page>=maxPage} title={page>=maxPage?"Already on the last page":undefined} onClick={()=>setPage(value=>value+1)}>Next</button></div></div>
  </section>;
}

// Treat stacked drawers/confirmations as modal keyboard scopes. Only the
// topmost scope handles Tab, Escape and focus recovery.
const modalStack=[];
const focusSelector='button:not(:disabled), [href], input:not(:disabled):not([type="hidden"]), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])';
function modalFocusables(root){
  return Array.from(root.querySelectorAll(focusSelector)).filter(node=>{
    if(node.tabIndex<0||node.closest('[hidden],[inert],[aria-hidden="true"]'))return false;
    for(let current=node;current&&current!==root;current=current.parentElement){
      const style=window.getComputedStyle(current);
      if(style.display==='none'||style.visibility==='hidden')return false;
    }
    return true;
  });
}
export function useModalFocus(open,onEscape){
  const rootRef=useRef(null),escapeRef=useRef(onEscape);
  escapeRef.current=onEscape;
  useEffect(()=>{
    if(!open||!rootRef.current)return;
    const root=rootRef.current,previous=document.activeElement;
    modalStack.push(root);
    const isTop=()=>modalStack.at(-1)===root;
    const focusStart=()=>{const candidates=modalFocusables(root);(candidates.find(node=>node.hasAttribute('data-modal-initial-focus'))||candidates[0]||root).focus();};
    focusStart();
    const keydown=event=>{
      if(!isTop()||document.querySelector("dialog[open]"))return;
      if(event.key==='Escape'){event.preventDefault();escapeRef.current?.();return;}
      if(event.key!=='Tab')return;
      const candidates=modalFocusables(root),first=candidates[0],last=candidates.at(-1);
      if(!first){event.preventDefault();root.focus();return;}
      if(!root.contains(document.activeElement)||(event.shiftKey&&document.activeElement===first)||(!event.shiftKey&&document.activeElement===last)){
        event.preventDefault();(event.shiftKey?last:first).focus();
      }
    };
    // Native workflow alerts use the browser top layer. Do not steal focus
    // from them or consume their Escape, including the test fallback.
    const focusin=event=>{if(isTop()&&!document.querySelector('dialog[open]')&&!root.contains(event.target))focusStart();};
    document.addEventListener('keydown',keydown);
    document.addEventListener('focusin',focusin);
    return ()=>{
      document.removeEventListener('keydown',keydown);
      document.removeEventListener('focusin',focusin);
      const index=modalStack.lastIndexOf(root);
      if(index>=0)modalStack.splice(index,1);
      if(previous?.isConnected&&(!modalStack.length||modalStack.at(-1).contains(previous)))previous.focus();
    };
  },[open]);
  return rootRef;
}

// Draft values are immutable React state. Compare actual values against the
// explicitly loaded/saved baseline, without serializing large PDF/HTML fields.
function sameDraft(left,right){
  if(Object.is(left,right))return true;
  if(!left||!right||typeof left!=='object'||typeof right!=='object'||Array.isArray(left)!==Array.isArray(right))return false;
  const keys=Object.keys(left);
  return keys.length===Object.keys(right).length&&keys.every(key=>Object.hasOwn(right,key)&&sameDraft(left[key],right[key]));
}
export function useDraftBaseline(value,normalize=value=>value){
  const [baseline,markClean]=useState(null);
  return {dirty:baseline!==null&&!sameDraft(normalize(value),normalize(baseline)),markClean};
}
// All user-initiated ways of leaving an editor use the same guard.
// Programmatic close after a successful save does not ask to discard.
export function useDiscardGuard({open,dirty=false,busy=false,onClose}){
  useRegisterDraftGuard({open,dirty,busy,discard:onClose});
  function allowDiscard(){return !busy&&(!dirty||window.confirm('Discard unsaved changes?'));}
  function close(){if(allowDiscard()){onClose?.();return true;}return false;}
  useEffect(()=>{if(!open||(!dirty&&!busy))return;const before=event=>{event.preventDefault();event.returnValue='';};window.addEventListener('beforeunload',before);return()=>window.removeEventListener('beforeunload',before);},[open,dirty,busy]);
  return {close,allowDiscard};
}

export function FormDrawer({title,open,dirty=false,busy=false,onClose,children,footer}) {
  const {close}=useDiscardGuard({open,dirty,busy,onClose});
  const id=useId(),ref=useModalFocus(open,close);
  if(!open)return null;
  return <div className="admin-drawer-backdrop" onMouseDown={event=>event.target===event.currentTarget&&close()}><aside ref={ref} tabIndex={-1} className="admin-drawer" role="dialog" aria-modal="true" aria-label={title}><header><div><span className="eyebrow">MASTER RECORD</span><h2>{title}</h2></div><button type="button" aria-label="Close drawer" className="secondary" data-modal-initial-focus disabled={busy} aria-describedby={busy?id:undefined} onClick={close}>Close</button>{busy&&<small id={id} role="status">Wait for the current action to finish before closing.</small>}</header><div className="admin-drawer-content">{children}</div>{footer&&<footer>{typeof footer==='function'?footer(close):footer}</footer>}</aside></div>;
}

export function ConfirmDialog({open,title='Confirm change',message,reason,requiresReason=false,onReasonChange,onCancel,onConfirm,busy=false}) {
  const id=useId(),ref=useModalFocus(open,onCancel);
  const disabled=busy||(requiresReason&&(reason||'').trim().length<5);
  if(!open)return null;
  return <div className="admin-dialog-backdrop"><section ref={ref} tabIndex={-1} className="admin-confirm" role="alertdialog" aria-modal="true" aria-labelledby={id} aria-describedby={id+'-message'}><h2 id={id}>{title}</h2><p id={id+'-message'}>{message}</p>{requiresReason&&<label>Reason<textarea required minLength="5" maxLength="1000" value={reason||''} onChange={event=>onReasonChange?.(event.target.value)} placeholder="Enter a clear reason"/></label>}<div className="button-row"><button type="button" className="secondary" data-modal-initial-focus onClick={onCancel}>Cancel</button><button type="button" className="accent" disabled={disabled} aria-describedby={disabled?id+'-blocked':undefined} onClick={onConfirm}>{busy?'Working…':'Confirm'}</button>{disabled&&<small id={id+'-blocked'} className="workflow-reason action-block-reason">{busy?'An action is in progress.':'Enter a reason of at least five characters.'}</small>}</div></section></div>;
}

export function DiffViewer({oldValue,newValue}) {
  return <div className="admin-diff"><section><h3>Before</h3><pre>{JSON.stringify(oldValue??{},null,2)}</pre></section><section><h3>After</h3><pre>{JSON.stringify(newValue??{},null,2)}</pre></section></div>;
}

export function FileUploader({file,onChange,accept='.xlsx',label='Choose Excel file'}) {
  return <label className="admin-uploader">{label}<input type="file" accept={accept} onChange={event=>onChange?.(event.target.files?.[0]||null)} />{file&&<small>{file.name} · {Math.ceil(file.size/1024)} KB</small>}</label>;
}
