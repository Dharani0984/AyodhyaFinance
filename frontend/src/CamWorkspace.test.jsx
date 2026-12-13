// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import CamWorkspace, {CAM_TABS} from './CamWorkspace.jsx';

afterEach(cleanup);

const allTabs=CAM_TABS.map(tab=>tab.code);
const baseData={application_id:44,application_number:'APP-CAM-044',stage:'Credit',step:'Credit Appraisal',
  status:'Assigned',assigned_analyst_id:7,product_name:'Personal / Employee Loan',requested_amount:'300000',
  tenure_months:24,product_limits:{amount_min:10000,amount_max:500000,tenure_min:6,tenure_max:60,
    rate_min_pa:20,rate_max_pa:36},deviation_types:['FOIR'],sections:{borrower:{full_name:'Test Applicant',
    date_of_birth:'1992-08-15',residential_address:'Branch 1'},employment_income:{employer_name:'Test Employer',
    employer_type:'Salaried',employment_months:36,net_salary:52000,other_income:0,existing_emis:5000}},
  bureau_summary:{score:745,active_loans:[],dpd:[],enquiries:[],written_off:false,settled:false},
  appraisal_draft:{payload:{},completed_tabs:[]},step_state:{}};
const analyst={employee_id:7,role_codes:['CREDIT_ANALYST']};

describe('CAM tab checklist',()=>{
  it('shows the seven tabs and saves then advances to the next tab',async()=>{
    const request=vi.fn().mockResolvedValue({payload:{applicant:{analyst_remarks:'Reviewed details'}},completed_tabs:['applicant']});
    render(<CamWorkspace request={request} data={baseData} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    expect(screen.getByRole('navigation',{name:'CAM checklist'}).querySelectorAll('button')).toHaveLength(7);
    fireEvent.change(screen.getByLabelText('Analyst remarks'),{target:{value:'Reviewed details'}});
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Income and obligations'})).toBeTruthy());
    expect(request).toHaveBeenCalledWith('/los/credit/cases/44/appraisal/draft',{
      tab_code:'applicant',values:expect.objectContaining({analyst_remarks:'Reviewed details'})
    },'POST');
  });

  it('shows a friendly retry after save failure',async()=>{
    const failure=Object.assign(new Error('database stack text'),{status:500});
    const request=vi.fn().mockRejectedValueOnce(failure).mockResolvedValueOnce({payload:{applicant:{analyst_remarks:'Reviewed'}},completed_tabs:['applicant']});
    render(<CamWorkspace request={request} data={baseData} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    fireEvent.change(screen.getByLabelText('Analyst remarks'),{target:{value:'Reviewed'}});
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    expect((await screen.findByRole('alert')).textContent).toContain('This CAM tab could not be saved');
    expect(screen.queryByText('database stack text')).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Retry'}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Income and obligations'})).toBeTruthy());
  });

  it('lets the assigned analyst submit a completed memo and navigates to Deviations',async()=>{
    const request=vi.fn().mockResolvedValue({version:1,next_step:'Deviations',memo_pdf_url:'/api/los/credit/cases/44/memo.pdf'});
    const onNavigateStep=vi.fn();
    render(<CamWorkspace request={request} data={{...baseData,appraisal_draft:{payload:{},completed_tabs:allTabs}}}
      session={analyst} stage="Credit" step="Credit Appraisal" onNavigateStep={onNavigateStep}/>);
    fireEvent.click(screen.getByRole('button',{name:'Submit CAM'}));
    await waitFor(()=>expect(onNavigateStep).toHaveBeenCalledWith('Deviations'));
    expect(request).toHaveBeenCalledWith('/los/credit/cases/44/appraisal',expect.objectContaining({
      proposal:expect.objectContaining({amount:'300000'})
    }),'POST');
  });

  it('keeps completed CAM read-only and allows viewing its checklist',()=>{
    render(<CamWorkspace request={vi.fn()} data={{...baseData,step:'Deviations',
      step_state:{'Credit Appraisal':'Completed'},appraisal_draft:{payload:{},completed_tabs:allTabs},
      appraisals:[{version:1,memo_pdf_sha256:'abc'}]}} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    fireEvent.click(screen.getByRole('button',{name:'View details'}));
    expect(screen.getByRole('navigation',{name:'CAM checklist'})).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Save and go to next tab'})).toBeNull();
    expect(screen.getByRole('link',{name:/Download submitted CAM/})).toBeTruthy();
  });
});
