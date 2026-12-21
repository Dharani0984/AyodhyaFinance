import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import AllocationOverview from './AllocationOverview.jsx';

const manager={allocation_manager:true,employee_id:90,role_codes:['PREOPS']};
const sample={branches:[{id:5,name:'Hyderabad',branch_code:'HYD'}],teams:[{id:3,name:'Pre-Ops Team'}],workload:[{member_id:7,user_id:1,name:'Pre-Ops A',employee_code:'PREOPS001',team_id:3,team:'Pre-Ops Team',open_cases:2,tat_breaches:1,capacity:20,availability:'Available'}],cases:[{application_id:4,application_number:'APP-4',stage:'Pre-Ops',team_id:3,team_name:'Pre-Ops Team',assigned_user:'Pre-Ops A',assigned_user_id:1,employee_code:'PREOPS001',assignment_status:'OPEN',case_status:'Submitted',requested_amount:300000,product:'PERSONAL_EMPLOYEE',age_hours:2,tat_left_hours:22,tat_status:'ON_TRACK',candidates:[{user_id:2,name:'Pre-Ops B',open_cases:1,availability:'Available'}],excluded_candidates:[{user_id:3,name:'Pre-Ops C',reason:'Conflict on case'}]}],alerts:[]};

describe('Allocation overview',()=>{
 it('shows team workload and assigned case details',async()=>{
  const request=vi.fn().mockResolvedValue(sample);
  render(<AllocationOverview request={request} session={manager}/>);
  fireEvent.click(await screen.findByRole('tab',{name:'Assigned'}));
  expect(await screen.findByText('APP-4')).toBeTruthy();
  expect(screen.getByText('Pre-Ops Team')).toBeTruthy();
  expect(screen.getByText(/Conflict on case/)).toBeTruthy();
  fireEvent.click(screen.getByRole('tab',{name:'Workload'}));
  expect(screen.getByText('TAT breaches')).toBeTruthy();
  expect(screen.getByRole('table').textContent).toContain('Pre-Ops A');
 });
 it('filters by a named branch and exposes overdue counts',async()=>{
  const request=vi.fn().mockResolvedValue({...sample,cases:[{...sample.cases[0],branch_name:'Hyderabad',customer_name:'Practice Customer',tat_status:'BREACHED'}]});
  render(<AllocationOverview request={request} session={manager}/>);
  fireEvent.click(await screen.findByRole('tab',{name:'Overdue'}));
  expect(screen.getByText('APP-4')).toBeTruthy();
  expect(screen.getByText(/Practice Customer · Hyderabad/)).toBeTruthy();
  const branch=screen.getByRole('combobox',{name:'Branch'});
  expect(branch.textContent).toContain('Hyderabad');
  fireEvent.change(branch,{target:{value:'5'}});
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/allocation/queue?branch_id=5'));
 });
 it('shows a friendly error and retries the failed request',async()=>{
  const request=vi.fn().mockRejectedValueOnce(new Error('service unavailable')).mockResolvedValueOnce({...sample,cases:[],workload:[]});
  render(<AllocationOverview request={request} session={manager}/>);
  expect(await screen.findByText(/service unavailable/i)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Retry'}));
  await waitFor(()=>expect(request).toHaveBeenCalledTimes(2));
  expect(await screen.findByText('No unassigned cases match these filters.')).toBeTruthy();
 });
 it('offers only eligible owning-team members and requires the server to accept the assignment',async()=>{
  const request=vi.fn().mockResolvedValueOnce({...sample,cases:[{...sample.cases[0],assigned_user_id:null,assigned_user:null,assignment_status:'UNASSIGNED'}]})
    .mockResolvedValueOnce({status:'ASSIGNED'}).mockResolvedValue({...sample,cases:[]});
  render(<AllocationOverview request={request} session={manager}/>);
  const select=await screen.findByRole('combobox',{name:'Assign APP-4 to'});
  expect([...select.options].map(option=>option.textContent).join(' ')).toContain('Pre-Ops B');
  expect([...select.options].map(option=>option.textContent).join(' ')).not.toContain('Pre-Ops C');
  fireEvent.change(select,{target:{value:'2'}});
  fireEvent.click(screen.getByRole('button',{name:'Assign'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/allocation/assign/4',{user_id:2,reason:null,mode:'MANUAL'}));
 });
 it('explains why an unavailable recorded workflow owner cannot be replaced',async()=>{
  const request=vi.fn().mockResolvedValue({...sample,cases:[{...sample.cases[0],stage:'Disbursal',
    workflow_owner_id:1,assigned_user_id:null,assigned_user:null,assignment_status:'UNASSIGNED',candidates:[]}]});
  render(<AllocationOverview request={request} session={manager}/>);
  expect(await screen.findByText(/Restore their approved branch role or team access/)).toBeTruthy();
  expect(screen.getByRole('button',{name:'Assign',exact:true}).disabled).toBe(true);
 });
 it('shows the dev-only seeded user switch for Super Admin and enters the returned session',async()=>{
  const request=vi.fn((path)=>path==='/view-as/users'?Promise.resolve({items:[{id:5,employee_code:'PREOPS001',full_name:'Pre-Ops A'}]}):path==='/view-as/start'?Promise.resolve({employee_id:5,employee_code:'PREOPS001'}):Promise.resolve({...sample,cases:[],workload:[]}));
  const onViewAs=vi.fn();
  render(<AllocationOverview request={request} session={{role_codes:['SUPER_ADMIN']}} onViewAs={onViewAs}/>);
  const select=await screen.findByRole('combobox',{name:'Choose test user'});
  fireEvent.change(select,{target:{value:'5'}});
  fireEvent.click(screen.getByRole('button',{name:'Open user view'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/view-as/start',{user_id:5}));
  await waitFor(()=>expect(onViewAs).toHaveBeenCalledWith(expect.objectContaining({employee_code:'PREOPS001'})));
 });
});
