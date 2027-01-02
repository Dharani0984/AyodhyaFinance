import {describe,it,expect} from 'vitest';
import {requiresCustomerEditOtp} from './CustomerEditOtp.jsx';

describe('customer correction OTP prompt',()=>{
  for(const stage of ['Application','Pre-Ops','Post-Ops'])it('requires verification for saved corrections in '+stage,()=>{
    const record={stage,customer_edit_otp_mode:'TEST'};
    expect(requiresCustomerEditOtp(record,'borrower',{full_name:'Old'},{full_name:'New'})).toBe(true);
    expect(requiresCustomerEditOtp(record,'borrower',{}, {full_name:'New'})).toBe(false);
    expect(requiresCustomerEditOtp(record,'borrower',{full_name:'Old'},{full_name:'Old'})).toBe(false);
  });
  it('does not prompt for workflow evidence or an unconfigured feature',()=>{
    expect(requiresCustomerEditOtp({stage:'Credit',customer_edit_otp_mode:'TEST'},'borrower',{name:'Old'},{name:'New'})).toBe(false);
    expect(requiresCustomerEditOtp({stage:'Application',customer_edit_otp_mode:'OFF'},'borrower',{name:'Old'},{name:'New'})).toBe(false);
    expect(requiresCustomerEditOtp({stage:'Post-Ops',customer_edit_otp_mode:'TEST'},'agreement',{x:1},{x:2})).toBe(false);
  });
});
