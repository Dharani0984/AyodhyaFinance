import {describe, expect, it} from 'vitest';
import {applicationSectionEditAccess} from './applicationSectionAccess';

describe('application section edit access', () => {
  it('blocks borrower edits while the case is in Pre-Ops and explains the return path', () => {
    const access = applicationSectionEditAccess('borrower', {
      stage: 'Pre-Ops', sub_stage: 'Document Scrutiny', status: 'In Progress',
    }, ['PREOPS']);
    expect(access.editable).toBe(false);
    expect(access.reason).toContain('Ask a team manager to return it to Application Entry');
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
