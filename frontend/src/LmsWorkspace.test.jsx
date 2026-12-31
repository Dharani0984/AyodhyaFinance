import React from 'react';
import {render, screen, fireEvent, waitFor} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';
import {workspaceModule, scopedSession} from './moduleWorkspace';
import LmsWorkspace from './LmsWorkspace';

const session={employee_id:11, employee_code:'TEST-LMS',full_name:'Test Employee',
  modules:['LMS'],module_access:{LMS:{role_codes:['LMS_COLLECTION_EXECUTIVE'],branch_ids:[2]}},
  branches:[1,2],branch_options:[{id:1,name:'LOS branch'},{id:2,name:'LMS branch'}]};
const workspace={branches:[{id:2,name:'LMS branch'}],role_codes:['LMS_COLLECTION_EXECUTIVE'],
  summary:{live_accounts:0,test_accounts:1,boarding_issues:1}};
const account={application_id:21,application_number:'APP-TEST',loan_number:'AF2600021',customer_number:'CUST21',borrower_name:'Synthetic borrower',
  branch_id:2,product_code:'PERSONAL_LOAN',gross_principal:'10000.00',net_disbursal:'9500.00',simulated:true};
const detail={...account,annual_interest_rate:'30',tenure_months:12,utr:'MOCK-21',
  parties:[{role:'borrower',name:'Synthetic borrower'},{role:'guarantor',name:'Synthetic guarantor'}],
  repayment_schedule:[{period:1,payment:'1000',principal:'800',interest:'200',balance:'9200'}]};

const ledger={simulated:true,opening_principal:'10000.00',net_disbursal:'9500.00',deducted_fees:'500.00',
 calendar_status:'CALCULATED',calendar_message:'Due dates use the approved disbursement-anniversary rule; short months use their final day.',
 entries:[{type:'PRINCIPAL_OPENING',effective_date:'2026-12-31',reference:'MOCK-21',principal_debit:'10000.00',principal_credit:'0.00',balance_after_entry:'10000.00'}],
 scheduled_principal:'10000',scheduled_interest:'1200',scheduled_payment:'11200',principal_rounding_difference:'0.00',
 instalments:[{period:1,due_date:'2027-01-31',payment:'1000',principal:'800',interest:'200',balance:'9200'}]};

function api(path){
  if(path.startsWith('/lms/workspace'))return Promise.resolve(workspace);
  if(path==='/lms/accounts/21/ledger')return Promise.resolve(ledger);
  if(path==='/lms/accounts/21')return Promise.resolve(detail);
  if(path.startsWith('/lms/accounts?'))return Promise.resolve({items:[account],total:1,page_size:25});
  if(path.startsWith('/lms/boarding-issues'))return Promise.resolve({items:[{application_id:22,application_number:'APP-22',branch_id:2,reason:'Complete the post-disbursement documents in LOS.'}],total:1,page_size:25});
  return Promise.reject(new Error('Unexpected request'));
}

