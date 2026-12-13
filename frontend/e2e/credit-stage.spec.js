import {test,expect} from '@playwright/test';

test('Credit application opens the configured allocation workspace',async({page})=>{
  const creditSteps=['Credit Allocation','CAM (Credit Appraisal Memo)','Deviations','Recommendation','Credit Approval'].map((label,index)=>({code:label.toLowerCase().replaceAll(' ','_'),label,sort_order:index+1,owner_role:'CREDIT'}));
  const preSteps=['Conditions Review'].map((label,index)=>({code:label.toLowerCase().replaceAll(' ','_'),label,sort_order:index+1,owner_role:'PRESANCTION'}));
  const stages=[{code:'Application',label:'Application',sort_order:1,steps:[{code:'sales_submission',label:'Sales Submission',sort_order:1}]},{code:'Pre-Ops',label:'Pre-Ops',sort_order:2,steps:[{code:'document_scrutiny',label:'Document Scrutiny',sort_order:1}]},{code:'Credit',label:'Credit',sort_order:3,steps:creditSteps},{code:'Pre-Sanction',label:'Pre-Sanction',sort_order:4,steps:preSteps},...['Sanction','Post-Ops','QC','Disbursal'].map((label,index)=>({code:label,label,sort_order:index+5,steps:[{code:label.toLowerCase(),label:`${label} step`,sort_order:1}]}))];
  const session={employee_id:9,employee_code:'CREDIT09',full_name:'Credit Analyst',role_codes:['CREDIT'],permissions:[],branches:[1],review_roles:[[1,'CREDIT']]};
  const record={id:3,application_number:'APP-DEMO-003',branch_id:1,branch_name:'Branch 1',product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan',sub_product_code:'STANDARD',requested_amount:'300000',tenure_months:17,stage:'Credit',sub_stage:'Credit Allocation',status:'Pending Review',created_at:'2026-12-11T10:00:00Z',step_state:{}};
  const credit={application_id:3,application_number:record.application_number,branch_id:1,stage:'Credit',step:'Credit Allocation',status:'Pending Review',requested_amount:'300000',tenure_months:17,product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan',product_configuration:{credit_workspace:{enabled:true}},roles:['CREDIT'],analyst_candidates:[{id:9,employee_code:'CREDIT09',full_name:'Credit Analyst',role_code:'CREDIT',role_name:'Credit'}],bureau_summary:{score:710,active_loans:[],dpd:[],enquiries:[],written_off:false,settled:false},appraisals:[],deviations:[],conditions:[],assignments:[],condition_templates:[],step_state:{}};
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    let body={};
    if(path==='/api/workflow-master')body={configuration:{stages,products:{PERSONAL_EMPLOYEE:{stages,tabs:['Summary','Borrower','Financial','Bureau','Bank Summary','Deviation','Query','Fees','TAT','Timeline']}}},menu_catalog:[],revision:2};
    else if(path==='/api/branches/1/cases/APP-DEMO-003')body=record;
    else if(path==='/api/branches/1/cases/APP-DEMO-003/history'||path==='/api/branches/1/cases/APP-DEMO-003/sections'||path==='/api/branches/1/cases/APP-DEMO-003/documents'||path==='/api/branches/1/cases/APP-DEMO-003/queries')body=[];
    else if(path==='/api/los/credit/cases/3')body=credit;
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto('/?branch=1&case=APP-DEMO-003');
  await page.getByRole('button',{name:'Expand stage panel'}).click();
  await page.getByRole('button',{name:'Credit',exact:true}).click();
  await page.getByRole('button',{name:'Credit Allocation',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Assign this case'})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Unassigned cases · Branch 1'})).toBeVisible();
  await expect(page.getByText('TAT not started')).toBeVisible();
  await expect(page.getByRole('navigation',{name:'Case workflow stages'}).getByRole('button',{name:'Credit Allocation'})).toBeVisible();
});
