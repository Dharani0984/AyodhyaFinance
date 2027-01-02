// @vitest-environment jsdom
import React from 'react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import CreditApprovalWorkspace from './CreditApprovalWorkspace.jsx';

afterEach(cleanup);
const openApproval=()=>fireEvent.click(screen.getByRole('button',{name:'Credit Approval',exact:true}));
const closePopup=()=>fireEvent.click(screen.getByRole('button',{name:'Close details'}));
const data={application_id:1,application_number:'APP-APPROVAL-001',product_name:'Personal / Employee Loan',
  requested_amount:'300000',stage:'Credit',step:'Credit Approval',tat_due_at:'2026-12-14T12:00:00',
  current_approval:{id:1,chain_version:1,role_code:'CREDIT_MANAGER',status:'PENDING',approver_name:'Manager One',started_at:'2026-12-13T10:00:00'},
  current_approval_banner:{role:'Credit Manager',name:'Manager One',since:'2026-12-13T10:00:00',tat_due_at:'2026-12-14T12:00:00'},
  approval_chain:[{id:1,chain_version:1,level_order:1,role_code:'CREDIT_MANAGER',status:'PENDING',approver_name:'Manager One',started_at:'2026-12-13T10:00:00'}],
  appraisals:[{id:1,version:1,created_by:99,recommendation:{amount:'300000',tenure_months:24,annual_rate_pct:'26'}}],
  recommendation:{maker_id:99,decision:'APPROVE',payload:{remarks:'Stable income'}},deviations:[],conditions:[]};

