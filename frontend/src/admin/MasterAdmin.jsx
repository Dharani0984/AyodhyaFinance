import React,{useEffect,useMemo,useRef,useState} from 'react';
import {ConfirmDialog,DataTable,DiffViewer,FileUploader,FormDrawer,StatusChip} from './SharedComponents';

const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata'}).format(new Date());
const options=(values)=>values.map(value=>({value,label:value.replaceAll('_',' ')}));
const common=(resource)=>({
  vendors:{title:'Vendors',route:'/masters/vendors',fields:[['vendor_type','Vendor type','select',['VALUER','ADVOCATE','DEALER','APPRAISER','FIELD_AGENT'],true],['name','Vendor name','text',null,true],['contact_name','Contact name','text'],['mobile','Mobile','tel'],['email','Email','email'],['gst_number','GSTIN','text'],['pan_number','PAN','text'],['bank_account_number','Bank account number','text'],['bank_ifsc','Bank IFSC','text'],['branch_ids','Branches','multi','branches'],['city_ids','Cities','multi','cities'],['empanelment_status','Empanelment status','select',['PENDING','ACTIVE','SUSPENDED','EXPIRED']],['empanelment_from','Empanelled from','date'],['empanelment_to','Empanelment to','date'],['fee_schedule','Fee schedule JSON','json'],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  banks:{title:'Banks',route:'/masters/banks',fields:[['name','Bank name','text',null,true],['ifsc_prefix','IFSC prefix','text',null,true],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  lenders:{title:'Lenders & partners',route:'/masters/lenders',fields:[['name','Name','text',null,true],['lender_type','Type','select',['CO_LENDER','PARTNER','BANK','NBFC','OTHER'],true],['agreement_from','Agreement from','date'],['agreement_to','Agreement to','date'],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  states:{title:'States',route:'/masters/states',fields:[['code','State code','text',null,true],['name','State name','text',null,true],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  cities:{title:'Cities',route:'/masters/cities',fields:[['state_id','State','select','states',true],['code','City code','text'],['name','City name','text',null,true],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  pincodes:{title:'Pincodes',route:'/masters/pincodes',fields:[['pincode','Pincode','text',null,true],['city_id','City','select','cities',true],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  branch_serviceability:{title:'Branch serviceability',route:'/masters/branch_serviceability',fields:[['branch_id','Branch','select','branches',true],['pincode_id','Pincode','select','pincodes',true],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  reason_codes:{title:'Reason codes',route:'/masters/reason_codes',fields:[['code','Code','text',null,true],['reason_type','Reason type','select',['REJECTION','DEVIATION','QUERY','HOLD','CANCELLATION','DUPLICATE_OVERRIDE','DOCUMENT_REJECTION','KYC_OVERRIDE'],true],['text','Reason text','text',null,true],['stage','Stage','text'],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  holidays:{title:'Holiday calendar',route:'/masters/holidays',fields:[['name','Holiday name','text',null,true],['holiday_date','Holiday date','date',null,true],['scope','Scope','select',['NATIONAL','STATE','BRANCH'],true],['state_id','State','select','states'],['branch_id','Branch','select','branches'],['source','Source','text'],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']],['needs_review','Needs review','checkbox']]},
  weekly_offs:{title:'Weekly offs',route:'/masters/weekly_offs',fields:[['scope','Scope','select',['NATIONAL','STATE','BRANCH'],true],['state_id','State','select','states'],['branch_id','Branch','select','branches'],['weekday','Weekday · 0 Monday','number',null,true],['week_of_month','Week of month · optional','number'],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']]]},
  working_hours:{title:'Working hours',route:'/masters/working_hours',fields:[['scope','Scope','select',['NATIONAL','STATE','BRANCH'],true],['state_id','State','select','states'],['branch_id','Branch','select','branches'],['opens_at','Opens at','time',null,true],['closes_at','Closes at','time',null,true],['effective_from','Effective from','date'],['effective_to','Effective to','date'],['status','Status','select',['ACTIVE','INACTIVE']]]},
});
const formatLabel=(key)=>key.replaceAll('_',' ').replace(/\b\w/g,char=>char.toUpperCase());
const inputValue=(row,key)=>{
  if(key==='contact_name')return row?.contact?.name||row?.contact?.contact_name||'';
  if(key==='mobile')return row?.contact?.mobile||'';
  if(key==='email'&&row?.contact?.email)return row.contact.email;
  if(key==='bank_account_number')return '';
  if(key==='bank_ifsc')return '';
  if(key==='branch_ids'||key==='city_ids')return (row?.[key]||[]).map(String);
  if(key==='variables')return (row?.variables||[]).join(', ');
  if(key==='current_status')return row?.status||'ACTIVE';
  if(key==='fee_schedule')return JSON.stringify(row?.[key]||{},null,2);
  if(row?.[key]&&typeof row[key]==='object')return JSON.stringify(row[key],null,2);
  return row?.[key]??'';
};
function startValues(schema,row){return Object.fromEntries(schema.fields.map(([key,,type])=>[key,type==='checkbox'?Boolean(row?.[key]):row?inputValue(row,key):(key==='effective_from'?today():['status','current_status'].includes(key)?'ACTIVE':key==='needs_review'?false:type==='json'?'{}':type==='multi'?[]:'')]));}
function shapePayload(resource,form,schema){
  const values={...form};
  for(const [key,,type] of schema.fields){
    if(type==='date')values[key]=values[key]?.trim()||null;
    if(type==='number')values[key]=values[key]===''?null:Number(values[key]);
    if(type==='select'&&['state_id','city_id','branch_id','pincode_id'].includes(key))values[key]=values[key]===''?null:Number(values[key]);
    if(type==='multi')values[key]=(values[key]||[]).map(Number);
    if(type==='json'){try{values[key]=JSON.parse(values[key]||'{}');}catch{throw new Error(`${formatLabel(key)} must be valid JSON.`);}}
  }
  if(resource==='vendors'){
    values.contact={name:values.contact_name||'',mobile:values.mobile||'',email:values.email||''};
    delete values.contact_name;delete values.mobile;delete values.email;
    if(values.bank_account_number||values.bank_ifsc)values.bank_details={account_number:values.bank_account_number,ifsc:values.bank_ifsc};
    delete values.bank_account_number;delete values.bank_ifsc;
  }
  return values;
}
function validateField(key,label,type,value){
  if(typeof value==='string'&&value.trim()==='')return null;
  if(key==='mobile'&&!/^\+?[0-9]{10,15}$/.test(String(value).replace(/[\s-]/g,'')))return `${label} must contain 10–15 digits.`;
  if(key==='pan_number'&&!/^[A-Z]{5}[0-9]{4}[A-Z]$/.test(String(value).toUpperCase()))return 'PAN must use the standard 10-character format.';
  if(key==='gst_number'&&!/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]$/.test(String(value).toUpperCase()))return 'GSTIN must use the standard 15-character format.';
  if(key==='bank_ifsc'&&!/^[A-Z]{4}0[A-Z0-9]{6}$/.test(String(value).toUpperCase()))return 'IFSC must use the 11-character format.';
  if(key==='pincode'&&!/^\d{6}$/.test(String(value)))return 'Pincode must contain six digits.';
  if(type==='email'&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value)))return `${label} must be a valid email address.`;
  return null;
}

function MasterForm({resource,schema,form,setForm,lookups,disabled=false}){
  return <div className="admin-form-grid">{schema.fields.map(([key,label,type,choices,required])=>{
    const value=form[key]??'';const update=next=>setForm(current=>({...current,[key]:next}));
    if(type==='checkbox')return <label className="admin-check" key={key}><input name={key} type="checkbox" checked={Boolean(value)} disabled={disabled} title={disabled?"Only an authorized administrator can edit this record.":undefined} onChange={event=>update(event.target.checked)}/>{label}</label>;
    if(type==='select'||type==='multi'){
      const list=Array.isArray(choices)?options(choices):(lookups[choices]||[]).map(item=>({value:String(item.id),label:item.name||item.branch_code||item.pincode||item.code||`#${item.id}`}));
      return <label key={key}>{label}{type==='multi'?<select name={key} disabled={disabled} title={disabled?"Only an authorized administrator can edit this record.":undefined} multiple required={required} value={value} onChange={event=>update([...event.target.selectedOptions].map(option=>option.value))}>{list.map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select>:<select name={key} disabled={disabled} title={disabled?"Only an authorized administrator can edit this record.":undefined} required={required} value={value} onChange={event=>update(event.target.value)}><option value="">Select…</option>{list.map(option=><option key={option.value} value={option.value}>{option.label}</option>)}</select>}{type==='multi'&&<small>Use Ctrl/Cmd to select multiple.</small>}</label>;
    }
    const control=type==='json'||type==='textarea'?<textarea name={key} disabled={disabled} title={disabled?"Only an authorized administrator can edit this record.":undefined} rows={type==='json'?6:4} required={required} value={value} onChange={event=>update(event.target.value)} />:<input name={key} disabled={disabled} title={disabled?"Only an authorized administrator can edit this record.":undefined} type={['date','time','number','email','tel'].includes(type)?type:'text'} required={required} min={type==='number'?0:undefined} maxLength={type==='text'?500:undefined} pattern={key==='pincode'?'[0-9]{6}':key==='pan_number'?'[A-Za-z]{5}[0-9]{4}[A-Za-z]':key==='ifsc_prefix'?'[A-Za-z]{4}':undefined} value={value} onChange={event=>update(type==='number'&&event.target.value!==''?Number(event.target.value):event.target.value)} />;
    return <label className={type==='json'||type==='textarea'?'admin-field-wide':''} key={key}>{label}{control}{key==='bank_account_number'&&<small>Stored encrypted; only the masked value is shown after saving.</small>}</label>;
  })}</div>;
}

export default function MasterAdmin({screen,request,session,branch}){
  const sourceSchema=common()[screen];
  const calendar=['holidays','weekly_offs','working_hours'].includes(screen);
  const resourceSchema=sourceSchema&&{...sourceSchema,fields:sourceSchema.fields.filter(([key])=>calendar||!['effective_from','effective_to'].includes(key))};const isTemplate=screen==='notification_templates';
  const directTemplate=isTemplate&&Boolean(session?.role_codes?.some(role=>['ADMIN','SUPER_ADMIN'].includes(role)));
  const schema=isTemplate?{title:'Notification templates',route:'/notification/templates',fields:[['template_code','Template code','text',null,true],['channel','Channel','select',['SMS','WHATSAPP','EMAIL'],true],['event_name','Event name','text',null,true],['language','Language','select',['English','Telugu'],true],['variables','Variables · comma separated','text'],['subject','Subject','text'],['body','Message body · use {variable}','textarea',null,true],...(directTemplate?[['current_status','Status','select',['ACTIVE','INACTIVE'],true],['change_reason','Change reason','text',null,true]]:[['effective_from','Effective from','date'],['effective_to','Effective to','date']])]}:resourceSchema;
  const [rows,setRows]=useState([]);const [lookups,setLookups]=useState({});const [loading,setLoading]=useState(true);const [saving,setSaving]=useState(false);const [error,setError]=useState('');const [search,setSearch]=useState('');const [status,setStatus]=useState('');const [drawer,setDrawer]=useState(false);const [selected,setSelected]=useState(null);const [form,setForm]=useState({});const [confirm,setConfirm]=useState(null);const [reason,setReason]=useState('');const [history,setHistory]=useState([]);const [historyOpen,setHistoryOpen]=useState(false);const [historyLoading,setHistoryLoading]=useState(false);const [historyError,setHistoryError]=useState('');const [uploadFile,setUploadFile]=useState(null);const [bulk,setBulk]=useState(null);const [bulkOpen,setBulkOpen]=useState(false);
  const checker=Boolean(session?.can_approve_policy||session?.access_admin);
  const maker=Boolean(directTemplate||session?.access_admin||(isTemplate&&session?.can_edit_policy));
  const pageTitle=schema?.title||'Master';
  const historyRequest=useRef(0);const listRequest=useRef(0);
  async function allPages(route,params={}) {
    const records=[];let page=1;
    for(;;page++){
      const result=await request(route+'?'+new URLSearchParams({...params,page:String(page),page_size:'200'}));
      const items=result.items||[];records.push(...items);
      if(items.length<200||records.length>=Number(result.total??Infinity))return records;
    }
  }
  async function reload(){const token=++listRequest.current;setLoading(true);setError('');try{const result=await allPages(schema.route,directTemplate?{current_only:'true'}:{});if(token===listRequest.current)setRows(directTemplate?result.map(row=>({...row,approval_status:undefined})):result);}
    catch(failure){if(token===listRequest.current){setError(failure.message);setRows([]);}}finally{if(token===listRequest.current)setLoading(false);}}
  useEffect(()=>{let active=true;(async()=>{setLoading(true);try{
    const resources=[...new Set((schema?.fields||[]).map(([, , ,choices])=>choices).filter(choices=>['states','cities','pincodes'].includes(choices)))];const calls=resources.map(async name=>{try{return[name,await allPages(`/masters/${name}`)];}catch{return[name,[]];}});
    if((schema?.fields||[]).some(([, , , choices])=>choices==='branches')){try{const result=await request('/org/branches');calls.push(Promise.resolve(['branches',result.items||[]]));}catch{calls.push(Promise.resolve(['branches',[]]));}}
    const values=await Promise.all(calls);if(active)setLookups(Object.fromEntries(values));
  }catch{} })();return()=>{active=false;};},[schema?.route]);
  useEffect(()=>{reload();return()=>{listRequest.current++;historyRequest.current++;};},[schema?.route]);
  async function openNew(){historyRequest.current++;setSelected(null);setHistoryOpen(false);setForm(startValues(schema,null));setError('');setDrawer(true);}
  function openEdit(row){historyRequest.current++;setSelected(row);setForm(startValues(schema,row));setError('');setDrawer(true);setHistory([]);setHistoryOpen(false);setHistoryError('');}
  async function loadHistory(){
    if(historyOpen){historyRequest.current++;setHistoryOpen(false);return;}
    const token=++historyRequest.current;
    setHistoryOpen(true);setHistoryLoading(true);setHistoryError('');
    try{
      const result=directTemplate?(await request(schema.route+'/history/'+encodeURIComponent(selected.template_code))).items||[]:isTemplate?(await allPages(schema.route)).filter(item=>item.template_code===selected.template_code):await allPages('/masters/audit-events',{entity:screen,entity_id:String(selected.id)});
      if(token===historyRequest.current)setHistory(result);
    }catch(failure){if(token===historyRequest.current)setHistoryError(failure.message||'History could not be loaded.');}
    finally{if(token===historyRequest.current)setHistoryLoading(false);}
  }
  async function save(event){event.preventDefault();setSaving(true);setError('');try{
    let payload=shapePayload(screen,form,schema);if(isTemplate)payload={...payload,...(directTemplate?{metadata:selected?.metadata_json||{}}:{}),variables:String(payload.variables||'').split(',').map(value=>value.trim()).filter(Boolean)};
    const path=`${schema.route}${selected?`/${selected.id}`:''}${directTemplate?'?direct=true':''}`;
    const saved=await request(path,payload,selected?'PUT':'POST');setDrawer(false);await reload();
    if(isTemplate&&!directTemplate&&!selected)await openEdit(saved);
  }catch(failure){setError(failure.message||'Unable to save this master.');}finally{setSaving(false);}}
  async function remove(){if(!confirm)return;setSaving(true);setError('');try{const path=`${schema.route}/${confirm.id}`;await request(path,{reason},'DELETE');setConfirm(null);setReason('');await reload();}catch(failure){setError(failure.message);}finally{setSaving(false);}}
  async function decide(row,approved){const remarks=approved?'Approved from Admin Dashboard':window.prompt('Enter rejection reason:');if(!approved&&!remarks?.trim())return;setSaving(true);setError('');try{await request(`${schema.route}/${row.id}/${approved?'approve':'reject'}`,{remarks},'POST');await reload();}catch(failure){setError(failure.message);}finally{setSaving(false);}}
  async function downloadTemplate(){try{const blob=await request(`/masters/bulk/${screen}/template.xlsx`,undefined,'GET',{binary:true});const href=URL.createObjectURL(blob);const link=document.createElement('a');link.href=href;link.download=`${screen}_template.xlsx`;link.click();URL.revokeObjectURL(href);}catch(failure){setError(failure.message);}}
  async function dryRun(){if(!uploadFile)return;setSaving(true);setError('');try{const body=new FormData();body.append('file',uploadFile);const data=await request(`/masters/bulk/${screen}/dry-run`,body,'POST');setBulk(data);}catch(failure){setError(failure.message);}finally{setSaving(false);}}
  async function commitBulk(){if(!bulk?.commit_allowed)return;setSaving(true);setError('');try{await request(`/masters/bulk/${screen}/commit?batch_id=${encodeURIComponent(bulk.batch_id)}`,undefined,'POST');setBulk(null);setUploadFile(null);await reload();}catch(failure){setError(failure.message);}finally{setSaving(false);}}
  const columns=useMemo(()=>{
    const keys=directTemplate?['template_code','channel','event_name','language','status']:isTemplate?['template_code','channel','event_name','language','version','approval_status','effective_from','maker_id','checker_id']:
      screen==='vendors'?['name','vendor_type','mobile','gst_number','pan_number','empanelment_status','effective_from','status','needs_review']:
      screen==='banks'?['name','ifsc_prefix','status','effective_from','effective_to']:
      screen==='lenders'?['name','lender_type','agreement_from','agreement_to','status']:
      screen==='states'?['code','name','status','needs_review']:
      screen==='cities'?['name','state_id','code','status','needs_review']:
      screen==='pincodes'?['pincode','city_id','status','needs_review']:
      screen==='reason_codes'?['code','reason_type','text','stage','status']:
      screen==='holidays'?['name','holiday_date','scope','state_id','branch_id','status','needs_review']:
      screen==='weekly_offs'?['scope','state_id','branch_id','weekday','week_of_month','status']:
      screen==='working_hours'?['scope','state_id','branch_id','opens_at','closes_at','status']:
      ['branch_id','pincode_id','status','effective_from','effective_to'];
    const result=keys.filter(key=>isTemplate||calendar||!['effective_from','effective_to'].includes(key)).map(key=>({key,label:formatLabel(key),render:key==='status'||key==='approval_status'?row=><StatusChip value={row.approval_status||row.status} needsReview={row.needs_review}/>:key==='needs_review'?row=><StatusChip value={row.status} needsReview={row.needs_review}/>:key==='contact'||key==='bank_details_masked'?row=>JSON.stringify(row[key]||'—'):undefined}));
    if(isTemplate&&!directTemplate)result.push({key:'approval_actions',label:'Approval',render:row=>row.approval_status==='DRAFT_PENDING_APPROVAL'&&checker&&row.maker_id!==session?.employee_id?<span className="template-approval-actions"><button type="button" className="text-action" onClick={()=>decide(row,true)}>Approve</button><button type="button" className="text-action danger" onClick={()=>decide(row,false)}>Reject</button></span>:row.approval_status==='DRAFT_PENDING_APPROVAL'&&row.maker_id===session?.employee_id?<span className="muted-copy">Waiting for another checker</span>:<span>—</span>});
    return result;
  },[screen,isTemplate,directTemplate,checker,session?.employee_id]);
  const dirty=Boolean(schema)&&JSON.stringify(form)!==JSON.stringify(selected?startValues(schema,selected):startValues(schema,null));
  if(!schema)return <section className="admin-empty"><h2>Admin settings</h2><p>Choose a master from the left menu to manage it.</p></section>;
  return <section className="admin-master-page">
    <div className="page-heading"><div><span className="eyebrow">ADMIN MASTERS</span><h1>{pageTitle}</h1><p>{isTemplate?'Manage notification templates.':'Search and edit master records. Changes are recorded in History.'}</p></div><div className="admin-heading-actions">{(screen==='vendors'||screen==='pincodes')&&<button className="secondary" onClick={()=>{setBulkOpen(value=>!value);setBulk(null);}}>Bulk upload</button>}{maker&&<button className="accent" onClick={openNew}>Add {pageTitle.replace(/s$/,'')}</button>}</div></div>
    {error&&<div className="alert" role="alert">{error}</div>}
    {bulkOpen&&<section className="panel admin-bulk-panel"><div className="section-title"><div><span className="eyebrow">SAFE EXCEL IMPORT</span><h2>{pageTitle} upload</h2><p>Download a template, validate every row, then commit only when the dry run is clear.</p></div><button className="secondary" onClick={()=>setBulkOpen(false)}>Close</button></div><div className="admin-bulk-actions"><button className="secondary" onClick={downloadTemplate}>Download template</button><FileUploader file={uploadFile} onChange={file=>{setUploadFile(file);setBulk(null);}}/><button className="accent" disabled={!uploadFile||saving} onClick={dryRun}>{saving?'Checking…':'Run dry-run'}</button></div>{bulk&&<div className="admin-bulk-results"><strong>{bulk.valid_rows} valid · {bulk.error_rows} errors</strong>{bulk.errors?.length>0&&<div className="admin-table-scroll"><table><thead><tr><th>Row</th><th>Record</th><th>Error</th></tr></thead><tbody>{bulk.errors.map((item,index)=><tr key={index}><td>{item.row}</td><td>{item.data?.name||item.data?.pincode||'—'}</td><td>{item.message}</td></tr>)}</tbody></table></div>}<button className="accent" disabled={!bulk.commit_allowed||saving} onClick={commitBulk}>Confirm and commit</button></div>}</section>}
    <DataTable key={screen} rows={rows} columns={columns} loading={loading} search={search} onSearch={setSearch} pageSize={12} onOpen={openEdit} onDelete={maker&&!directTemplate?row=>{setConfirm(row);setReason('');}:undefined} filters={{status,onStatus:setStatus}} currentOnly={!isTemplate||directTemplate} facets={schema.fields.filter(([key,,type])=>type==='select'&&!['status','current_status'].includes(key)).map(([key,label,,choices])=>({key,label,format:value=>Array.isArray(choices)?value.replaceAll('_',' '):(lookups[choices]||[]).find(item=>String(item.id)===value)?.name||value}))} emptyText={`No ${pageTitle.toLowerCase()} match your search.`} actions={undefined}/>
    <FormDrawer open={drawer} title={`${selected?'View / edit':'Add'} ${pageTitle.replace(/s$/,'')}`} dirty={dirty&&maker} busy={saving} onClose={()=>setDrawer(false)} footer={close=><><button type="button" className="secondary" disabled={saving} onClick={close}>Close</button>{maker&&<button className="accent" form="master-record-form" disabled={saving} title={saving?"A save is in progress":undefined}>{saving?'Saving…':selected?'Save changes':isTemplate&&!directTemplate?'Create draft':'Create record'}</button>}</>}>
      <form id="master-record-form" onSubmit={save} noValidate>
        {error&&<div className="alert" role="alert">{error}</div>}
        {selected&&<div className="admin-record-summary"><span>Record #{selected.id}{isTemplate&&!directTemplate?` · Version ${selected.version||1}`:''}</span><StatusChip value={selected.approval_status||selected.status} needsReview={selected.needs_review}/></div>}
        <MasterForm resource={screen} schema={schema} form={form} setForm={setForm} lookups={lookups} disabled={!maker}/>
        <div className="admin-validation-note">{!maker&&<p>Read-only. Only an authorized administrator can edit this master.</p>}<small>API validation is also applied when you save. Bank account details remain masked.</small></div>
        {selected&&<section className="admin-version-history"><button type="button" className="secondary" aria-expanded={historyOpen} onClick={loadHistory}>{historyOpen?'Hide history':'History'}</button>{historyOpen&&<><h3>Change history</h3>{historyLoading?<p role="status">Loading history…</p>:historyError?<p role="alert">{historyError}</p>:!history.length?<p>No recorded changes.</p>:history.map((event,index)=><article key={event.id||index}><strong>{event.action||(directTemplate?'Saved record':`Version ${event.version}`)}</strong><small>{event.occurred_at||event.updated_at||event.created_at||'—'} · Employee {event.actor_id||event.maker_id||'—'}</small>{directTemplate&&event.checker_remarks&&<p>{event.checker_remarks}</p>}{!isTemplate&&!event.payload?.old_value&&!event.payload?.new_value?<p>Earlier event: before and after values were not recorded.</p>:<DiffViewer oldValue={event.payload?.old_value||event.old_value||(directTemplate?history[index+1]:null)} newValue={event.payload?.new_value||event.new_value||(isTemplate?event:null)}/>}</article>)}</>}</section>}
      </form>
    </FormDrawer>
    <ConfirmDialog open={Boolean(confirm)} title={`Deactivate ${pageTitle.replace(/s$/,'')}`} message="This will soft-delete the record. The record remains in audit history." reason={reason} requiresReason onReasonChange={setReason} onCancel={()=>setConfirm(null)} onConfirm={remove} busy={saving}/>
  </section>;
}
