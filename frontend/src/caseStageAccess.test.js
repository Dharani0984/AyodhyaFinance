import {describe,it,expect} from 'vitest';
import {caseStageAccess,caseRolesForBranch,resolveStageTab} from './caseStageAccess';
describe('stage-specific case navigation',()=>{
  it('keeps Sanction away from the Credit workspace and common data tabs',()=>{
    expect(caseStageAccess('Credit',['SANCTION']).navigate).toBe(false);
    expect(caseStageAccess('Sanction',['SANCTION'])).toEqual({data:false,operations:true,navigate:true});
    expect(resolveStageTab('Borrower',caseStageAccess('Sanction',['SANCTION']))).toBe('Stage');
    expect(resolveStageTab('Stage',caseStageAccess('Credit',['SANCTION']))).toBe('Unavailable');
  });
  it('allows Credit and Post-Ops to inspect only the common data stages',()=>{
    for(const role of ['CREDIT_ANALYST','CREDIT_MANAGER','POSTOPS']){
      for(const stage of ['Application','Pre-Ops','Pre-Sanction'])expect(caseStageAccess(stage,[role]).data).toBe(true);
      expect(caseStageAccess('Credit',[role]).data).toBe(role!=='POSTOPS');
      for(const stage of ['Sanction','Post-Ops','QC','Disbursal'])expect(caseStageAccess(stage,[role]).data).toBe(false);
      expect(resolveStageTab('Stage',caseStageAccess('Pre-Ops',[role]))).toBe('Borrower');
    }
  });
  it('preserves intake, Pre-Ops, Pre-Sanction and administrative visibility',()=>{
    for(const [stage,role] of [['Application','SM'],['Pre-Ops','PREOPS'],['Pre-Sanction','PRESANCTION']])expect(caseStageAccess(stage,[role])).toEqual({data:true,operations:true,navigate:true});
    expect(caseStageAccess('Credit',['SUPER_ADMIN']).operations).toBe(true);
    expect(resolveStageTab('Query',caseStageAccess('Credit',['SANCTION']))).toBe('Query');
  });
  it('does not borrow a Credit role from another branch',()=>{
    const session={role_codes:['SANCTION','CREDIT'],stage_roles:[[1,'SANCTION'],[2,'CREDIT']]};
    expect(caseStageAccess('Credit',caseRolesForBranch(session,1)).operations).toBe(false);
    expect(caseStageAccess('Credit',caseRolesForBranch(session,2)).operations).toBe(true);
  });
});
