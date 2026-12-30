// @vitest-environment jsdom
import React from 'react';
import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import EmployeeAccess from './EmployeeAccess';
import {DraftNavigationProvider,useWorkspaceNavigation} from './DraftNavigation';

const branches=[{id:1,name:'Fixture source',branch_code:'F1'},{id:2,name:'Fixture destination',branch_code:'F2'}];
const data={employees:[{id:10,full_name:'Fixture BM',employee_code:'BM-FIX',status:'active'},{id:11,full_name:'Fixture SM',employee_code:'SM-FIX',status:'active'}],roles:[{id:1,code:'BM'},{id:2,code:'SM'}],assignments:[{user_id:10,role_id:1},{user_id:11,role_id:2}],audit:[]};
const row=name=>within(screen.getByRole('row',{name:new RegExp(name)}));
function Shell({children,onLeave,blocked}){
  const allow=useWorkspaceNavigation();
  return <><button onClick={()=>{if(allow(blocked))onLeave();}}>Leave workspace</button>{children}</>;
}

it('preserves transfer and role-grant drafts on cancelled branch changes and transfer replacement',async()=>{
  const request=vi.fn().mockResolvedValue(data),onBranchChange=vi.fn();
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  try{
    render(<EmployeeAccess branch={1} branches={branches} request={request} onBranchChange={onBranchChange}/>);
    await screen.findByText('Branch assignments (2)');
    fireEvent.change(screen.getByLabelText('Employee',{exact:true}),{target:{value:'11'}});
    fireEvent.change(screen.getByLabelText('Role',{exact:true}),{target:{value:'1'}});
    fireEvent.click(row('Fixture BM').getByRole('button',{name:'Transfer'}));
    fireEvent.change(screen.getByLabelText('Destination branch'),{target:{value:'2'}});
    fireEvent.change(screen.getByLabelText('Transfer reason'),{target:{value:'Fixture transfer reason'}});
    fireEvent.click(row('Fixture SM').getByRole('button',{name:'Transfer'}));
    expect(screen.getByRole('heading',{name:/Transfer Fixture BM/})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Cancel',exact:true}));
    fireEvent.change(screen.getByLabelText('Staff branch'),{target:{value:'2'}});
    expect(screen.getByLabelText('Staff branch').value).toBe('1');
    expect(screen.getByLabelText('Transfer reason').value).toBe('Fixture transfer reason');
    expect(screen.getByLabelText('Employee',{exact:true}).value).toBe('11');
    expect(onBranchChange).not.toHaveBeenCalled();expect(confirm).toHaveBeenCalledTimes(3);
    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByRole('button',{name:'Cancel',exact:true}));
    expect(screen.queryByLabelText('Transfer reason')).toBeNull();
    expect(screen.getByLabelText('Employee',{exact:true}).value).toBe('11');
    fireEvent.change(screen.getByLabelText('Staff branch'),{target:{value:'2'}});
    expect(onBranchChange).toHaveBeenCalledWith(2);
    expect(screen.getByLabelText('Employee',{exact:true}).value).toBe('');
    expect(request.mock.calls.every(([,payload])=>payload===undefined)).toBe(true);
  }finally{confirm.mockRestore();}
});

it('blocks shell departure during a grant and resets only the acknowledged grant',async()=>{
  let complete;
  const request=vi.fn((path,payload)=>payload?new Promise(resolve=>{complete=resolve;}):Promise.resolve(data));
  const onLeave=vi.fn(),blocked=vi.fn(),confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  try{
    render(<DraftNavigationProvider><Shell onLeave={onLeave} blocked={blocked}><EmployeeAccess branch={1} branches={branches} request={request}/></Shell></DraftNavigationProvider>);
    await screen.findByText('Branch assignments (2)');
    fireEvent.change(screen.getByLabelText('Employee',{exact:true}),{target:{value:'11'}});
    fireEvent.change(screen.getByLabelText('Role',{exact:true}),{target:{value:'1'}});
    fireEvent.click(screen.getByRole('button',{name:'Request access'}));
    expect(request).toHaveBeenCalledWith('/branches/1/employee-access',{employee_id:11,role_id:1,grant:true});
    expect(screen.getByLabelText('Staff branch').disabled).toBe(true);
    expect(screen.getByLabelText('Employee',{exact:true}).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:'Leave workspace'}));
    expect(blocked).toHaveBeenCalledOnce();expect(confirm).not.toHaveBeenCalled();
    complete({changed:true});
    await waitFor(()=>expect(screen.getByLabelText('Employee',{exact:true}).disabled).toBe(false));
    expect(screen.getByLabelText('Employee',{exact:true}).value).toBe('');
    fireEvent.click(screen.getByRole('button',{name:'Leave workspace'}));
    expect(onLeave).toHaveBeenCalledOnce();expect(confirm).not.toHaveBeenCalled();
  }finally{confirm.mockRestore();}
});

it('retains transfer input on failed submit and keeps the original request contract',async()=>{
  const request=vi.fn((path,payload)=>payload?Promise.reject(new Error('Fixture request failed')):Promise.resolve(data));
  render(<EmployeeAccess branch={1} branches={branches} request={request}/>);
  await screen.findByText('Branch assignments (2)');
  fireEvent.click(row('Fixture BM').getByRole('button',{name:'Transfer'}));
  fireEvent.change(screen.getByLabelText('Destination branch'),{target:{value:'2'}});
  fireEvent.change(screen.getByLabelText('Transfer reason'),{target:{value:'Fixture transfer reason'}});
  fireEvent.click(screen.getByRole('button',{name:'Submit transfer for approval'}));
  await screen.findByText('Fixture request failed');
  expect(request).toHaveBeenCalledWith('/branches/1/employee-transfer',{employee_id:10,role_id:1,to_branch_id:2,reporting_to_user_id:null,reason:'Fixture transfer reason'});
  expect(screen.getByLabelText('Transfer reason').value).toBe('Fixture transfer reason');
  expect(screen.getByLabelText('Transfer reason').disabled).toBe(false);
});
