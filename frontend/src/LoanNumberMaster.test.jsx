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

it('protects unsaved formats on product switching and refresh without carrying the old reason',async()=>{
  const two={...master,configuration:{products:{...master.configuration.products,HOUSING:{credit_workspace:{loan_number_format:'HL{YY}{SEQ:05d}'}}}}};
  const request=vi.fn().mockResolvedValue(two);
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  try{
    render(<LoanNumberMaster request={request} session={{role_codes:['SUPER_ADMIN'],employee_id:5}}/>);
    const product=await screen.findByLabelText('Product');
    const format=screen.getByLabelText(/Default format/),reason=screen.getByLabelText('Reason for change');
    expect(product.value).toBe('HOUSING');
    fireEvent.change(format,{target:{value:'FIXTURE{YY}{SEQ:05d}'}});
    fireEvent.change(reason,{target:{value:'Unsaved fixture'}});
    fireEvent.change(product,{target:{value:'PERSONAL_EMPLOYEE'}});
    expect(product.value).toBe('HOUSING');expect(format.value).toBe('FIXTURE{YY}{SEQ:05d}');
    fireEvent.click(screen.getByRole('button',{name:'Refresh'}));expect(request).toHaveBeenCalledTimes(1);
    confirm.mockReturnValue(true);
    fireEvent.change(product,{target:{value:'PERSONAL_EMPLOYEE'}});
    expect(format.value).toBe('AF{YY}{SEQ:05d}');expect(reason.value).toBe('');
    expect(confirm).toHaveBeenCalledTimes(3);
    fireEvent.change(format,{target:{value:'TEMP'}});
    fireEvent.change(format,{target:{value:'AF{YY}{SEQ:05d}'}});
    fireEvent.click(screen.getByRole('button',{name:'Refresh'}));
    await waitFor(()=>expect(request).toHaveBeenCalledTimes(2));
    expect(confirm).toHaveBeenCalledTimes(3);
    expect(request.mock.calls.every(([, ,method])=>!method)).toBe(true);
  }finally{confirm.mockRestore();}
});

it('keeps a failed save draft and blocks competing actions until the write completes',async()=>{
  let reject;
  const request=vi.fn((path,payload,method)=>method==='PUT'?new Promise((_,fail)=>{reject=fail;}):Promise.resolve(master));
  render(<LoanNumberMaster request={request} session={{role_codes:['SUPER_ADMIN'],employee_id:5}}/>);
  const format=await screen.findByLabelText(/Default format/);
  fireEvent.change(format,{target:{value:'FIXTURE{YY}{SEQ:05d}'}});
  fireEvent.change(screen.getByLabelText('Reason for change'),{target:{value:'Fixture reason'}});
  fireEvent.click(screen.getByRole('button',{name:'Submit for approval'}));
  expect(format.disabled).toBe(true);
  expect(screen.getByRole('button',{name:'Refresh'}).disabled).toBe(true);
  reject(new Error('Fixture save failed'));
  await screen.findByText('Fixture save failed');
  expect(format.value).toBe('FIXTURE{YY}{SEQ:05d}');expect(format.disabled).toBe(false);
});
