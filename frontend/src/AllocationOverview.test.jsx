import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import AllocationOverview from './AllocationOverview.jsx';

describe('Allocation overview',()=>{
 it('shows stage ownership and workload from the read-only overview',async()=>{
  const request=vi.fn().mockResolvedValue({workload:[{user_id:1,name:'Pre-Ops A',employee_code:'PREOPS001',weighted_open_cases:2}],cases:[{application_id:4,application_number:'APP-4',stage:'Pre-Ops',team_name:'Pre-Ops Team',assigned_user:'Pre-Ops A',employee_code:'PREOPS001',assignment_status:'OPEN',case_status:'Submitted'}],alerts:[]});
  render(<AllocationOverview request={request}/>);
  expect(await screen.findByText('APP-4')).toBeTruthy();
  expect(screen.getByText('Pre-Ops Team')).toBeTruthy();
  expect(screen.getAllByText('Pre-Ops A').length).toBe(2);
 });
 it('shows a friendly error and retries the failed request',async()=>{
  const request=vi.fn().mockRejectedValueOnce(new Error('service unavailable')).mockResolvedValueOnce({workload:[],cases:[],alerts:[]});
  render(<AllocationOverview request={request}/>);
  expect(await screen.findByText(/service unavailable/i)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Retry'}));
  await waitFor(()=>expect(request).toHaveBeenCalledTimes(2));
  expect(await screen.findByText('No cases are available in the allocation view.')).toBeTruthy();
 });
});
