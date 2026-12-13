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
    expect((await screen.findByRole('alert')).textContent).toContain('Something went wrong');
    expect(screen.queryByText(/FastAPI terminal|traceback|HTTP 500/i)).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Retry'}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Unassigned Credit cases'})).toBeTruthy());
    expect(request).toHaveBeenCalledTimes(3);
  });

  it('keeps allocation screen available when only queue loading fails',async()=>{
    const request=vi.fn().mockResolvedValueOnce(caseDetails)
      .mockRejectedValueOnce(new Error('Something went wrong while processing this request. Please retry.'));
    render(<CreditWorkspace request={request} applicationId={1} stage="Credit" step="Credit Allocation" session={{role_codes:['CREDIT']}}/>);
    expect(await screen.findByRole('heading',{name:'Allocate Credit Analyst'})).toBeTruthy();
    expect(screen.getByRole('alert').textContent).toContain('Credit queue could not be loaded');
    expect(screen.getByRole('button',{name:'Retry queue'})).toBeTruthy();
  });
});
