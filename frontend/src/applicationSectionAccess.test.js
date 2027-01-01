import {describe, expect, it} from 'vitest';
import {applicationSectionEditAccess} from './applicationSectionAccess';

describe('application section edit access', () => {
  it('allows borrower edits while the case is in Pre-Ops', () => {
    const access = applicationSectionEditAccess('borrower', {
      stage: 'Pre-Ops', sub_stage: 'Document Scrutiny', status: 'In Progress',
    }, ['PREOPS']);
    expect(access.editable).toBe(true);
  });

  it('blocks approved loan terms and decision-stage data edits',()=>{
    expect(applicationSectionEditAccess('loan_details',{stage:'Post-Ops',credit_terms_locked:true},['POSTOPS']).editable).toBe(false);
    expect(applicationSectionEditAccess('borrower',{stage:'Credit',credit_terms_locked:true},['CREDIT']).editable).toBe(false);
    expect(applicationSectionEditAccess('borrower',{stage:'Post-Ops',configuration:{application_data_edit_stages:['Application']}},['POSTOPS']).editable).toBe(false);
  });
  it('allows all common data fields to an authorized Credit role before approval, independent of allocation',()=>{
    const record={stage:'Credit',status:'Pending Review',assignee_user_id:8};
    for(const code of ['borrower','co_applicants_guarantors','employment_income','loan_details','product_details','bureau','bank_summary','bank_accounts','communication','psr_business','psr_residence','psr_address']){
      expect(applicationSectionEditAccess(code,record,['CREDIT_MANAGER'],9).editable).toBe(true);
      expect(applicationSectionEditAccess(code,{...record,credit_terms_locked:true},['CREDIT_MANAGER'],9).editable).toBe(false);
      expect(applicationSectionEditAccess(code,record,['SM'],9).editable).toBe(false);
    }
    expect(applicationSectionEditAccess('borrower',{...record,product_configuration:{application_data_edit_stages:['Application']}},['CREDIT_MANAGER'],9).editable).toBe(false);
  });
  it('allows an SM or BM to edit borrower data after return to Application', () => {
    const caseData = {stage: 'Application', sub_stage: 'Application Entry', status: 'In Progress'};
    expect(applicationSectionEditAccess('borrower', caseData, ['SM']).editable).toBe(true);
    expect(applicationSectionEditAccess('borrower', caseData, ['BM']).editable).toBe(true);
  });

  it('blocks a Pre-Ops user even when the case is at the Application step', () => {
    const access = applicationSectionEditAccess('borrower', {
      stage: 'Application', status: 'In Progress',
    }, ['PREOPS']);
    expect(access.editable).toBe(false);
    expect(access.reason).toContain('Only SM or BM users');
  });
});
