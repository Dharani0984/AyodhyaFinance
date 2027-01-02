// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import CreditWorkspace from './CreditWorkspace.jsx';

afterEach(cleanup);

const caseDetails={application_id:1,application_number:'APP-CREDIT-001',branch_id:1,
  stage:'Credit',step:'Credit Allocation',status:'Pending Review',requested_amount:'500000',
  tenure_months:36,product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan',
  roles:['CREDIT'],analyst_candidates:[],sections:{},appraisals:[],deviations:[],conditions:[],
  assignments:[],condition_templates:[],step_state:{}};

describe('CreditWorkspace loading errors',()=>{
  it('shows a friendly message and retries the case request',async()=>{
    const request=vi.fn()
      .mockRejectedValueOnce(new Error('Something went wrong while processing this request. Please retry.'))
      .mockResolvedValueOnce(caseDetails)
      .mockResolvedValueOnce({items:[]});
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Allocation" session={{role_codes:['CREDIT']}}/>);
    expect((await screen.findByRole('alert')).textContent).toContain('Credit details could not be loaded');
    expect(screen.queryByText(/FastAPI terminal|traceback|HTTP 500/i)).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Retry'}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Cases to assign · Branch 1'})).toBeTruthy());
    expect(request).toHaveBeenCalledTimes(3);
  });

  it('explains a denied CAM assignment rather than suggesting a server failure',async()=>{
    const failure=Object.assign(new Error('This Credit case is assigned to another analyst.'),{status:403});
    const request=vi.fn().mockRejectedValue(failure);
    render(<CreditWorkspace request={request} applicationId={13} stage="Credit" step="CAM (Credit Appraisal Memo)" session={{role_codes:['CREDIT_ANALYST']}}/>);
    expect((await screen.findByRole('alert')).textContent).toContain('assigned to another analyst');
    expect(screen.queryByText('Credit details could not be loaded. Please retry.')).toBeNull();
  });

  it('keeps allocation screen available when only queue loading fails',async()=>{
    const request=vi.fn().mockResolvedValueOnce(caseDetails)
      .mockRejectedValueOnce(new Error('Something went wrong while processing this request. Please retry.'));
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Allocation" session={{role_codes:['CREDIT']}}/>);
    expect(await screen.findByRole('heading',{name:'Cases to assign · Branch 1'})).toBeTruthy();
    expect(screen.getByRole('alert').textContent).toContain('Credit queue is temporarily unavailable');
    expect(screen.getByRole('button',{name:'Retry queue'})).toBeTruthy();
  });

  it('explains when no eligible active analysts are available',async()=>{
    const request=vi.fn(async path=>path==='/los/credit/cases/1'?caseDetails:{items:[{
      id:1,branch_id:1,stage:'Credit',sub_stage:'Credit Allocation',application_number:'APP-CREDIT-001',
      requested_amount:'500000',product_code:'PERSONAL_EMPLOYEE',analyst_candidates:[],assigned_analyst_id:null,
    }]});
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Allocation"
      session={{role_codes:['CREDIT_MANAGER']}}/>);
    expect(await screen.findByText(/No eligible active Credit Analysts are available/)).toBeTruthy();
    expect(screen.getByRole('button',{name:'Assign',exact:true}).disabled).toBe(true);
    expect(screen.getByRole('button',{name:'Auto-assign'}).disabled).toBe(true);
  });

  it('assigns a case from its queue row without opening the case and navigates to CAM',async()=>{
    const request=vi.fn(async(path,payload,method)=>{
      if(path==='/los/credit/cases/1')return {...caseDetails,analyst_candidates:[{id:7,employee_code:'CA007',full_name:'Analyst One',workload:3}]};
      if(path==='/los/credit/queue?branch_id=1')return {items:[{id:1,branch_id:1,stage:'Credit',sub_stage:'Credit Allocation',application_number:'APP-CREDIT-001',requested_amount:'500000',product_code:'PERSONAL_EMPLOYEE',assigned_analyst_id:null,tat_age_hours:2,analyst_candidates:[{id:7,employee_code:'CA007',full_name:'Analyst One',workload:3}]}]};
      if(path==='/los/credit/cases/1/allocate'&&method==='POST')return {application_id:1,analyst:{id:7,full_name:'Analyst One'}};
      throw new Error(`Unexpected request ${path}`);
    });
    const onNavigateStep=vi.fn();
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Allocation"
      session={{role_codes:['CREDIT_MANAGER']}} onNavigateStep={onNavigateStep}/>);
    expect(await screen.findByText('APP-CREDIT-001')).toBeTruthy();
    expect(screen.getByRole('option',{name:/Analyst One.*3 open cases/})).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Credit Analyst for APP-CREDIT-001'),{target:{value:'7'}});
    fireEvent.click(screen.getByRole('button',{name:'Assign',exact:true}));
    await waitFor(()=>expect(onNavigateStep).toHaveBeenCalledWith('CAM (Credit Appraisal Memo)'));
    expect(request).toHaveBeenCalledWith('/los/credit/cases/1/allocate',expect.objectContaining({mode:'MANUAL',analyst_id:7}), 'POST');
    expect(await screen.findByText('Assigned to Analyst One')).toBeTruthy();
    expect(screen.queryByRole('link',{name:'Open case'})).toBeNull();
  });

  it('routes Recommendation to its own screen and form',async()=>{
    const appraisal={version:1,created_by:5,recommendation:{amount:'500000',tenure_months:36,annual_rate_pct:'24'}};
    const request=vi.fn(async path=>path==='/los/credit/cases/1'
      ?{...caseDetails,step:'Recommendation',appraisals:[appraisal],deviations:[]}
      :{deviation_reasons:[],rejection_reasons:[]});
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Recommendation"
      session={{employee_id:7,role_codes:['CREDIT_MANAGER']}}/>);
    expect(await screen.findByRole('heading',{name:'Recommendation'})).toBeTruthy();
    expect(screen.getByLabelText('Remarks')).toBeTruthy();
    expect(screen.queryByText(/This screen is coming next/)).toBeNull();
  });

  it('enables recommendation remarks for the assigned analyst employee id',async()=>{
    const request=vi.fn(async path=>path==='/los/credit/cases/7'
      ?{...caseDetails,application_id:7,assigned_analyst_id:16,assigned_analyst_name:'Credit Analyst One',
        stage:'Credit',step:'Recommendation',appraisals:[{id:5,version:2,created_by:99}],deviations:[]}
      :{deviation_reasons:[],rejection_reasons:[]});
    render(<CreditWorkspace request={request} applicationId={7} stage="Credit" step="Recommendation"
      session={{employee_id:16,role_codes:['CREDIT_ANALYST']}}/>);
    const remarks=await screen.findByLabelText('Remarks');
    expect(remarks.disabled).toBe(false);
    fireEvent.change(remarks,{target:{value:'Stable income and acceptable repayment capacity.'}});
    expect(screen.getByRole('button',{name:'Send to Credit Approval'}).disabled).toBe(false);
  });

  it('gates Deviations until CAM is complete and links to CAM',async()=>{
    const request=vi.fn(async path=>path==='/los/credit/cases/1'
      ?{...caseDetails,step:'Deviations',appraisals:[],deviations:[{id:7,status:'PENDING',rule_code:'FOIR',maker_id:4,approver_role:'CREDIT_MANAGER'}]}
      :{deviation_reasons:[],rejection_reasons:[]});
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Deviations"
      session={{employee_id:7,role_codes:['CREDIT_MANAGER']}}/>);
    expect(await screen.findByRole('heading',{name:'Deviations'})).toBeTruthy();
    expect(screen.getByText('Complete CAM first.')).toBeTruthy();
    expect(screen.getByRole('button',{name:'Open CAM (Credit Appraisal Memo)'})).toBeTruthy();
    expect(screen.queryByText(/This screen is coming next/)).toBeNull();
  });

  it('shows the configured deviation screen only after CAM is submitted',async()=>{
    const request=vi.fn(async path=>path==='/los/credit/cases/1'
      ?{...caseDetails,step:'Deviations',appraisals:[{version:1}],deviations:[{id:7,status:'PENDING',rule_code:'FOIR',maker_id:4,approver_role:'CREDIT_MANAGER'}]}
      :{deviation_reasons:[],rejection_reasons:[]});
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Deviations"
      session={{employee_id:7,role_codes:['CREDIT_MANAGER']}}/>);
    expect(await screen.findByRole('heading',{name:'Deviations'})).toBeTruthy();
    expect(screen.getAllByText('FOIR').length).toBeGreaterThan(0);
    expect(screen.queryByRole('heading',{name:'Deviation approvals'})).toBeNull();
  });

  it('routes CAM to its own titled, stateful workspace',async()=>{
    const request=vi.fn(async path=>path==='/los/credit/cases/1'
      ?{...caseDetails,step:'CAM (Credit Appraisal Memo)',assigned_analyst_id:7,assigned_analyst_name:'Analyst One'}
      :{deviation_reasons:[],rejection_reasons:[]});
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="CAM (Credit Appraisal Memo)"
      session={{employee_id:7,role_codes:['CREDIT_ANALYST']}}/>);
    expect(await screen.findByRole('heading',{name:'Credit Appraisal Memo'})).toBeTruthy();
    expect(screen.getByText('Ready',{selector:'.status-pill'})).toBeTruthy();
  });

  it('routes Credit Approval to its own heading and shows the missing-prerequisite state',async()=>{
    const request=vi.fn(path=>Promise.resolve(path==='/los/credit/cases/1'?{...caseDetails,step:'Recommendation'}:{}));
    const onNavigateStep=vi.fn();
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Approval"
      session={{role_codes:['CREDIT_MANAGER']}} onNavigateStep={onNavigateStep}/>);
    fireEvent.click(await screen.findByRole('button',{name:'Step details'}));
    expect(screen.getByRole('dialog',{name:'Credit Approval · Details'})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Close details'}));
    expect(screen.getByText('Complete Recommendation first.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Open Recommendation'}));
    expect(onNavigateStep).toHaveBeenCalledWith('Recommendation');
  });
});

