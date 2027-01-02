import {describe,it,expect} from 'vitest';
import {caseStageAccess,caseRolesForBranch,resolveStageTab,caseViewOnly} from './caseStageAccess';
describe('stage-specific case navigation',()=>{
  it('allows Sanction to inspect application data without granting Credit or Application operations',()=>{
    expect(caseStageAccess('Credit',['SANCTION']).navigate).toBe(false);
    expect(caseStageAccess('Application',['SANCTION'])).toEqual({data:true,operations:false,navigate:true});
    expect(resolveStageTab('Bank accounts',caseStageAccess('Application',['SANCTION']))).toBe('Bank accounts');
    expect(caseStageAccess('Sanction',['SANCTION'])).toEqual({data:false,operations:true,navigate:true});
    expect(resolveStageTab('Borrower',caseStageAccess('Sanction',['SANCTION']))).toBe('Stage');
    expect(resolveStageTab('Stage',caseStageAccess('Credit',['SANCTION']))).toBe('Unavailable');
  });
  it('allows Credit and Post-Ops to inspect only the common data stages',()=>{
    for(const role of ['CREDIT_ANALYST','CREDIT_MANAGER','POSTOPS']){
      for(const stage of ['Application','Pre-Ops','Pre-Sanction'])expect(caseStageAccess(stage,[role]).data).toBe(true);
      expect(caseStageAccess('Credit',[role]).data).toBe(false);
      for(const stage of ['Sanction','Post-Ops','QC','Disbursal'])expect(caseStageAccess(stage,[role]).data).toBe(false);
      expect(resolveStageTab('Stage',caseStageAccess('Pre-Ops',[role]))).toBe('Borrower');
    }
  });
  it('preserves intake, Pre-Ops, Pre-Sanction and administrative visibility',()=>{
    for(const [stage,role] of [['Application','SM'],['Pre-Ops','PREOPS'],['Pre-Sanction','PRESANCTION']])expect(caseStageAccess(stage,[role])).toEqual({data:true,operations:true,navigate:true});
    expect(caseStageAccess('Credit',['SUPER_ADMIN']).operations).toBe(true);
    expect(resolveStageTab('Query',caseStageAccess('Credit',['SANCTION']))).toBe('Query');
  });
  it('shows the view-only indicator only when the current authority is unavailable',()=>{
    const record={stage:'Sanction',status:'In Progress',assignee_user_id:9};
    expect(caseViewOnly(record,['SUPER_ADMIN'],9)).toBe(true);
    expect(caseViewOnly(record,['SUPER_ADMIN','SANCTION'],9)).toBe(false);
    expect(caseViewOnly(record,['SANCTION'],10)).toBe(true);
    expect(caseViewOnly({...record,status:'Completed'},['SANCTION'],9)).toBe(true);
  });
  it('does not borrow a Credit role from another branch',()=>{
    const session={role_codes:['SANCTION','CREDIT'],stage_roles:[[1,'SANCTION'],[2,'CREDIT']]};
    expect(caseStageAccess('Credit',caseRolesForBranch(session,1)).operations).toBe(false);
    expect(caseStageAccess('Credit',caseRolesForBranch(session,2)).operations).toBe(true);
  });
});

it('allows every downstream role to inspect all Pre-Sanction data without approval authority',()=>{
  for(const role of ['SANCTION','POSTOPS','POST_OPS','QC','DISBURSEMENT']){
    const access=caseStageAccess('Pre-Sanction',[role]);
    expect(access).toEqual({data:true,operations:false,navigate:true});
    for(const tab of ['Borrower','Co-applicants and guarantors','Financial','Product details','Documents','Bureau','Bank summary','Bank accounts','Nominee and communication','PSR'])
      expect(resolveStageTab(tab,access)).toBe(tab);
  }
});
