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
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Unassigned cases · Branch 1'})).toBeTruthy());
    expect(request).toHaveBeenCalledTimes(3);
  });

  it('keeps allocation screen available when only queue loading fails',async()=>{
    const request=vi.fn().mockResolvedValueOnce(caseDetails)
      .mockRejectedValueOnce(new Error('Something went wrong while processing this request. Please retry.'));
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Allocation" session={{role_codes:['CREDIT']}}/>);
    expect(await screen.findByRole('heading',{name:'Assign this case'})).toBeTruthy();
    expect(screen.getByRole('alert').textContent).toContain('Credit queue is temporarily unavailable');
    expect(screen.getByRole('button',{name:'Retry queue'})).toBeTruthy();
  });

  it('shows Credit Manager queue workload and navigates after assignment',async()=>{
    const request=vi.fn(async(path,payload,method)=>{
      if(path==='/los/credit/cases/1')return {...caseDetails,analyst_candidates:[{id:7,employee_code:'CA007',full_name:'Analyst One',workload:3}]};
      if(path==='/los/credit/queue?branch_id=1')return {items:[{id:1,branch_id:1,application_number:'APP-CREDIT-001',requested_amount:'500000',product_code:'PERSONAL_EMPLOYEE',assigned_analyst_id:null,tat_age_hours:2}]};
      if(path==='/los/credit/cases/1/allocate'&&method==='POST')return {application_id:1};
      throw new Error(`Unexpected request ${path}`);
    });
    const onNavigateStep=vi.fn();
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Allocation"
      session={{role_codes:['CREDIT_MANAGER']}} onNavigateStep={onNavigateStep}/>);
    expect(await screen.findByText('APP-CREDIT-001')).toBeTruthy();
    expect(screen.getByRole('option',{name:/Analyst One.*3 open cases/})).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Credit Analyst'),{target:{value:'7'}});
    fireEvent.click(screen.getByRole('button',{name:'Assign',exact:true}));
    await waitFor(()=>expect(onNavigateStep).toHaveBeenCalledWith('CAM (Credit Appraisal Memo)'));
    expect(request).toHaveBeenCalledWith('/los/credit/cases/1/allocate',expect.objectContaining({mode:'MANUAL',analyst_id:7}), 'POST');
  });

  it('never leaves an unavailable Credit step blank',async()=>{
    const request=vi.fn().mockResolvedValue({...caseDetails,step:'Credit Allocation'});
    const onNavigateStep=vi.fn();
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Recommendation"
      session={{role_codes:['CREDIT_MANAGER']}} onNavigateStep={onNavigateStep}/>);
    expect(await screen.findByRole('heading',{name:'This screen is coming next'})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Open Credit Allocation'}));
    expect(onNavigateStep).toHaveBeenCalledWith('Credit Allocation');
  });
});
