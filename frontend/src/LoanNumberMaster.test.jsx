// @vitest-environment jsdom
import React from 'react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import LoanNumberMaster from './LoanNumberMaster.jsx';

afterEach(cleanup);
const master={revision:3,configuration:{products:{PERSONAL_EMPLOYEE:{credit_workspace:{
  loan_number_format:'AF{YY}{SEQ:05d}',loan_number_branch_series:{},loan_number_effective_from:null}}}},pending_versions:[]};

describe('LoanNumberMaster',()=>{
  it('shows default format and submits an effective-dated maker-checker change',async()=>{
    const request=vi.fn().mockResolvedValue(master);
    render(<LoanNumberMaster request={request} session={{role_codes:['SUPER_ADMIN'],employee_id:2}}/>);
    expect(await screen.findByRole('heading',{name:'Loan number formats'})).toBeTruthy();
    expect(screen.getByDisplayValue('AF{YY}{SEQ:05d}')).toBeTruthy();
    await waitFor(()=>expect(screen.getByLabelText(/Effective from/).value).toBe(''));
    fireEvent.change(screen.getByLabelText(/Effective from/),{target:{value:'2027-01-01'}});
    fireEvent.change(screen.getByLabelText('Reason for change'),{target:{value:'New approved series format'}});
    fireEvent.click(screen.getByRole('button',{name:'Submit for approval'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/workflow-master',expect.objectContaining({
      configuration:expect.objectContaining({products:expect.objectContaining({PERSONAL_EMPLOYEE:expect.objectContaining({
        credit_workspace:expect.objectContaining({loan_number_effective_from:'2027-01-01'})})})}),
      change_reason:'New approved series format'}),'PUT'));
  });

  it('does not let the workflow maker approve their own loan-number revision',async()=>{
    const pending={...master.configuration,products:{PERSONAL_EMPLOYEE:{credit_workspace:{
      loan_number_format:'PX{YY}{SEQ:05d}',loan_number_branch_series:{},loan_number_effective_from:null}}}};
    const request=vi.fn().mockResolvedValue({...master,pending_versions:[{
      id:7,revision:4,status:'PENDING_APPROVAL',maker_id:5,configuration:pending,
    }]});
    render(<LoanNumberMaster request={request} session={{role_codes:['SUPER_ADMIN'],employee_id:5}}/>);
    expect(await screen.findByText(/Revision 4 · Maker 5/)).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
  });
});
