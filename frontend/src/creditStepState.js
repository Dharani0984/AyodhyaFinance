const STEP_ALIASES={
  'Credit Allocation':['Credit Allocation'],
  'CAM (Credit Appraisal Memo)':['CAM (Credit Appraisal Memo)','Credit Appraisal','CAM'],
  Deviations:['Deviations','Deviation Review'],
  Recommendation:['Recommendation'],
  'Credit Approval':['Credit Approval'],
};
const DONE=new Set(['Completed','Done']);

export function creditStepState(step,data={}) {
  data=data||{};
  const names=STEP_ALIASES[step]||[step];
  const persisted=names.map(name=>data.step_state?.[name]).find(Boolean);
  const current=names.includes(data.step);
  const hasCam=Boolean(data.appraisals?.length);
  const pending=(data.deviations||[]).some(item=>['PENDING','REJECTED','SENT_BACK'].includes(item.status))||Boolean(data.unrecorded_deviation_rules?.length);
  const recommendation=data.recommendation?.decision==='APPROVE';
  if(DONE.has(persisted)&&!(step==='Deviations'&&current))return {state:'Done',message:'This step is complete and read-only.',target:null};
  if(persisted==='Skipped'&&!(step==='Deviations'&&current))return {state:'Skipped',message:'This step was skipped by the approved workflow.',target:null};
  if(step==='Deviations'&&!current&&hasCam&&!(data.deviations||[]).length)return {state:'Skipped',message:'No policy deviations were found.',target:null};
  if(step==='Deviations'&&!current&&hasCam&&!pending&&(data.deviations||[]).length)
    return {state:'Done',message:'All deviations have been reviewed. This step is read-only.',target:null};
  if(step==='CAM (Credit Appraisal Memo)'&&!current&&!DONE.has(data.step_state?.['Credit Allocation']))
    return {state:'Not ready',message:'Complete Credit Allocation first.',target:'Credit Allocation'};
  if(step==='Deviations'&&!hasCam)return {state:'Not ready',message:'Complete CAM first.',target:'CAM (Credit Appraisal Memo)'};
  if(step==='Recommendation'&&!hasCam)return {state:'Not ready',message:'Complete CAM first.',target:'CAM (Credit Appraisal Memo)'};
  if(step==='Recommendation'&&pending)return {state:'Not ready',message:'Complete Deviation Review first.',target:'Deviations'};
  if(step==='Credit Approval'&&!recommendation)return {state:'Not ready',message:'Complete Recommendation first.',target:'Recommendation'};
  if(current)return {state:'Ready',message:'This step is ready.',target:null};
  const target=data.step||'Credit Allocation';
  return {state:'Not ready',message:`Complete ${target} first.`,target};
}

export {STEP_ALIASES as CREDIT_STEP_ALIASES};