it('shows pending approval to the analyst without a bypass button',async()=>{
  const request=vi.fn(async path=>path.endsWith('/cases/1')?{...caseDetails,step:'Deviations',
    assigned_analyst_id:7,roles:['CREDIT_ANALYST'],appraisals:[{id:1,version:1}],
    deviations:[{id:4,rule_code:'EMPLOYER_TENURE_MIN',status:'PENDING',maker_id:7,approver_role:'CREDIT_MANAGER',
      actual_value:2,policy_value:6,can_decide:false,eligible_approvers:[{id:8,name:'Credit Manager Two'}]}]}:{});
  render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Deviations" session={{employee_id:7,role_codes:['CREDIT_ANALYST']}}/>);
  expect(await screen.findByText('PENDING')).toBeTruthy();
  expect(screen.getAllByText(/Credit Manager Two/).length).toBeGreaterThan(0);
  expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Complete & Continue'})).toBeNull();
});

it('allows the routed manager to approve with remarks and navigates after final deviation',async()=>{
  const navigate=vi.fn();
  const data={...caseDetails,step:'Deviations',roles:['CREDIT_MANAGER'],appraisals:[{id:1,version:1}],
    deviations:[{id:4,rule_code:'FOIR',status:'PENDING',maker_id:7,approver_role:'CREDIT_MANAGER',can_decide:true}]};
  const request=vi.fn(async(path,payload)=>path.endsWith('/decision')?{status:'APPROVED',next_step:'Recommendation'}:path.endsWith('/cases/1')?data:{});
  render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Deviations" session={{employee_id:8,role_codes:['CREDIT_MANAGER']}} onNavigateStep={navigate}/>);
  fireEvent.change(await screen.findByLabelText('Remarks for FOIR'),{target:{value:'Evidence checked'}});
  fireEvent.click(screen.getByRole('button',{name:'Approve'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/1/deviations/4/decision',{decision:'APPROVE',comment:'Evidence checked',reason_code:null},'POST'));
  await waitFor(()=>expect(navigate).toHaveBeenCalledWith('Recommendation'));
});

it('offers a safe completion action for a current deviation stage with no pending deviations',async()=>{
  const navigate=vi.fn();
  const request=vi.fn(async(path)=>path.endsWith('/complete')?{status:'COMPLETED',next_step:'Recommendation'}:
    path.endsWith('/cases/1')?{...caseDetails,step:'Deviations',assigned_analyst_id:7,roles:['CREDIT_ANALYST'],appraisals:[{version:1}]}:{});
  render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Deviations" session={{employee_id:7,role_codes:['CREDIT_ANALYST']}} onNavigateStep={navigate}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Complete & Continue'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/1/deviations/complete',{},'POST'));
  await waitFor(()=>expect(navigate).toHaveBeenCalledWith('Recommendation'));
});

it('explains missing recommendation remarks and requires an active rejection reason',async()=>{
  const data={...caseDetails,step:'Recommendation',assigned_analyst_id:7,appraisals:[{id:1,version:1}]};
  const request=vi.fn(async(path,payload,method)=>method==='POST'?{status:'PENDING_CHECKER'}:path.endsWith('/cases/1')?data:{rejection_reasons:[{code:'POLICY',label:'Policy mismatch'}]});
  render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Recommendation" session={{employee_id:7,role_codes:['CREDIT_ANALYST']}}/>);
  const approve=await screen.findByRole('button',{name:'Send to Credit Approval'});
  const reject=screen.getByRole('button',{name:'Reject'});
  expect(approve.disabled).toBe(true);
  expect(document.getElementById(approve.getAttribute('aria-describedby')).textContent).toMatch(/two characters/);
  fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:' x '}});
  expect(approve.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:' Evidence reviewed '}});
  expect(approve.disabled).toBe(false);
  expect(reject.disabled).toBe(true);
  expect(document.getElementById(reject.getAttribute('aria-describedby')).textContent).toMatch(/active Credit rejection reason/);
  await screen.findByRole('option',{name:'Policy mismatch'});
  fireEvent.change(screen.getByLabelText('Credit rejection reason'),{target:{value:'POLICY'}});
  fireEvent.click(reject);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/1/recommendation',{decision:'REJECT',remarks:'Evidence reviewed',reason_code:'POLICY'},'POST'));
});

