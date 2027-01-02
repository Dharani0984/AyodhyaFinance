// @vitest-environment jsdom
import {describe,expect,it} from 'vitest';
import {salaryAccountChoice,salaryAccountSaveValue} from './salaryAccount.js';
import {readSection} from './useEntryDraft.js';

describe('salary bank account flag',()=>{
  it.each([true,1,'true','1','Yes','YES',' yes '])('shows %s as Yes',value=>{
    expect(salaryAccountChoice(value)).toBe('Yes');
  });
  it.each([false,0,'false','0','No','NO'])('shows %s as No',value=>{
    expect(salaryAccountChoice(value)).toBe('No');
  });
  it.each([null,undefined,'',' ',2,'unknown'])('does not treat %s as affirmative',value=>{
    expect(salaryAccountChoice(value)).toBe('');
  });
  it('preserves unchanged stored values across both forms without falsely dirtying approval data',()=>{
    expect(salaryAccountSaveValue('Yes',true)).toBe(true);
    expect(salaryAccountSaveValue(true,'Yes')).toBe('Yes');
    expect(salaryAccountSaveValue('No',false)).toBe(false);
    expect(salaryAccountSaveValue('No',true)).toBe('No');
    expect(salaryAccountSaveValue('Yes',false)).toBe('Yes');
    expect(salaryAccountSaveValue('Yes',undefined)).toBe('Yes');
    expect(salaryAccountSaveValue('',true)).toBe('');
  });
  it('submits the intake checkbox without losing the prior affirmative flag',()=>{
    const form=document.createElement('form');
    form.innerHTML='<input name="salary_account" type="checkbox" checked value="true">';
    expect(readSection(form,'employment_income',{salary_account:'Yes'})).toEqual({salary_account:'Yes'});
    form.querySelector('input').checked=false;
    expect(readSection(form,'employment_income',{salary_account:'Yes'})).toEqual({salary_account:false});
  });
});
