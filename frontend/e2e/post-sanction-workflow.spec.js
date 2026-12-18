import {test,expect} from '@playwright/test';

test('Sanction case opens its configured maker-checker workspace',async({page})=>{
  const labels=['Application','Pre-Ops','Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'];
  const stageSteps={
    Application:['Lead Registration','Application Entry','Documents Upload','PSR Upload','Sales Submission'],
    'Pre-Ops':['Document Scrutiny','KYC Verification','Screening (dedupe, bureau, CERSAI)','Query Clearance'],
    Credit:['Credit Allocation','CAM (Credit Appraisal Memo)','Deviations','Recommendation','Credit Approval'],
    'Pre-Sanction':['Conditions Review'],
    Sanction:['Sanction Decision','Sanction Order + KFS','Customer Acceptance'],
    'Post-Ops':['Agreement Generation','Agreement Verification','eSign','eNACH Mandate','Pre-disbursement Clearance'],
    QC:['QC Checklist','Rework','QC Approval'],
    Disbursal:['Bank Verification','Disbursement Request','Disbursement Approval','Payout (UTR)'],
  };
  const stages=labels.map((label,index)=>({code:label,label,sort_order:index+1,steps:stageSteps[label].map((name,order)=>({code:name.toLowerCase().replaceAll(/[^a-z0-9]+/g,'_'),label:name,sort_order:order+1,owner_role:label==='Sanction'?'SANCTION':label==='Post-Ops'?'POSTOPS':label==='QC'?'QC':'DISBURSEMENT'}))}));
  const session={employee_id:41,user_id:41,full_name:'Sanction Maker',role_codes:['SANCTION'],permissions:[],branches:[1],review_roles:[[1,'SANCTION']]};
  const record={id:3,application_number:'APP-DEMO-003',branch_id:1,branch_name:'Branch 1',product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan',sub_product_code:'STANDARD',requested_amount:'300000',tenure_months:17,stage:'Sanction',sub_stage:'Sanction Decision',status:'Awaiting Decision',created_at:'2026-12-11T10:00:00Z',step_state:{}};
  const flow={stages,post_sanction_workflow:{enabled:true}};
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    let body={};
    if(path==='/api/session') body=session;
    else if(path==='/api/workflow-master')body={configuration:{stages,products:{PERSONAL_EMPLOYEE:{...flow,tabs:['Summary','Borrower','Financial','Bureau','Bank Summary','Deviation','Query','Fees','TAT','Timeline']}}},menu_catalog:[],revision:3};
    else if(path==='/api/branches/1/cases/APP-DEMO-003')body=record;
    else if(path==='/api/branches/1/cases/APP-DEMO-003/history'||path==='/api/branches/1/cases/APP-DEMO-003/sections'||path==='/api/branches/1/cases/APP-DEMO-003/documents'||path==='/api/branches/1/cases/APP-DEMO-003/queries')body=[];
    else if(path==='/api/los/post-sanction/cases/3')body={application_id:3,application_number:record.application_number,stage:record.stage,sub_stage:record.sub_stage,status:record.status,flow,settings:flow.post_sanction_workflow,roles:['SANCTION'],state:{step_state:{'Sanction Decision':'Pending'},documents:[],conditions:[],approvals:[]},conditions:[],documents:[],templates:{}};
    else if(path==='/api/los/post-sanction/cases/3/options')body={qc_reasons:[],sanction_validity_days:null,payment_mode_rules:[]};
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto('/?branch=1&case=APP-DEMO-003');
  await expect(page.getByLabel('Page breadcrumb')).toContainText('APP-DEMO-003');
  await page.getByRole('button',{name:'Expand stage panel'}).click();
  const stageToggle=page.getByRole('button',{name:'Sanction',exact:true});
  if(await stageToggle.getAttribute('aria-expanded')!=='true') await stageToggle.click();
  await page.getByRole('button',{name:'Sanction Decision',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Approved Credit decision'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Submit sanction for checker'})).toBeVisible();
});
