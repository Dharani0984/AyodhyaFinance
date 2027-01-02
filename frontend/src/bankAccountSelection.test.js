import {describe,it,expect} from 'vitest';
import {chooseBankAccount,validBankSelection} from './bankAccountSelection';
describe('Bank account selection',()=>{
 it('pairs both choices, clears other rows and sorts the selected account first',()=>{
  const rows=[{bank_name:'A',primary_account:'Yes',amount_to_be_credited:'Yes'},{bank_name:'B'}];
  const result=chooseBankAccount(rows,1,'Yes');
  expect(result).toEqual([{bank_name:'B',primary_account:'Yes',amount_to_be_credited:'Yes'},{bank_name:'A',primary_account:'No',amount_to_be_credited:'No'}]);
  expect(validBankSelection(result)).toBe(true);
  expect(rows[0].primary_account).toBe('Yes');
 });
 it('rejects inconsistent saved values without altering them',()=>{
  expect(validBankSelection([{primary_account:'Yes',amount_to_be_credited:'No'}])).toBe(false);
  expect(validBankSelection([{primary_account:'Yes',amount_to_be_credited:'Yes'},{primary_account:'Yes',amount_to_be_credited:'Yes'}])).toBe(false);
 });
 it('clears both choices together',()=>{
  expect(chooseBankAccount([{primary_account:'Yes',amount_to_be_credited:'Yes'}],0,'No')).toEqual([{primary_account:'No',amount_to_be_credited:'No'}]);
 });
});
