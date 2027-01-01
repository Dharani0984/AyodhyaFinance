import {describe,it,expect} from 'vitest';
import {mergeDashboardRows,metricCount,matchesDashboardMetric,dashboardStageCounts} from './dashboardMetrics';
describe('dashboard metric source',()=>{
  const rows=[
    {id:1,application_number:'ONE',stage:'Application',status:'Draft'},
    {id:2,application_number:'TWO',stage:'Credit',status:'Approved'},
    {id:3,application_number:'THREE',stage:'Disbursal',status:'Disbursed'},
    {id:4,application_number:'FOUR',stage:'Credit',status:'Rejected'},
  ];
  it('does not double-count a converted lead and retains unique intake leads',()=>{
    const merged=mergeDashboardRows(rows,[{id:1,application_number:'ONE'},{id:2,lead_number:'OLD',legacy_application_id:2},{id:3,lead_number:'FIVE',stage:'Application',status:'Draft'}]);
    expect(merged).toHaveLength(5);
    expect(merged[4]).toMatchObject({application_number:'FIVE',is_application_stage_lead:true,_registerKey:'lead-3'});
  });
  it('reconciles available card values with the same register predicates',()=>{
    for(const [metric,count] of [['Logins',4],['Submitted',3],['Credit',2],['Credit Approved',1],['Disbursed',1],['Rejected',1],['QC',0]]){
      expect(metricCount(rows,metric)).toBe(count);
      expect(rows.filter(row=>matchesDashboardMetric(row,metric))).toHaveLength(count);
    }
  });
  it('excludes pending and failed payout queue cases from the Disbursed count',()=>{
    expect(metricCount([{stage:'Disbursal',status:'Ready for Payout'},{stage:'Disbursal',status:'Pending'},{stage:'Disbursal',status:'Completed'},{stage:'Disbursal',status:'Disbursed'}],'Disbursed')).toBe(2);
  });
  it('does not report unavailable metrics as zero',()=>{
    for(const label of ['RTD','Bureau Cleared','Insurance (Current Month)'])expect(metricCount(rows,label)).toBeNull();
  });
  it('preserves unconfigured and missing stage records in stage breakdown totals',()=>{
    const result=dashboardStageCounts([...rows,{id:5}],['Application','Credit','QC']);
    expect(result).toEqual([{label:'Application',count:1},{label:'Credit',count:2},{label:'QC',count:0},{label:'Disbursal',count:1},{label:'Not recorded',count:1}]);
    expect(result.reduce((sum,item)=>sum+item.count,0)).toBe(5);
  });
});