it('requires complete manual conditions and valid remarks before submission',async()=>{
  const data={...caseDetails,stage:'Pre-Sanction',step:'Conditions Review',roles:['PRESANCTION']};
  const request=vi.fn(async()=>data);
  render(<CreditWorkspace request={request} applicationId={1} stage="Pre-Sanction" step="Conditions Review" session={{role_codes:['PRESANCTION']}}/>);
  const submit=await screen.findByRole('button',{name:'Complete conditions review'});
  const reason=()=>document.getElementById(submit.getAttribute('aria-describedby'))?.textContent;
  expect(reason()).toMatch(/Add at least one/);
  fireEvent.click(screen.getByRole('button',{name:'Add condition'}));
  fireEvent.change(screen.getByLabelText('Review remarks'),{target:{value:'Reviewed'}});
  expect(submit.disabled).toBe(true);
  expect(reason()).toMatch(/Condition 1 requires/);
  fireEvent.change(screen.getByLabelText('Description'),{target:{value:'Synthetic evidence'}});
  fireEvent.change(screen.getByLabelText('Owner role'),{target:{value:'POSTOPS'}});
  fireEvent.change(screen.getByLabelText('Due stage'),{target:{value:'Post-Ops'}});
  expect(submit.disabled).toBe(false);
  fireEvent.click(submit);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/1/conditions',{items:[{description:'Synthetic evidence',condition_type:'SANCTION',owner_role:'POSTOPS',due_stage:'Post-Ops'}],remarks:'Reviewed'},'POST'));
});

