// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import CamWorkspace, {CAM_TABS} from './CamWorkspace.jsx';

afterEach(cleanup);

const allTabs=CAM_TABS.map(tab=>tab.code);
const readyItems=CAM_TABS.map(tab=>({rule_code:`CAM_${tab.code}`,label:tab.label,tab_code:tab.code,field:'cam-applicant-remarks',done:true,status:'Done'}));
const baseData={application_id:44,application_number:'APP-CAM-044',stage:'Credit',step:'Credit Appraisal',
  status:'Assigned',assigned_analyst_id:7,product_name:'Personal / Employee Loan',requested_amount:'300000',
  tenure_months:24,product_limits:{amount_min:10000,amount_max:500000,tenure_min:6,tenure_max:60,
    rate_min_pa:20,rate_max_pa:36},deviation_types:['FOIR'],sections:{borrower:{full_name:'Test Applicant',
    date_of_birth:'1992-08-15',residential_address:'Branch 1'},employment_income:{employer_name:'Test Employer',
    employer_type:'Salaried',employment_months:36,net_salary:52000,other_income:0,existing_emis:5000}},
  bureau_summary:{score:745,active_loans:[],dpd:[],enquiries:[],written_off:false,settled:false},
  appraisal_draft:{payload:{},completed_tabs:[]},cam_readiness:{items:readyItems,required:7,complete:7,ready:true},step_state:{}};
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
      tab_code:'applicant',values:expect.objectContaining({analyst_remarks:'Reviewed details'}),
      draft_version:undefined,mark_complete:true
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

  it('refreshes a stale draft token and retries when the active tab is unchanged on the server',async()=>{
    const conflict=Object.assign(new Error('stale version'),{status:409});
    const request=vi.fn()
      .mockRejectedValueOnce(conflict)
      .mockResolvedValueOnce({payload:{},completed_tabs:[],draft_version:'latest-v2'})
      .mockResolvedValueOnce({payload:{applicant:{analyst_remarks:'Reviewed'}},completed_tabs:['applicant'],draft_version:'latest-v3'});
    render(<CamWorkspace request={request} data={baseData} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    fireEvent.change(screen.getByLabelText('Analyst remarks'),{target:{value:'Reviewed'}});
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Income and obligations'})).toBeTruthy());
    expect(request).toHaveBeenNthCalledWith(2,'/los/credit/cases/44/appraisal/draft',undefined,'GET');
    expect(request).toHaveBeenNthCalledWith(3,'/los/credit/cases/44/appraisal/draft',expect.objectContaining({
      tab_code:'applicant',draft_version:'latest-v2',values:expect.objectContaining({analyst_remarks:'Reviewed'})
    }),'POST');
  });

  it('does not retry over a same-tab change made on the server',async()=>{
    const conflict=Object.assign(new Error('stale version'),{status:409});
    const request=vi.fn().mockRejectedValueOnce(conflict).mockResolvedValueOnce({
      payload:{applicant:{analyst_remarks:'Other saved review'}},completed_tabs:['applicant'],draft_version:'latest-v2'
    });
    render(<CamWorkspace request={request} data={baseData} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    fireEvent.change(screen.getByLabelText('Analyst remarks'),{target:{value:'My review'}});
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    expect(await screen.findByText(/saved Applicant tab changed on the server/i)).toBeTruthy();
    expect(request).toHaveBeenCalledTimes(2);
  });

  it('saves eligibility rules with complete deviation details and advances',async()=>{
    const preview={rules:[{rule_code:'FOIR',label:'FOIR',actual_value:'55',threshold:'50',passed:false}],policy_versions:{FOIR:'P1'}};
    const request=vi.fn()
      .mockResolvedValueOnce({...preview,draft_version:'preview-version'})
      .mockRejectedValueOnce(Object.assign(new Error('Complete the CAM fields listed below.'),{status:422,
        validationErrors:[{tab_code:'eligibility',field_id:'cam-deviation-FOIR-type',field:'deviation_type',rule_code:'FOIR',message:'Eligibility tab - Choose an approval type for FOIR'},
          {tab_code:'eligibility',field_id:'cam-deviation-FOIR-reason',field:'reason_code',rule_code:'FOIR',message:'Eligibility tab - Choose an active reason for FOIR'},
          {tab_code:'eligibility',field_id:'cam-deviation-FOIR-mitigant',field:'mitigant',rule_code:'FOIR',message:'Eligibility tab - Add at least 2 characters explaining FOIR'}]}))
      .mockResolvedValueOnce({...preview,draft_version:'preview-version-2'})
      .mockResolvedValueOnce({draft_version:'saved-version',payload:{eligibility:{preview,deviations:[{rule_code:'FOIR',deviation_type:'FOIR',reason_code:'EXCEPTION',mitigant:'Stable repayment record',actual_value:'55',policy_value:'50',status:'PENDING'}]}},completed_tabs:['applicant','income','bureau','bank_analysis','eligibility'],readiness:{items:readyItems,complete:5,required:7,ready:false}});
    const data={...baseData,deviation_types:['FOIR'],appraisal_draft:{payload:{},completed_tabs:['applicant','income','bureau','bank_analysis']}};
    render(<CamWorkspace request={request} data={data} session={analyst} stage="Credit" step="Credit Appraisal" deviationOptions={[{code:'EXCEPTION',label:'Exception'}]}/>);
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Eligibility'})).toBeTruthy());
    expect((await screen.findAllByText('Eligibility tab - Choose an approval type for FOIR')).length).toBeGreaterThan(0);
    fireEvent.change(document.getElementById('cam-deviation-FOIR-type'),{target:{value:'FOIR'}});
    fireEvent.change(document.getElementById('cam-deviation-FOIR-reason'),{target:{value:'EXCEPTION'}});
    fireEvent.change(document.getElementById('cam-deviation-FOIR-mitigant'),{target:{value:'Stable repayment record'}});
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Proposed terms'})).toBeTruthy());
    expect(request).toHaveBeenNthCalledWith(1,'/los/credit/cases/44/appraisal/eligibility-preview',expect.any(Object),'POST');
    expect(request).toHaveBeenNthCalledWith(4,'/los/credit/cases/44/appraisal/draft',expect.objectContaining({
      tab_code:'eligibility',values:expect.objectContaining({preview:expect.objectContaining(preview),deviations:expect.arrayContaining([expect.objectContaining({rule_code:'FOIR',reason_code:'EXCEPTION'})])})
    }),'POST');
  });

  it('locks a saved screening referral to BUREAU and refreshes the required type before save',async()=>{
    const rule={rule_code:'PREOPS_BUREAU_REFERRAL',label:'Pre-Ops bureau referral',actual_value:'REFER',threshold:'PASS',passed:false,required_deviation_type:'BUREAU'};
    const preview={rules:[rule],eligible:false};
    const existing={rule_code:rule.rule_code,deviation_type:'FOIR',reason_code:'EXCEPTION',mitigant:'Synthetic referral review'};
    const saved={preview,deviations:[existing]};
    const request=vi.fn().mockResolvedValueOnce({...preview,draft_version:'referral-v2'})
      .mockResolvedValueOnce({draft_version:'referral-v3',payload:{eligibility:{preview,deviations:[{...existing,deviation_type:'BUREAU'}]}},
        completed_tabs:['applicant','income','bureau','bank_analysis','eligibility']});
    render(<CamWorkspace request={request} data={{...baseData,deviation_types:['FOIR','BUREAU'],
      appraisal_draft:{payload:{eligibility:saved},completed_tabs:['applicant','income','bureau','bank_analysis']}}}
      session={analyst} stage="Credit" step="Credit Appraisal" deviationOptions={[{code:'EXCEPTION',label:'Exception'}]}/>);
    const type=document.getElementById('cam-deviation-PREOPS_BUREAU_REFERRAL-type');
    expect(type.value).toBe('BUREAU');
    expect(type.disabled).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    await waitFor(()=>expect(request).toHaveBeenCalledTimes(2));
    expect(request).toHaveBeenNthCalledWith(2,'/los/credit/cases/44/appraisal/draft',
      expect.objectContaining({values:expect.objectContaining({deviations:[expect.objectContaining({deviation_type:'BUREAU',actual_value:'REFER'})]})}),'POST');
  });

  it('re-runs Eligibility from the server even when a previous preview was saved',async()=>{
    const freshPreview={rules:[{rule_code:'FOIR',actual_value:'70.49',threshold:'50',passed:false}],policy_versions:{foir_max_pct:1}};
    const request=vi.fn()
      .mockResolvedValueOnce({...freshPreview,draft_version:'fresh-preview-v2'})
      .mockResolvedValueOnce({draft_version:'saved-v3',cam_version:1,updated_at:'2026-12-14T12:00:00',
        payload:{eligibility:{preview:freshPreview,deviations:[]}},completed_tabs:['applicant','income','bureau','bank_analysis','eligibility'],
        readiness:{items:readyItems,complete:5,required:7,ready:false}})
      .mockResolvedValueOnce({draft_version:'saved-v4',cam_version:1,updated_at:'2026-12-14T12:01:00',
        payload:{eligibility:{preview:freshPreview,deviations:[]},proposed_terms:{}},
        completed_tabs:['applicant','income','bureau','bank_analysis','eligibility'],
        readiness:{items:readyItems,complete:5,required:7,ready:false}});
    const stalePreview={rules:[{rule_code:'POLICY_REQUIRED_FOIR_MAX_PCT',actual_value:null,
      threshold:'APPROVED_POLICY_REQUIRED',passed:false}]};
    const data={...baseData,appraisal_draft:{payload:{eligibility:{preview:stalePreview,deviations:[]}},
      completed_tabs:['applicant','income','bureau','bank_analysis']}};
    render(<CamWorkspace request={request} data={data} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    fireEvent.click(screen.getByRole('button',{name:/Eligibility/}));
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/44/appraisal/eligibility-preview',expect.any(Object),'POST'));
    expect(request).toHaveBeenNthCalledWith(2,'/los/credit/cases/44/appraisal/draft',expect.objectContaining({
      tab_code:'eligibility',values:expect.objectContaining({preview:expect.objectContaining(freshPreview)})
    }),'POST');
    fireEvent.click(screen.getByRole('button',{name:/Eligibility/}));
    expect((await screen.findAllByText(/70.49/)).length).toBeGreaterThan(0);
  });

  it('shows seeded deviation type and readable reason choices with a draft warning',()=>{
    const failures=['BUREAU','EMPLOYMENT','FOIR'].map(code=>({rule_code:code,label:code,actual_value:'—',threshold:'Required',passed:false}));
    const saved={preview:{rules:failures},deviations:failures.map(rule=>({rule_code:rule.rule_code}))};
    const draftReadiness={items:readyItems.map(item=>({...item,done:true,status:'Done'})),required:7,complete:7,ready:true};
    render(<CamWorkspace request={vi.fn().mockResolvedValue({payload:{},completed_tabs:['applicant','income','bureau','bank_analysis']})}
      data={{...baseData,deviation_types:['BUREAU','EMPLOYMENT','FOIR'],deviation_types_source:'DEVELOPMENT_SAMPLE_PENDING_APPROVAL',
        appraisal_draft:{payload:{eligibility:saved},completed_tabs:['applicant','income','bureau','bank_analysis']},cam_readiness:draftReadiness}}
      session={analyst} stage="Credit" step="Credit Appraisal"
      deviationOptions={[{code:'INCOME_STABILITY',text:'Income stability supported by verified records'}]}/>);

    expect(screen.getByText(/Development sample options are shown for testing/)).toBeTruthy();
    expect(document.getElementById('cam-deviation-BUREAU-type').querySelector('option[value="BUREAU"]').textContent).toBe('Bureau');
    expect(document.getElementById('cam-deviation-BUREAU-reason').querySelector('option[value="INCOME_STABILITY"]').textContent).toBe('Income stability supported by verified records');
  });

  it('shows the mitigants rule beside its field and lets empty optional strengths save',async()=>{
    const request=vi.fn().mockResolvedValue({payload:{},completed_tabs:allTabs,draft_version:'v1',cam_version:1,
      updated_at:'2026-12-14T10:00:00',readiness:{items:readyItems,complete:7,required:7,ready:true}});
    render(<CamWorkspace request={request} data={{...baseData,appraisal_draft:{payload:{},completed_tabs:allTabs}}} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    expect(screen.queryByRole('button',{name:'View details'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:/Risks and mitigants/}));
    await waitFor(()=>expect(screen.getByRole('heading',{name:'Risks and mitigants'})).toBeTruthy());
    fireEvent.change(screen.getByLabelText('Risks'),{target:{value:'Income variation is observed'}});
    fireEvent.change(screen.getByLabelText(/Mitigants/),{target:{value:'short'}});
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    expect(await screen.findByText('Write at least 10 characters about the mitigants.')).toBeTruthy();
    expect(request).toHaveBeenCalledTimes(1);
    expect(request).toHaveBeenCalledWith('/los/credit/cases/44/appraisal/draft',expect.objectContaining({
      tab_code:'applicant',mark_complete:false
    }),'POST');
    fireEvent.change(screen.getByLabelText(/Mitigants/),{target:{value:'Salary history reviewed'}});
    fireEvent.change(screen.getByLabelText(/Strengths/),{target:{value:''}});
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next tab'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/44/appraisal/draft',expect.objectContaining({tab_code:'risks'}),'POST'));
  });

  it('lets the assigned analyst submit a completed memo and navigates to Deviations',async()=>{
    const request=vi.fn().mockResolvedValue({version:1,next_step:'Deviations',memo_pdf_url:'/api/los/credit/cases/44/memo.pdf'});
    const onNavigateStep=vi.fn();
    render(<CamWorkspace request={request} data={{...baseData,cam_readiness:{items:readyItems,required:7,complete:7,ready:true},appraisal_draft:{payload:{},completed_tabs:allTabs,draft_version:'draft-version-7'}}}
      session={analyst} stage="Credit" step="Credit Appraisal" onNavigateStep={onNavigateStep}/>);
    fireEvent.click(screen.getByRole('button',{name:'Submit CAM'}));
    await waitFor(()=>expect(onNavigateStep).toHaveBeenCalledWith('Deviations'));
    expect(request).toHaveBeenCalledWith('/los/credit/cases/44/appraisal',{draft_version:'draft-version-7'},'POST');
  });

  it('refreshes and retries submit once when the saved CAM is unchanged',async()=>{
    const conflict=Object.assign(new Error('The saved CAM changed. Refresh the case and submit the latest version.'),{status:409});
    const savedPayload={applicant:{analyst_remarks:'Reviewed'}};
    const request=vi.fn()
      .mockRejectedValueOnce(conflict)
      .mockResolvedValueOnce({payload:savedPayload,completed_tabs:allTabs,cam_version:1,status:'DRAFT',draft_version:'fresh-v2'})
      .mockResolvedValueOnce({version:1,next_step:'Recommendation',memo_pdf_url:'/memo.pdf'});
    const onNavigateStep=vi.fn();
    render(<CamWorkspace request={request} data={{...baseData,cam_readiness:{items:readyItems,required:7,complete:7,ready:true},
      appraisal_draft:{payload:savedPayload,completed_tabs:allTabs,cam_version:1,draft_version:'old-v1'}}}
      session={analyst} stage="Credit" step="Credit Appraisal" onNavigateStep={onNavigateStep}/>);
    fireEvent.click(screen.getByRole('button',{name:'Submit CAM'}));
    await waitFor(()=>expect(onNavigateStep).toHaveBeenCalledWith('Recommendation'));
    expect(request).toHaveBeenNthCalledWith(2,'/los/credit/cases/44/appraisal/draft',undefined,'GET');
    expect(request).toHaveBeenNthCalledWith(3,'/los/credit/cases/44/appraisal',{draft_version:'fresh-v2'},'POST');
  });

  it('loads changed server values for review instead of silently submitting them',async()=>{
    const conflict=Object.assign(new Error('The saved CAM changed. Refresh the case and submit the latest version.'),{status:409});
    const request=vi.fn().mockRejectedValueOnce(conflict).mockResolvedValueOnce({
      payload:{applicant:{analyst_remarks:'Updated on server'}},completed_tabs:allTabs,cam_version:1,
      status:'DRAFT',draft_version:'fresh-v2',updated_at:'2026-12-14T10:00:00',
      readiness:{items:readyItems,required:7,complete:7,ready:true}
    });
    render(<CamWorkspace request={request} data={{...baseData,cam_readiness:{items:readyItems,required:7,complete:7,ready:true},
      appraisal_draft:{payload:{applicant:{analyst_remarks:'Old value'}},completed_tabs:allTabs,cam_version:1,draft_version:'old-v1'}}}
      session={analyst} stage="Credit" step="Credit Appraisal"/>);
    fireEvent.click(screen.getByRole('button',{name:'Submit CAM'}));
    expect(await screen.findByText(/Latest saved values are loaded; review them before submitting again/)).toBeTruthy();
    expect(request).toHaveBeenCalledTimes(2);
  });

  it('shows field errors returned by the server and submits only the saved draft version',async()=>{
    const failure=Object.assign(new Error('Complete the CAM fields listed below.'),{status:422,
      validationErrors:[{tab_code:'eligibility',field_id:'cam-deviation-FOIR-reason',field:'reason_code',rule_code:'FOIR',message:'Eligibility tab - Choose an active reason for FOIR'}]});
    const request=vi.fn().mockRejectedValueOnce(failure);
    const failedEligibility={preview:{rules:[{rule_code:'FOIR',label:'FOIR',actual_value:'70',threshold:'60',passed:false}]},
      deviations:[{rule_code:'FOIR',deviation_type:'',reason_code:'',mitigant:''}]};
    render(<CamWorkspace request={request} data={{...baseData,cam_readiness:{items:readyItems,required:7,complete:7,ready:true},
      deviation_types:['FOIR'],appraisal_draft:{payload:{eligibility:failedEligibility},completed_tabs:allTabs,draft_version:'draft-v1'}}}
      session={analyst} stage="Credit" step="Credit Appraisal" deviationOptions={[{code:'EXCEPTION',label:'Approved exception'}]}/>);
    fireEvent.click(screen.getByRole('button',{name:'Submit CAM'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/credit/cases/44/appraisal',{draft_version:'draft-v1'},'POST'));
    expect((await screen.findAllByText('Eligibility tab - Choose an active reason for FOIR')).length).toBeGreaterThan(0);
  });

  it('keeps completed CAM read-only and allows viewing its checklist',()=>{
    render(<CamWorkspace request={vi.fn()} data={{...baseData,cam_readiness:{items:readyItems,required:7,complete:7,ready:true},step:'Deviations',
      step_state:{'Credit Appraisal':'Completed'},appraisal_draft:{payload:{},completed_tabs:allTabs},
      appraisals:[{version:1,memo_pdf_sha256:'abc'}]}} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    expect(screen.queryByRole('button',{name:'View details'})).toBeNull();
    expect(screen.getByRole('navigation',{name:'CAM checklist'})).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Save and go to next tab'})).toBeNull();
    expect(screen.getByRole('link',{name:/Download submitted CAM/}).closest('.credit-ribbon-scroll')).toBeTruthy();
    expect(screen.queryByText('This submitted CAM is read-only history.')).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Read-only CAM'}));
    expect(screen.getByRole('dialog',{name:'CAM access'}).textContent).toContain('This submitted CAM is read-only history.');
    fireEvent.click(screen.getByRole('button',{name:'Close details'}));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('fails closed when readiness is empty',()=>{
    render(<CamWorkspace request={vi.fn()} data={{...baseData,cam_readiness:{items:[],required:0,complete:0,ready:true},appraisal_draft:{payload:{},completed_tabs:allTabs}}}
      session={analyst} stage="Credit" step="Credit Appraisal"/>);
    expect(screen.queryByRole('button',{name:'Submit CAM'})).toBeNull();
    expect(screen.getAllByText('Readiness unavailable').length).toBeGreaterThan(0);
  });

  it('allows a Credit Manager to edit the CAM without being the assigned analyst',()=>{
    render(<CamWorkspace request={vi.fn()} data={{...baseData,assigned_analyst_id:8,roles:['CREDIT_MANAGER']}}
      session={{employee_id:9,role_codes:['CREDIT_MANAGER']}} stage="Credit" step="Credit Appraisal"/>);
    expect(screen.getByRole('button',{name:'Save and go to next tab'}).disabled).toBe(false);
  });

  it('shows the Allocation link when the case has no assigned analyst',()=>{
    const onNavigateStep=vi.fn();
    render(<CamWorkspace request={vi.fn()} data={{...baseData,assigned_analyst_id:null}}
      session={analyst} stage="Credit" step="Credit Appraisal" onNavigateStep={onNavigateStep}/>);
    expect(screen.getByText('Assign an analyst first.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Open Credit Allocation'}));
    expect(onNavigateStep).toHaveBeenCalledWith('Credit Allocation');
  });

  it('does not expose an employee id as the analyst display name',()=>{
    render(<CamWorkspace request={vi.fn()} data={baseData} session={analyst} stage="Credit" step="Credit Appraisal"/>);
    expect(screen.getByText('Assigned analyst: Assigned analyst')).toBeTruthy();
    expect(screen.queryByText(/Employee 7/)).toBeNull();
  });
});
