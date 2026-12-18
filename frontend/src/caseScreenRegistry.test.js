import {describe, expect, it} from 'vitest';
import {CASE_SCREEN_REGISTRY, defaultCaseDetailScreen, resolveCaseScreen} from './caseScreenRegistry.js';

describe('case workflow screen registry',()=>{
  it('routes every configured case tab to a registered screen',()=>{
    for(const key of ['Borrower','Guarantor','PSR','Bureau','Bank summary','Deviation','Query','Stage','Financial','Agreement','Disbursal','QC','Rejected Docs','TAT','Custom'])
      expect(resolveCaseScreen(key)).toBe(CASE_SCREEN_REGISTRY[key]);
    expect(resolveCaseScreen('Unknown workflow tab')).toBeNull();
  });
  it('keeps Query registered as a case tab',()=>expect(CASE_SCREEN_REGISTRY.Query).toBe('Query'));
  it('opens the Credit workspace when a Credit case is opened',()=>{
    for (const stage of ['Pre-Ops','Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal']) {
      expect(defaultCaseDetailScreen(stage,'Deviation')).toBe('Stage');
      expect(defaultCaseDetailScreen(stage)).toBe('Stage');
    }
    expect(defaultCaseDetailScreen('Application','Borrower')).toBe('Borrower');
  });
});
