// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import PostSanctionWorkspace from './PostSanctionWorkspace';

afterEach(cleanup);
const terms={amount:'450000',tenure_months:24,annual_interest_rate:'24'};
const decision={id:19,approval_type:'SANCTION',status:'PENDING',maker_id:11,proposed:terms};
const base={application_id:13,application_number:'HYDERABAD-PL-1',branch_id:5,actor_id:11,roles:['SANCTION'],
  stage:'Sanction',sub_stage:'Sanction Decision',status:'Pending Review',approved_credit_terms:terms,
  state:{step_state:{}},approvals:[],flow:{stages:[{label:'Sanction',steps:[
    {label:'Sanction Decision',owner_role:'SANCTION'}, {label:'Sanction Order + KFS',owner_role:'SANCTION'},
    {label:'Customer Acceptance',owner_role:'SANCTION'}]}]}};
function workspace(record,step='Sanction Decision',onNavigateStep=vi.fn()){
  const request=vi.fn(async(path,payload)=>{
    if(payload)return {status:'APPROVED'};
    if(path.endsWith('/options'))return {sanction_reasons:[{code:'INVALID',label:'Invalid'}]};
    return record;
  });
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step={step} session={{role_codes:['SANCTION']}} onNavigateStep={onNavigateStep}/>);
  return request;
}
describe('Sanction workflow',()=>{
  it('shows immutable Credit approved terms and submits only remarks',async()=>{
    const request=workspace(base);
    await screen.findByText('Final Credit-approved terms');
    expect(screen.getByLabelText('Approved amount').readOnly).toBe(true);
    expect(screen.getByLabelText('Tenure (months)').value).toBe('24');
    const button=screen.getByRole('button',{name:'Submit sanction for checker'});
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Terms reviewed'}});
    fireEvent.click(button);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction',{remarks:'Terms reviewed'},'POST'));
  });
  it('shows pending checker to maker and prevents self-approval',async()=>{
    workspace({...base,approvals:[decision]});
    await screen.findByText(/A different authorized Sanction checker must approve/);
    expect(screen.queryByRole('button',{name:'Approve sanction'})).toBeNull();
    expect(screen.queryByRole('button',{name:'Submit sanction for checker'})).toBeNull();
  });
  it('allows a separate branch-authorized checker to approve the pending request',async()=>{
    const request=workspace({...base,actor_id:12,approvals:[decision]});
    await screen.findByText('Sanction checker review');
    fireEvent.change(screen.getByLabelText('Decision remarks'),{target:{value:'Verified terms'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve sanction'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/19/decision',{decision:'APPROVE',comment:'Verified terms'},'POST'));
  });
  it('does not allow a user without the branch role to approve',async()=>{
    workspace({...base,roles:['SUPER_ADMIN'],approvals:[decision],actor_id:12});
    await screen.findByText('Read-only view');
    expect(screen.queryByRole('button',{name:'Approve sanction'})).toBeNull();
  });
  it('shows generated order and KFS links and the next step',async()=>{
    const navigate=vi.fn();
    workspace({...base,sub_stage:'Customer Acceptance',state:{sanction:{...terms,valid_until:'2027-01-01'},documents:[
      {id:51,category:'SANCTION_ORDER',file_name:'order.pdf'},{id:52,category:'KFS',file_name:'kfs.pdf'}]}},'Sanction Order + KFS',navigate);
    expect((await screen.findByRole('link',{name:'kfs.pdf'})).getAttribute('href')).toBe('/api/branches/5/cases/HYDERABAD-PL-1/documents/52/download');
    fireEvent.click(screen.getByRole('button',{name:'Open Customer Acceptance'}));
    expect(navigate).toHaveBeenCalledWith('Customer Acceptance');
  });
  it('blocks submission if Credit approval is missing',async()=>{
    workspace({...base,approved_credit_terms:null,approved_credit_error:'Approved Credit Approval is required before sanction'});
    await screen.findByRole('alert');
    fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Reviewed'}});
    expect(screen.getByRole('button',{name:'Submit sanction for checker'}).disabled).toBe(true);
  });
});

describe('Single sanction approval',()=>{
  const access={'los.sanction.submit':true,'los.sanction.approve':true,'los.sanction.single_approval':true,'los.sanction.acceptance':true};
  it('can issue sanction in one action using an explicitly granted Single Approval role',async()=>{
    const request=workspace({...base,sanction_access:access});
    await screen.findByText('Single Approval');
    fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Reviewed approved terms'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve & issue sanction'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction',{remarks:'Reviewed approved terms',single_approval:true},'POST'));
  });
  it('can complete an already pending request after the Single Approval grant',async()=>{
    const request=workspace({...base,sanction_access:access,approvals:[decision]});
    await screen.findByText('Pending approval');
    fireEvent.change(screen.getByLabelText('Decision remarks'),{target:{value:'Reviewed approved terms'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve sanction'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/19/decision',{decision:'APPROVE',comment:'Reviewed approved terms'},'POST'));
  });
  it('does not offer approval if role permission is revoked',async()=>{
    workspace({...base,sanction_access:{...access,'los.sanction.approve':false,'los.sanction.single_approval':false},approvals:[decision],actor_id:12});
    await screen.findByText(/does not have approval permission/);
    expect(screen.queryByRole('button',{name:'Approve sanction'})).toBeNull();
  });
});
