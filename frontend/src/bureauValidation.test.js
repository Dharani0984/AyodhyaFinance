import {describe,expect,it} from 'vitest';
import {validateBureauSection} from './bureauValidation';

const today=new Date(2026,11,13);
const valid={score:'710',active_loans:'0',overdue_amount:'0',report_date:'2026-12-12',analyst_notes:'Reviewed bureau report'};

describe('manual bureau form validation',()=>{
  it('accepts values inside the score, account and overdue limits',()=>{
    expect(validateBureauSection(valid,'COMPLETE',today)).toEqual({});
  });
  it('blocks score and account counts outside their allowed ranges',()=>{
    expect(validateBureauSection({...valid,score:'299',active_loans:'51'},'COMPLETE',today))
      .toMatchObject({score:expect.stringContaining('300'),active_loans:expect.stringContaining('50')});
  });
  it('blocks negative overdue, future report dates and short notes',()=>{
    expect(validateBureauSection({...valid,overdue_amount:'-1',report_date:'2026-12-14',analyst_notes:'short'},'COMPLETE',today))
      .toMatchObject({overdue_amount:expect.stringContaining('0'),report_date:expect.stringContaining('future'),analyst_notes:expect.stringContaining('10')});
  });
  it('allows incomplete draft values but rejects invalid values already entered',()=>{
    expect(validateBureauSection({score:'901'},'DRAFT',today)).toMatchObject({score:expect.any(String)});
    expect(validateBureauSection({},'DRAFT',today)).toEqual({});
  });
});
