import {describe, expect, it} from 'vitest';
import {applicationReadinessState, applicationTabStatuses} from './applicationReadiness';

describe('server rule-registry readiness state',()=>{
  it('fails closed when the readiness request failed',()=>{
    expect(applicationReadinessState(null,'network error')).toMatchObject({canSubmit:false,required:0,error:'network error'});
  });
  it('fails closed for empty or incomplete server results',()=>{
    expect(applicationReadinessState({items:[],ready:true}).canSubmit).toBe(false);
    const result=applicationReadinessState({ready:false,items:[{rule_code:'EMPLOYER',label:'Employer name',tab:'Financial',field:'field-employer_name',done:false}]});
    expect(result).toMatchObject({canSubmit:false,completed:0,required:1});
    expect(result.items[0]).toMatchObject({label:'Employer name',tab:'Financial',field:'field-employer_name'});
  });
  it('enables submit only when a non-empty registry result is entirely complete',()=>{
    expect(applicationReadinessState({ready:true,items:[{done:true},{done:true}]})).toMatchObject({canSubmit:true,completed:2,required:2});
    expect(applicationReadinessState({ready:true,items:[{done:true},{done:false}]}).canSubmit).toBe(false);
  });
});

describe('Application tab statuses from the rule registry',()=>{
  it('marks required tabs pending/done from their shared section rules and treats later-stage tabs as non-blocking',()=>{
    const tabs=applicationTabStatuses([
      {code:'borrower',label:'Borrower',section_codes:['borrower'],required:true},
      {code:'financial',label:'Financial',section_codes:['employment_income'],required:true},
      {code:'bureau',label:'Bureau',owner:'Pre-Ops',required_at_stage:'Pre-Ops',required:true},
    ],{items:[{tab:'Borrower',section_code:'borrower',done:true},{tab:'Financial',section_code:'employment_income',done:false}]});
    expect(tabs.map(({status,pending,blocked_at_this_stage})=>({status,pending,blocked_at_this_stage}))).toEqual([
      {status:'Completed',pending:false,blocked_at_this_stage:false},
      {status:'Pending',pending:true,blocked_at_this_stage:true},
      {status:'Pending (Pre-Ops)',pending:false,blocked_at_this_stage:false},
    ]);
  });
});
