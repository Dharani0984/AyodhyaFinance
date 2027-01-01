// Use the same existing metric predicates for cards and register drill-downs.
// Unavailable metrics must not masquerade as verified zero counts.
export const unavailableDashboardMetrics=new Set(['Bureau Cleared','RTD','Insurance (Current Month)']);
export const dashboardGroups=[
  ['Logins','Bureau Cleared','Submitted','Disbursed'],
  ['Pre-Ops','Credit','Sanctioned','RTD','Pre-Sanction / Post-Ops'],
  ['Pre-Sanction Credit','Credit Approved','QC','Rejected','Insurance (Current Month)'],
];
export function matchesDashboardMetric(row,label){
  if(!label||label==='Logins')return true;
  if(unavailableDashboardMetrics.has(label))return false;
  if(label==='Submitted')return row.status!=='Draft';
  // Completed payout transitions to Disbursal / Completed; queued payouts are not disbursed.
  if(label==='Disbursed')return row.status==='Disbursed'||(row.stage==='Disbursal'&&row.status==='Completed');
  if(label==='Sanctioned')return row.stage==='Sanction'&&row.status==='Approved';
  if(label==='Pre-Sanction / Post-Ops')return row.stage==='Pre-Sanction'||row.stage==='Post-Ops';
  if(label==='Pre-Sanction Credit')return row.stage==='Pre-Sanction';
  if(label==='Credit Approved')return row.stage==='Credit'&&row.status==='Approved';
  if(label==='Rejected')return /reject|declin/i.test(String(row.status||''));
  return row.stage===label;
}
export function metricCount(rows,label){
  return unavailableDashboardMetrics.has(label)?null:rows.filter(row=>matchesDashboardMetric(row,label)).length;
}
export function mergeDashboardRows(cases,leads){
  const canonicalNumbers=new Set(cases.map(row=>row.application_number).filter(Boolean));
  return [...cases,...leads.filter(row=>!row.legacy_application_id&&(!row.application_number||!canonicalNumbers.has(row.application_number)))
    .map(row=>({...row,is_application_stage_lead:true,_registerKey:'lead-'+row.id,application_number:row.application_number||row.lead_number,sub_stage:row.step}))];
}
export function dashboardStageCounts(rows,configuredStages){
  const counts=new Map(configuredStages.filter(Boolean).map(stage=>[stage,0]));
  for(const row of rows){const stage=row.stage||'Not recorded';counts.set(stage,(counts.get(stage)||0)+1);}
  return [...counts].map(([label,count])=>({label,count}));
}