it('uses fixed template values and permits removing an accidental condition',async()=>{
  const template={code:'T1',title:'Test template',description:'Configured evidence',condition_type:'SANCTION',owner_role:'POSTOPS',due_stage:'Post-Ops'};
  const data={...caseDetails,stage:'Pre-Sanction',step:'Conditions Review',roles:['PRESANCTION'],condition_templates:[template]};
  render(<CreditWorkspace request={vi.fn(async()=>data)} applicationId={1} stage="Pre-Sanction" step="Conditions Review" session={{role_codes:['PRESANCTION']}}/>);
  fireEvent.click(await screen.findByRole('checkbox',{name:/Test template/}));
  expect(screen.getByLabelText('Description').readOnly).toBe(true);
  expect(screen.getByLabelText('Description').value).toBe('Configured evidence');
  expect(screen.getByLabelText('Condition type').disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Remove condition 1'}));
  expect(screen.getByRole('checkbox',{name:/Test template/}).checked).toBe(false);
});

it('keeps Super Admin without Pre-Sanction authority read-only',async()=>{
  const data={...caseDetails,stage:'Pre-Sanction',step:'Conditions Review',roles:['SUPER_ADMIN']};
  render(<CreditWorkspace request={vi.fn(async()=>data)} applicationId={1} stage="Pre-Sanction" step="Conditions Review" session={{role_codes:['SUPER_ADMIN']}}/>);
  expect(await screen.findByRole('heading',{name:'Conditions review · Read-only'})).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Complete conditions review'})).toBeNull();
});

it('does not display or submit a previous case draft when switching applications',async()=>{
  let resolveNext;
  const next=new Promise(resolve=>{resolveNext=resolve;});
  const first={...caseDetails,step:'Recommendation',assigned_analyst_id:7,appraisals:[{version:1}]};
  const second={...first,application_id:2,application_number:'APP-CREDIT-002'};
  const request=vi.fn(async path=>path.endsWith('/cases/1')?first:path.endsWith('/cases/2')?next:{});
  const props={request,stage:'Credit',step:'Recommendation',session:{employee_id:7,role_codes:['CREDIT_ANALYST']}};
  const {rerender}=render(<CreditWorkspace {...props} applicationId={1}/>);
  fireEvent.change(await screen.findByLabelText('Remarks'),{target:{value:'First case only'}});
  fireEvent.click(screen.getByRole('button',{name:'Step details'}));
  expect(screen.getByRole('dialog',{name:'Recommendation · Details'})).toBeTruthy();
  rerender(<CreditWorkspace {...props} applicationId={2}/>);
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByText(/APP-CREDIT-001/)).toBeNull();
  expect(screen.queryByRole('button',{name:'Send to Credit Approval'})).toBeNull();
  resolveNext(second);
  fireEvent.click(await screen.findByRole('button',{name:'Step details'}));
  await screen.findByText(/APP-CREDIT-002/);
  fireEvent.click(screen.getByRole('button',{name:'Close details'}));
  expect(screen.getByLabelText('Remarks').value).toBe('');
  expect(screen.getByRole('button',{name:'Send to Credit Approval'}).disabled).toBe(true);
});