describe('LMS module workspace',()=>{
  it('selects LMS-only automatically, and scopes a mixed workspace',()=>{
    expect(workspaceModule(session,null)).toBe('LMS');
    expect(workspaceModule({...session,modules:['LOS']},'lms')).toBe('LOS');
    expect(workspaceModule({...session,modules:[]},'lms')).toBe(null);
    expect(workspaceModule({employee_id:1},null)).toBe('LOS');
    expect(scopedSession(session,'LMS').branches).toEqual([2]);
    expect(scopedSession(session,'LMS').role_codes).toEqual(['LMS_COLLECTION_EXECUTIVE']);
  });
  it('shows actual counts, scoped branch, list, immutable account detail and schedule',async()=>{
    const request=vi.fn(api);
    render(<LmsWorkspace session={session} request={request} onSignOut={()=>{}}/>);
    expect(await screen.findByText('Workspace access')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Switch to LOS'})).toBeNull();
    expect(screen.queryByText('LOS branch')).toBeNull();
    fireEvent.change(screen.getByRole('combobox',{name:'LMS branch'}),{target:{value:'2'}});
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/lms/workspace?branch_id=2'));
    fireEvent.click(await screen.findByRole('button',{name:/Test accounts/}));
    expect(await screen.findByRole('heading',{name:'Loan account list'})).toBeTruthy();
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/lms/accounts?branch_id=2&page=1&mode=TEST'));
    fireEvent.change(screen.getByRole('combobox',{name:'Loan account mode'}),{target:{value:'ALL'}});
    expect(await screen.findByText('TEST · Boarded')).toBeTruthy();
    fireEvent.change(screen.getByRole('textbox',{name:'Search loan accounts'}),{target:{value:'AF2600021'}});
    fireEvent.click(screen.getByRole('button',{name:'Search'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/lms/accounts?branch_id=2&page=1&search=AF2600021'));
    fireEvent.click(await screen.findByRole('button',{name:'View AF2600021'}));
    expect(await screen.findByText('Issued repayment schedule')).toBeTruthy();
    expect(screen.getByText(/Synthetic guarantor/)).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Collect payment'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Back to list'}));
    expect(await screen.findByRole('heading',{name:'Loan account list'})).toBeTruthy();
  });
  it('opens the principal ledger and shows the approved calendar without claiming current outstanding',async()=>{
    const request=vi.fn(api);
    render(<LmsWorkspace session={session} request={request}/>);
    fireEvent.click(await screen.findByRole('button',{name:/Test accounts/}));
    fireEvent.click(await screen.findByRole('button',{name:'View AF2600021'}));
    fireEvent.click(await screen.findByRole('button',{name:'Loan ledger'}));
    expect(await screen.findByRole('heading',{name:'Principal ledger'})).toBeTruthy();
    expect(screen.getByText('31-01-2027')).toBeTruthy();
    expect(screen.getByText('Current outstanding')).toBeTruthy();
    expect(screen.getAllByText('Not available')).toHaveLength(2);
    expect(screen.getByText(/approved disbursement-anniversary rule/)).toBeTruthy();
    expect(request).toHaveBeenCalledWith('/lms/accounts/21/ledger');
    fireEvent.click(screen.getByRole('button',{name:'Overview'}));
    expect(screen.getByRole('heading',{name:'Issued repayment schedule'})).toBeTruthy();
  });
  it('shows a safe error and retries the ledger without losing the loan selection',async()=>{
    let fail=true;
    const request=vi.fn(path=>path.endsWith('/ledger')&&fail?Promise.reject(new Error('Opening principal evidence is missing.')):api(path));
    render(<LmsWorkspace session={session} request={request}/>);
    fireEvent.click(await screen.findByRole('button',{name:/Test accounts/}));
    fireEvent.click(await screen.findByRole('button',{name:'View AF2600021'}));
    fireEvent.click(await screen.findByRole('button',{name:'Loan ledger'}));
    expect((await screen.findByRole('alert')).textContent).toContain('Opening principal evidence is missing.');
    fail=false;fireEvent.click(screen.getByRole('button',{name:'Retry ledger'}));
    expect(await screen.findByRole('heading',{name:'Principal ledger'})).toBeTruthy();
  });
  it('shows retry on access failure and authorized module switching',async()=>{
    const request=vi.fn().mockRejectedValueOnce(new Error('LMS module access is not assigned.')).mockImplementation(api);
    const onSwitchLos=vi.fn();
    render(<LmsWorkspace session={{...session,modules:['LOS','LMS']}} request={request} onSwitchLos={onSwitchLos}/>);
    expect((await screen.findByRole('alert')).textContent).toContain('LMS module access is not assigned.');
    fireEvent.click(screen.getByRole('button',{name:'Retry'}));
    expect(await screen.findByText('Workspace access')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Switch to LOS'}));
    expect(onSwitchLos).toHaveBeenCalledOnce();
  });
  it('shows blocked evidence and retries read-only list errors',async()=>{
    const request=vi.fn(path=>path.startsWith('/lms/boarding-issues')?Promise.reject(new Error('LMS temporarily unavailable')):api(path));
    render(<LmsWorkspace session={session} request={request}/>);
    await screen.findByText('Workspace access');
    fireEvent.click(screen.getByRole('button',{name:'Boarding issues'}));
    expect((await screen.findByRole('alert')).textContent).toContain('LMS temporarily unavailable');
    request.mockImplementation(api);
    fireEvent.click(screen.getByRole('button',{name:'Retry'}));
    expect(await screen.findByText('Complete the post-disbursement documents in LOS.')).toBeTruthy();
    expect(request.mock.calls.every(([path])=>path.startsWith('/lms/'))).toBeTruthy();
  });
});
