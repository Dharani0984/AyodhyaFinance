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
    expect(applicationSectionEditAccess('borrower',{stage:'Credit'},['CREDIT']).editable).toBe(false);
    expect(applicationSectionEditAccess('borrower',{stage:'Post-Ops',configuration:{application_data_edit_stages:['Application']}},['POSTOPS']).editable).toBe(false);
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

it('lets an authorized officer edit an unallocated or differently allocated case only in role-based mode',()=>{
  const row={stage:'Pre-Ops',status:'In Progress',assignee_user_id:99,allocation_required:false};
  expect(applicationSectionEditAccess('borrower',row,['PREOPS'],5).editable).toBe(true);
  expect(applicationSectionEditAccess('borrower',row,['POSTOPS'],5).editable).toBe(false);
  expect(applicationSectionEditAccess('borrower',{...row,allocation_required:true},['PREOPS'],5).editable).toBe(false);
});