it('presents completed deviations in labelled columns and read-only access in a popup',async()=>{
  const request=vi.fn(async path=>path==='/los/credit/cases/1'?{...caseDetails,step:'Credit Approval',step_state:{Deviations:'Completed'},appraisals:[{version:1}],deviations:[{id:1,rule_code:'FOIR_MAX',status:'APPROVED',actual_value:60.54,policy_value:50,approver_role:'CREDIT_MANAGER',mitigant:'Reviewed'}]}:{deviation_reasons:[],rejection_reasons:[]});
  render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Deviations" session={{role_codes:['CREDIT_MANAGER']}}/>);
  expect(await screen.findByRole('columnheader',{name:'Actual value'})).toBeTruthy();
  expect(screen.getByRole('cell',{name:'60.54'})).toBeTruthy();
  expect(screen.getByRole('cell',{name:'CREDIT MANAGER'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Read-only details'}));
  expect(screen.getByRole('dialog',{name:'Deviations access'}).textContent).toContain('This step is complete and read-only.');
  expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
});

it('uses Customer-style locked fields for completed Recommendation',async()=>{
  const request=vi.fn(async path=>path==='/los/credit/cases/1'?{...caseDetails,step:'Credit Approval',step_state:{Recommendation:'Completed'},appraisals:[{version:1}],recommendation:{decision:'APPROVE',payload:{remarks:'Reviewed'}}}:{deviation_reasons:[],rejection_reasons:[]});
  render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Recommendation" session={{role_codes:['CREDIT_MANAGER']}}/>);
  const decision=await screen.findByLabelText('Decision'),remarks=screen.getByLabelText('Remarks');
  expect(decision.disabled).toBe(true);
  expect(remarks.disabled).toBe(true);
  expect(remarks.value).toBe('Reviewed');
  expect(decision.closest('.section-fields')).toBe(remarks.closest('.section-fields'));
  expect(screen.queryByRole('button',{name:'Send to Credit Approval'})).toBeNull();
});
