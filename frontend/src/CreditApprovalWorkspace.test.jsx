// @vitest-environment jsdom
import React from 'react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import CreditApprovalWorkspace from './CreditApprovalWorkspace.jsx';

afterEach(cleanup);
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
    expect(await screen.findByRole('heading',{name:'Required approval levels'})).toBeTruthy();
    expect(screen.getByText(/With: Credit Manager, Manager One/)).toBeTruthy();
    expect(screen.getByRole('link',{name:'Download CAM PDF'}).getAttribute('href')).toContain('/memo.pdf');
    expect(screen.getByRole('button',{name:'Approve'})).toBeTruthy();
    expect(screen.queryByText(/create loan number/i)).toBeNull();
  });

  it('labels only the final authority action as LAN generation', async()=>{
    const request=vi.fn(async(path)=>path==='/los/credit/approval-inbox'?{items:[]}:{status:'APPROVED',loan_number:'AF2600001'});
    render(<CreditApprovalWorkspace request={request} applicationId={1}
      data={{...data,final_approval_role:'CREDIT_MANAGER'}} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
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
    expect(await screen.findByText(/prepared the CAM or recommendation/)).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
  });

  it('posts an approval action and reports forwarding without issuing a loan number',async()=>{
    const request=vi.fn(async(path,payload)=>path==='/los/credit/approval-inbox'?{items:[]}:{status:'FORWARDED',next_role:'REGIONAL_CREDIT'});
    render(<CreditApprovalWorkspace request={request} applicationId={1} data={data} session={{role_codes:['CREDIT_MANAGER'],employee_id:7}}/>);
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
    expect(await screen.findByText('Credit decision is frozen. Loan number: AF2600123.')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
    expect(screen.getByText('30 days')).toBeTruthy();
  });
});