describe('CreditApprovalWorkspace',()=>{
  it('shows hierarchy, terms and loan-number placeholder without issuing a number',async()=>{
    const request=vi.fn().mockResolvedValue({items:[]});
    render(<CreditApprovalWorkspace request={request} applicationId={1} data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
  openApproval();
    expect(await screen.findByRole('heading',{name:'Required approval levels'})).toBeTruthy();
    expect(screen.getByText(/With: Credit Manager, Manager One/)).toBeTruthy();
    expect(screen.getByRole('button',{name:'Approve'})).toBeTruthy();
    closePopup();
    fireEvent.click(screen.getByRole('button',{name:'CAM version 1'}));
    expect(screen.getByRole('link',{name:'Download CAM PDF'}).getAttribute('href')).toContain('/memo.pdf');
    expect(screen.queryByText(/create loan number/i)).toBeNull();
  });

  it('labels only the final authority action as LAN generation', async()=>{
    const request=vi.fn(async(path)=>path==='/los/credit/approval-inbox'?{items:[]}:{status:'APPROVED',loan_number:'AF2600001'});
    render(<CreditApprovalWorkspace request={request} applicationId={1}
      data={{...data,final_approval_role:'CREDIT_MANAGER'}} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
  openApproval();
    const action=await screen.findByRole('button',{name:'Approve and generate LAN'});
    expect(action.disabled).toBe(true);
    expect(action.title).toBe('Enter approval remarks');
    fireEvent.change(screen.getByLabelText('Approval remarks'),{target:{value:'Terms verified'}});
    fireEvent.click(action);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/1/final-approval',expect.objectContaining({decision:'APPROVE'}),'POST'));
  });

  it('blocks the CAM maker from approving their own case',async()=>{
    render(<CreditApprovalWorkspace request={vi.fn().mockResolvedValue({items:[]})} applicationId={1} data={data}
      session={{role_codes:['CREDIT_MANAGER'],employee_id:99}}/>);
  openApproval();
    expect(await screen.findByText(/prepared the CAM or recommendation/)).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
  });

  it('posts an approval action and reports forwarding without issuing a loan number',async()=>{
    const request=vi.fn(async(path,payload)=>path==='/los/credit/approval-inbox'?{items:[]}:{status:'FORWARDED',next_role:'REGIONAL_CREDIT'});
    render(<CreditApprovalWorkspace request={request} applicationId={1} data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
  openApproval();
    fireEvent.change(await screen.findByLabelText('Approval remarks'),{target:{value:'Reviewed terms'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/1/final-approval',expect.objectContaining({decision:'APPROVE',comment:'Reviewed terms'}),'POST'));
    expect(await screen.findByText(/Sent to Regional Credit Head/)).toBeTruthy();
  });

  it('shows a completed approval as frozen read-only history with its generated loan number',async()=>{
    const completed={...data,stage:'Pre-Sanction',step:'Conditions Review',decision_locked_at:'2026-12-13T12:00:00',
      current_approval:null,approval_chain:[{...data.approval_chain[0],status:'APPROVED',decision:'APPROVE',decided_at:'2026-12-13T12:00:00'}],
      loan_number:{loan_number:'AF2600123',status:'ACTIVE'},
      final_approval:{payload:{validity_days:30,cam_version:1,conditions:[]}}};
    render(<CreditApprovalWorkspace request={vi.fn().mockResolvedValue({items:[]})} applicationId={1} data={completed}
      session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
    expect(screen.queryByText('Credit decision is frozen. Loan number: AF2600123.')).toBeNull();
    expect(screen.getByText(/Loan AF2600123/).closest('.credit-ribbon-scroll')).toBeTruthy();
    openApproval();
    expect(await screen.findByText('Credit decision is frozen. Loan number: AF2600123.')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
    closePopup();
    fireEvent.click(screen.getByRole('button',{name:'Approved decision'}));
    expect(screen.getByText('30 days')).toBeTruthy();
  });
});

it('never turns a failed delegation options request into an approval retry',async()=>{
  const request=vi.fn(async path=>{
    if(path.includes('/approval-delegates'))throw Error('Options unavailable');
    return {items:[]};
  });
  render(<CreditApprovalWorkspace request={request} applicationId={1} data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
  openApproval();
  fireEvent.change(await screen.findByLabelText('Approval remarks'),{target:{value:'Reviewed terms'}});
  fireEvent.click(screen.getByRole('button',{name:'Set a dated delegation'}));
  expect(await screen.findByText(/Delegate options could not be loaded/)).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Retry',exact:true})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Close delegation'}));
  fireEvent.click(screen.getByRole('button',{name:'Set a dated delegation'}));
  await waitFor(()=>expect(request.mock.calls.filter(([path])=>path.includes('/approval-delegates'))).toHaveLength(2));
  expect(request.mock.calls.some(([path])=>path.endsWith('/final-approval'))).toBe(false);
});

it('requires a fresh case check after an uncertain decision rather than retrying a write',async()=>{
  const onUpdated=vi.fn().mockResolvedValue(undefined);
  const request=vi.fn(async path=>{if(path.endsWith('/final-approval'))throw Error('Response unavailable');return {items:[]};});
  render(<CreditApprovalWorkspace request={request} applicationId={1} data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}} onUpdated={onUpdated}/>);
  openApproval();
  fireEvent.change(await screen.findByLabelText('Approval remarks'),{target:{value:'Reviewed terms'}});
  fireEvent.click(screen.getByRole('button',{name:'Approve'}));
  const refresh=await screen.findByRole('button',{name:'Refresh case'});
  const approve=screen.getByRole('button',{name:'Approve'});
  expect(approve.disabled).toBe(true);
  expect(document.getElementById(approve.getAttribute('aria-describedby')).textContent).toMatch(/Refresh the case/);
  fireEvent.click(refresh);
  await waitFor(()=>expect(approve.disabled).toBe(false));
  expect(onUpdated).toHaveBeenCalledTimes(1);
  expect(request.mock.calls.filter(([path])=>path.endsWith('/final-approval'))).toHaveLength(1);
});

it('blocks invalid decision remarks, days, and absent active rejection reason',async()=>{
  const request=vi.fn().mockResolvedValue({items:[]});
  render(<CreditApprovalWorkspace request={request} applicationId={1} data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}} rejectionOptions={[{code:'P',label:'Policy reason'}]}/>);
  openApproval();
  const approve=await screen.findByRole('button',{name:'Approve'});
  const reject=screen.getByRole('button',{name:'Reject'});
  const explain=button=>document.getElementById(button.getAttribute('aria-describedby')).textContent;
  fireEvent.change(screen.getByLabelText('Approval remarks'),{target:{value:' x '}});
  expect(explain(approve)).toMatch(/two characters/);
  fireEvent.change(screen.getByLabelText('Approval remarks'),{target:{value:'Reviewed terms'}});
  fireEvent.change(screen.getByLabelText('Sanction validity (days)'),{target:{value:'1.5'}});
  expect(explain(approve)).toMatch(/whole-number/);
  fireEvent.change(screen.getByLabelText('Sanction validity (days)'),{target:{value:'30'}});
  expect(approve.disabled).toBe(false);
  expect(explain(reject)).toMatch(/active rejection reason/);
  fireEvent.change(screen.getByLabelText('Rejection reason'),{target:{value:'P'}});
  expect(reject.disabled).toBe(false);
});

it('keeps the branch-specific role and terminal state read-only',async()=>{
  const request=vi.fn().mockResolvedValue({items:[]});
  const props={request,applicationId:1,session:{role_codes:['CREDIT_MANAGER'],employee_id:7}};
  const {rerender}=render(<CreditApprovalWorkspace {...props} data={{...data,roles:['CREDIT']}}/>);
  openApproval();
  expect((await screen.findAllByText(/read-only for your role/)).length).toBeGreaterThan(0);
  expect(screen.queryByLabelText('Approval remarks')).toBeNull();
  for(const status of ['Lapsed','Completed','Declined']){
    rerender(<CreditApprovalWorkspace {...props} data={{...data,status}}/>);
  openApproval();
    expect(screen.getByText(/not the active approval step/)).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
  }
});

it('blocks repeat approval for the submitted level while waiting for new server state',async()=>{
  const request=vi.fn(async path=>path.endsWith('/final-approval')?{status:'FORWARDED',next_role:'REGIONAL_CREDIT'}:{items:[]});
  render(<CreditApprovalWorkspace request={request} applicationId={1} data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
  openApproval();
  fireEvent.change(await screen.findByLabelText('Approval remarks'),{target:{value:'Reviewed terms'}});
  fireEvent.click(screen.getByRole('button',{name:'Approve'}));
  await screen.findByText(/Sent to Regional Credit Head/);
  expect(screen.getByRole('button',{name:'Approve'}).disabled).toBe(true);
  expect(request.mock.calls.filter(([path])=>path.endsWith('/final-approval'))).toHaveLength(1);
});

it('shows the assigned analyst the approval chain without requesting an unauthorized inbox',async()=>{
  const request=vi.fn().mockRejectedValue(Object.assign(new Error('Credit Approval inbox access denied'),{status:403}));
  render(<CreditApprovalWorkspace request={request} applicationId={1}
    data={{...data,roles:['CREDIT_ANALYST']}} session={{role_codes:['CREDIT_ANALYST'],employee_id:99}}/>);
  openApproval();
  expect(await screen.findByRole('heading',{name:'Required approval levels'})).toBeTruthy();
  expect(screen.getByText(/waiting for Credit Manager/)).toBeTruthy();
  expect(screen.queryByRole('heading',{name:'Waiting for my approval'})).toBeNull();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(request).not.toHaveBeenCalled();
});

it('keeps the authorized manager inbox and clears it when switching to an analyst',async()=>{
  const request=vi.fn(async()=>({items:[{id:2,application_number:'APP-INBOX-002',role_code:'CREDIT_MANAGER',requested_amount:'50000'}]}));
  const {rerender}=render(<CreditApprovalWorkspace request={request} applicationId={1}
    data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
  fireEvent.click(screen.getByRole('button',{name:'Waiting for my approval'}));
  expect(await screen.findByText('APP-INBOX-002')).toBeTruthy();
  expect(request).toHaveBeenCalledWith('/los/credit/approval-inbox');
  rerender(<CreditApprovalWorkspace request={request} applicationId={1}
    data={{...data,roles:['CREDIT_ANALYST']}} session={{role_codes:['CREDIT_ANALYST'],employee_id:99}}/>);
  openApproval();
  expect(screen.queryByText('APP-INBOX-002')).toBeNull();
  expect(screen.queryByRole('heading',{name:'Waiting for my approval'})).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});
