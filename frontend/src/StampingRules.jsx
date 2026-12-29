import React,{useEffect,useState} from 'react';
import {GuardedAction} from './WorkflowUI';
import {DataTable,DiffViewer,FormDrawer,StatusChip,useDraftBaseline} from './admin/SharedComponents';

const path='/documents/stamp-duty-rules';
const blank=()=>({state_code:'',document_type:'',calculation:'FLAT',value:'',cap_amount:'',change_reason:''});

export default function StampingRules({request}){
  const [rows,setRows]=useState([]),[form,setForm]=useState(null),[history,setHistory]=useState(null);
  const [busy,setBusy]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const draft=useDraftBaseline(form,row=>row?{...row,value:String(row.value??''),cap_amount:String(row.cap_amount??'')}:row);
  async function load(){setLoading(true);setError('');try{setRows((await request(path)).items||[]);}catch(e){setError(e.message||'Stamping rules could not be loaded.');}finally{setLoading(false);}}
  useEffect(()=>{load();},[]);
  function edit(row){const next=row?{...blank(),id:row.id,state_code:row.state_code,document_type:row.document_type,calculation:row.rule_json.calculation,value:row.rule_json.amount??row.rule_json.rate_pct??'',cap_amount:row.cap_amount??''}:blank();draft.markClean(next);setHistory(null);setError('');setForm(next);}
  async function showHistory(row){setForm(null);setError('');try{setHistory((await request(path+'/'+row.id+'/history')).items||[]);}catch(e){setError(e.message||'History could not be loaded.');}}
  async function save(event){event.preventDefault();setBusy(true);setError('');try{
    await request(path+'?direct=true',{state_code:form.state_code,document_type:form.document_type,rule_json:{calculation:form.calculation,[form.calculation==='FLAT'?'amount':'rate_pct']:form.value},cap_amount:form.cap_amount===''?null:Number(form.cap_amount),change_reason:form.change_reason,expected_id:form.id??null},'POST');
    setForm(null);await load();
  }catch(e){setError(e.message||'Rule could not be saved.');}finally{setBusy(false);}}
  const change=(name,value)=>setForm(old=>({...old,[name]:value}));
  return <section className="panel"><div className="section-title"><div><h2>Stamping rules</h2><p>Enter only rules confirmed by your compliance team. Saving a rule does not change an issued certificate or configure a vendor.</p></div><button className="accent" onClick={()=>edit(null)}>Add stamping rule</button></div>
    {error&&!form&&<p role="alert" className="policy-error">{error} <button className="secondary" onClick={load}>Retry</button></p>}
    <DataTable rows={rows.map(({approval_status,...row})=>({...row,calculation:row.rule_json.calculation,value:row.rule_json.amount??row.rule_json.rate_pct}))} currentOnly loading={loading} facets={[{key:'state_code',label:'State'},{key:'document_type',label:'Document type'}]} columns={[{key:'state_code',label:'State'},{key:'document_type',label:'Document type'},{key:'calculation',label:'Calculation'},{key:'value',label:'Value'},{key:'cap_amount',label:'Cap'},{key:'status',label:'Status',render:row=><StatusChip value={row.status}/>},{key:'history',label:'History',render:row=><button className="secondary" onClick={()=>showHistory(row)}>View history</button>}]} onOpen={edit} emptyText="No stamping rules configured."/>
    <FormDrawer title={form?.id?'Edit stamping rule':'Add stamping rule'} open={Boolean(form)} dirty={draft.dirty} busy={busy} onClose={()=>setForm(null)}>
      {form&&<form className="form-grid" onSubmit={save}>
        {error&&<p className="policy-error field-wide" role="alert">{error}</p>}
        <label>State code<input required maxLength={24} minLength={2} readOnly={!!form.id} value={form.state_code} onChange={e=>change('state_code',e.target.value.toUpperCase())}/></label>
        <label>Document type code<input required maxLength={64} minLength={2} readOnly={!!form.id} value={form.document_type} onChange={e=>change('document_type',e.target.value.toUpperCase())}/></label>
        <label>Calculation<select value={form.calculation} onChange={e=>change('calculation',e.target.value)}><option value="FLAT">Flat amount</option><option value="PERCENT_OF_SANCTION">Percentage of sanction</option></select></label>
        <label>{form.calculation==='FLAT'?'Amount':'Rate (%)'}<input required type="number" min="0" max={form.calculation==='FLAT'?999999999999.99:100} step="any" value={form.value} onChange={e=>change('value',e.target.value)}/></label>
        <label>Cap amount (optional)<input type="number" min="0.01" max="999999999999.99" step="0.01" value={form.cap_amount} onChange={e=>change('cap_amount',e.target.value)}/></label>
        <label className="field-wide">Change reason<input required minLength={5} maxLength={500} value={form.change_reason} onChange={e=>change('change_reason',e.target.value)}/></label>
        <GuardedAction className="accent" disabled={busy||form.change_reason.trim().length<5} reason={busy?'An action is in progress.':'Enter a change reason of at least five characters.'}>Save current rule</GuardedAction>
      </form>}
    </FormDrawer>
    <FormDrawer title="Stamping rule history" open={history!==null} onClose={()=>setHistory(null)}>
      {history?.map((row,index)=><article key={row.id}><p>{row.created_at} · Employee {row.checker_id??row.maker_id??'System'} · {row.rule_json.change_reason||row.approval_status}</p><DiffViewer oldValue={history[index+1]?{rule:history[index+1].rule_json,cap:history[index+1].cap_amount}:null} newValue={{rule:row.rule_json,cap:row.cap_amount}}/></article>)}
    </FormDrawer>
  </section>;
}
