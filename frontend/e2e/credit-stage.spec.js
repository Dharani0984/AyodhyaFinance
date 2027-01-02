import {test,expect} from '@playwright/test';
import {checkCaseLayout} from './case-layout-checks.js';

for(const scenario of ['credit','presanction','analyst'])test(scenario==='credit'?'Credit application opens the configured allocation workspace':scenario==='analyst'?'Credit Analyst sees approval chain without requesting the restricted inbox':'Pre-Sanction conditions review fits three desktop widths',async({page})=>{
  test.setTimeout(90000);
  const creditSteps=['Credit Allocation','CAM (Credit Appraisal Memo)','Deviations','Recommendation','Credit Approval'].map((label,index)=>({code:label.toLowerCase().replaceAll(' ','_'),label,sort_order:index+1,owner_role:'CREDIT'}));
  const preSteps=['Conditions Review'].map((label,index)=>({code:label.toLowerCase().replaceAll(' ','_'),label,sort_order:index+1,owner_role:'PRESANCTION'}));
  const stages=[{code:'Application',label:'Application',sort_order:1,steps:[{code:'sales_submission',label:'Sales Submission',sort_order:1}]},{code:'Pre-Ops',label:'Pre-Ops',sort_order:2,steps:[{code:'document_scrutiny',label:'Document Scrutiny',sort_order:1}]},{code:'Credit',label:'Credit',sort_order:3,steps:creditSteps},{code:'Pre-Sanction',label:'Pre-Sanction',sort_order:4,steps:preSteps},...['Sanction','Post-Ops','QC','Disbursal'].map((label,index)=>({code:label,label,sort_order:index+5,steps:[{code:label.toLowerCase(),label:`${label} step`,sort_order:1}]}))];
  const session={employee_id:9,employee_code:'CREDIT09',full_name:'Credit Analyst',role_codes:['CREDIT','CREDIT_MANAGER'],permissions:[],branches:[1],review_roles:[[1,'CREDIT']]};
  const record={id:3,application_number:'APP-DEMO-003',customer_code:'CUS-ABCDEF123456',branch_id:1,branch_name:'Branch 1',product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan',sub_product_code:'STANDARD',requested_amount:'300000',tenure_months:17,stage:'Credit',sub_stage:'Credit Allocation',status:'Pending Review',created_at:'2026-12-11T10:00:00Z',step_state:{}};
  const credit={application_id:3,application_number:record.application_number,branch_id:1,stage:'Credit',step:'Credit Allocation',status:'Pending Review',requested_amount:'300000',tenure_months:17,product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan',product_configuration:{credit_workspace:{enabled:true}},roles:['CREDIT','CREDIT_MANAGER'],analyst_candidates:[{id:9,employee_code:'CREDIT09',full_name:'Credit Analyst',role_code:'CREDIT',role_name:'Credit'}],bureau_summary:{score:710,active_loans:[],dpd:[],enquiries:[],written_off:false,settled:false},appraisals:[],deviations:[],conditions:[],assignments:[],condition_templates:[],step_state:{}};
  if(scenario==='presanction'){
    Object.assign(session,{role_codes:['PRESANCTION'],review_roles:[[1,'PRESANCTION']]});
    Object.assign(record,{stage:'Pre-Sanction',sub_stage:'Conditions Review',fee_breakup_locked:true,fee_breakup:{gross_sanctioned_amount:'300000',net_disbursal:'297500',total_fees:'2500',apr_pct:'27.4',charges:[{charge_code:'DOCUMENT',name:'Documentation charge',base:'2000',gst:'500',total:'2500'}]}});
    Object.assign(credit,{stage:'Pre-Sanction',step:'Conditions Review',roles:['PRESANCTION'],assigned_analyst_name:'Demo Officer',priority:'HIGH',tat_due_at:'2099-01-02T10:00:00Z',loan_number:{loan_number:'AF-DEMO-01'}});
  }
  if(scenario==='analyst'){
    Object.assign(session,{role_codes:['CREDIT_ANALYST'],review_roles:[[1,'CREDIT_ANALYST']]});
    Object.assign(record,{sub_stage:'Credit Approval'});
    Object.assign(credit,{step:'Credit Approval',roles:['CREDIT_ANALYST']});
  }
  let inboxRequests=0;
  let assigned=scenario==='analyst';
  let currentStep=scenario==='analyst'?'Credit Approval':'Credit Allocation';
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    let body={};
    if(path==='/api/los/credit/approval-inbox'){
      inboxRequests++;
      if(scenario==='analyst')return route.fulfill({status:403,contentType:'application/json',body:JSON.stringify({detail:'Credit Approval inbox access denied'})});
      body={items:[]};
    }
    else if(path==='/api/session') body=session;
    else if(path==='/api/workflow-master')body={configuration:{stages,products:{PERSONAL_EMPLOYEE:{stages,tabs:['Summary','Borrower','Financial','Bureau','Bank Summary','Deviation','Query','Fees','TAT','Timeline']}}},menu_catalog:[],revision:2};
    else if(path==='/api/branches/1/cases/APP-DEMO-003')body=record;
    else if(path==='/api/branches/1/cases/APP-DEMO-003/history'||path==='/api/branches/1/cases/APP-DEMO-003/sections'||path==='/api/branches/1/cases/APP-DEMO-003/documents'||path==='/api/branches/1/cases/APP-DEMO-003/queries')body=[];
    else if(path==='/api/los/credit/cases/3')body=currentStep==='Credit Approval'?{...credit,step:currentStep,assigned_analyst_id:9,assigned_analyst_name:'Credit Analyst',current_approval:{id:1,chain_version:1,role_code:'CREDIT_MANAGER',status:'PENDING',approver_name:'Credit Manager',started_at:'2026-12-13T10:00:00'},approval_chain:[{id:1,chain_version:1,level_order:1,role_code:'CREDIT_MANAGER',status:'PENDING',approver_name:'Credit Manager',started_at:'2026-12-13T10:00:00'}],appraisals:[{id:2,version:1,created_by:8,recommendation:{amount:'300000',tenure_months:17,annual_rate_pct:'26'}}],recommendation:{maker_id:8,decision:'APPROVE',payload:{remarks:'Reviewed'}}}:assigned?{...credit,step:currentStep,assigned_analyst_id:9,assigned_analyst_name:'Credit Analyst',appraisals:[{id:2,version:1,created_by:8,recommendation:{amount:'300000',tenure_months:17,annual_rate_pct:'26'}}],recommendation:{maker_id:8,decision:'APPROVE',payload:{remarks:'Reviewed'}}}:credit;
    else if(path==='/api/los/credit/queue')body={items:[{id:3,branch_id:1,stage:'Credit',sub_stage:assigned?'CAM (Credit Appraisal Memo)':'Credit Allocation',application_number:record.application_number,requested_amount:record.requested_amount,product_code:record.product_code,assigned_analyst_id:assigned?9:null,assigned_analyst_name:assigned?'Credit Analyst':null,analyst_candidates:credit.analyst_candidates.map(person=>({...person,workload:1})),tat_age_hours:1}]};
    else if(path==='/api/los/credit/cases/3/allocate'&&route.request().method()==='POST'){assigned=true;currentStep='CAM (Credit Appraisal Memo)';body={application_id:3,analyst:{id:9,full_name:'Credit Analyst'}};}
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto('/?branch=1&case=APP-DEMO-003');
  await expect(page.getByText('CUS-ABCDEF123456',{exact:true})).toBeVisible();
  await expect(page.getByText('Not assigned',{exact:true})).toBeVisible();
  if(scenario==='analyst'){
    const tabs=page.getByRole('navigation',{name:'Application data tabs'});
    await expect(tabs).toHaveCount(0);
    await page.getByRole('navigation',{name:'Case workflow stages'}).getByRole('button',{name:/^Application\./}).click();
    await tabs.getByRole('button',{name:'Borrower',exact:true}).click();
    await expect(page.locator('input[name="full_name"]')).toBeEnabled();
    await expect(page.locator('input[name="change_reason"]')).toBeVisible();
    await tabs.getByRole('button',{name:'PSR',exact:true}).click();
    await expect(tabs.getByRole('button',{name:'PSR',exact:true})).toBeInViewport();
    await page.getByRole('navigation',{name:'Case workflow stages'}).getByRole('button',{name:/^Credit\./}).click();
    await expect(tabs).toHaveCount(0);
    await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Credit Approval',exact:true}).click();
    await page.locator('.credit-approval-popup-buttons').getByRole('button',{name:'Credit Approval',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Required approval levels'})).toBeVisible();
    await expect(page.getByRole('heading',{name:'Waiting for my approval'})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Approve',exact:true})).toHaveCount(0);
    await expect(page.getByText(/waiting for Credit Manager/)).toBeVisible();
    await page.getByRole('button',{name:'Close details'}).click();
    await checkCaseLayout(page,'Credit','Credit Approval',width=>test.info().outputPath('analyst-approval-'+width+'.png'));
    expect(inboxRequests).toBe(0);
    await expect(page.getByText('Credit Approval inbox access denied')).toHaveCount(0);
    return;
  }
  if(scenario==='presanction'){
    await expect(page.getByRole('heading',{name:'Conditions review',exact:true,level:3})).toBeVisible();
    await expect(page.getByRole('button',{name:'Add condition'})).toBeVisible();
    await expect(page.getByRole('button',{name:'Complete conditions review'})).toBeDisabled();
    await expect(page.getByText('Add at least one condition before completing review.')).toBeVisible();
    await page.getByRole('button',{name:'Add condition'}).click();
    await page.getByLabel('Review remarks').fill('Reviewed synthetic condition');
    await expect(page.getByRole('button',{name:'Complete conditions review'})).toHaveAccessibleDescription(/Condition 1 requires/);
    await page.getByLabel('Description').fill('Synthetic evidence');
    await page.getByLabel('Owner role').fill('POSTOPS');
    await page.getByLabel('Due stage').fill('Post-Ops');
    await expect(page.getByRole('button',{name:'Complete conditions review'})).toBeEnabled();
    const feeButton=page.getByRole('button',{name:'Fee breakup',exact:true});
    const stepButton=page.getByRole('button',{name:'Step details'});
    for(const width of [1366,1920,1015,390]){
      await page.setViewportSize({width,height:width===390?720:900});
      await expect(page.locator('.credit-compact-status')).toHaveCount(0);
      await page.mouse.move(1,1);
      await stepButton.evaluate(el=>el.blur());
      await expect(stepButton).toBeVisible();
      expect((await stepButton.boundingBox()).width).toBeLessThanOrEqual(45);
      await expect(page.locator('.fee-breakup-panel')).toHaveCount(0);
      await feeButton.click();
      const feeDialog=page.getByRole('dialog',{name:'Fee breakup · Accepted at sanction'});
      await expect(feeDialog).toBeVisible();
      await expect(feeDialog).toContainText('₹ 3,00,000');
      await expect(feeDialog).toContainText('₹ 2,97,500');
      await expect(feeDialog).toContainText('Documentation charge');
      await expect(feeDialog).toContainText('27.4%');
      const feeBounds=await feeDialog.boundingBox();
      expect(feeBounds.x).toBeGreaterThanOrEqual(0);
      expect(feeBounds.x+feeBounds.width).toBeLessThanOrEqual(width+1);
      await page.keyboard.press('Escape');
      await expect(feeDialog).toHaveCount(0);
      await expect(feeButton).toBeFocused();
      await stepButton.click();
      const info=page.getByRole('dialog',{name:'Conditions Review · Details'});
      await expect(info).toContainText('AF-DEMO-01');
      await expect(info).toContainText('Demo Officer');
      await expect(info).toContainText('HIGH');
      await expect(info).toContainText('Due');
      await info.getByRole('button',{name:'Close details'}).click();
      await expect(stepButton).toBeFocused();
      await expect(page.getByLabel('Review remarks')).toHaveValue('Reviewed synthetic condition');
      await expect(page.getByLabel('Description')).toHaveValue('Synthetic evidence');
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      await page.screenshot({path:test.info().outputPath('compact-conditions-'+width+'.png')});
    }
    await checkCaseLayout(page,'Pre-Sanction','Conditions Review',width=>test.info().outputPath('presanction-'+width+'.png'));
    await page.getByRole('button',{name:'Remove condition 1'}).click();
    await expect(page.getByRole('button',{name:'Complete conditions review'})).toBeDisabled();

    return;
  }

  await page.getByRole('button',{name:'Credit Allocation',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Cases to assign · Branch 1'})).toBeVisible();
  await checkCaseLayout(page,'Credit','Credit Allocation',width=>test.info().outputPath('credit-'+width+'.png'));
  await expect(page.getByRole('button',{name:'Step details'})).toHaveAccessibleDescription(/TAT not started/);
  await expect(page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Credit Allocation'})).toBeVisible();
  await expect(page.getByText('Choose an analyst to enable manual assignment.')).toBeVisible();
  await page.getByLabel('Credit Analyst for APP-DEMO-003').selectOption('9');
  await page.getByRole('button',{name:'Assign',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Credit Appraisal Memo'})).toBeVisible();
  await expect(page.getByRole('status').getByText('Assigned to Credit Analyst')).toBeVisible();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const measurements=await page.evaluate(()=>{
      const summary=document.querySelector('.case-summary-strip')?.getBoundingClientRect();
      const layout=document.querySelector('.application-detail-layout')?.getBoundingClientRect();
      const nav=document.querySelector('.application-detail-menu')?.getBoundingClientRect();
      return {viewport:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,
        summaryRight:summary?.right,layoutTop:layout?.top,summaryBottom:summary?.bottom,
        navLeft:nav?.left,navRight:nav?.right,navWidth:nav?.width};
    });
    expect(measurements.scroll).toBeLessThanOrEqual(measurements.viewport);
    expect(measurements.layoutTop).toBeGreaterThanOrEqual(measurements.summaryBottom-1);
    expect(measurements.navLeft).toBeGreaterThanOrEqual(0);
    expect(measurements.navRight).toBeLessThanOrEqual(measurements.viewport);
    expect(measurements.navWidth).toBeGreaterThan(200);
    expect(measurements.summaryRight).toBeLessThanOrEqual(measurements.viewport);
  }
  for(const [step,heading] of [
    ['Credit Allocation','Cases to assign · Branch 1'],
    ['CAM (Credit Appraisal Memo)','Credit Appraisal Memo'],
    ['Deviations','Deviations'],
    ['Recommendation','Recommendation'],
    ['Credit Approval','Credit Approval'],
  ]){
    currentStep=step;
    await page.getByRole('button',{name:step,exact:true}).click();
    if(['Recommendation','Deviations'].includes(step)){
      const status=page.getByRole('button',{name:'Step details'});
      await expect(status).toHaveAccessibleDescription(new RegExp(heading));
    }else await expect(page.getByRole('heading',{name:heading,exact:true})).toBeVisible();
    if(step!=='Credit Allocation'){
      await checkCaseLayout(page,'Credit',undefined,width=>test.info().outputPath('credit-'+step.replaceAll(/[^a-zA-Z]+/g,'-')+'-'+width+'.png'));
      await expect(page.getByLabel('CIBIL score')).toHaveCount(0);
      if(step==='Credit Approval'){
        await page.locator('.credit-approval-popup-buttons').getByRole('button',{name:'Credit Approval',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Required approval levels'})).toBeVisible();
        const approve=page.getByRole('button',{name:'Approve',exact:true});
        await expect(approve).toHaveAccessibleDescription(/two characters/);
        await page.getByLabel('Approval remarks').fill('Synthetic approval review');
        await page.getByLabel('Sanction validity (days)').fill('0');
        await expect(approve).toHaveAccessibleDescription(/1 to 3650 days/);
        await page.getByLabel('Sanction validity (days)').fill('30');
        await expect(approve).toBeEnabled();
        await page.getByRole('button',{name:'Close details'}).click();
        await checkCaseLayout(page,'Credit',undefined,width=>test.info().outputPath('credit-approval-'+width+'.png'));
      }
      else if(step==='CAM (Credit Appraisal Memo)'){
        const tabs=page.getByRole('navigation',{name:'CAM checklist'});
        if(await tabs.count()){
          for(const label of ['Applicant','Income and obligations','Bureau','Bank analysis','Eligibility','Proposed terms','Summary']){
            const tab=tabs.getByRole('button',{name:new RegExp(label,'i')}).first();
            if(await tab.count()&&await tab.isEnabled()){
              await tab.click();
              await checkCaseLayout(page,'Credit',undefined,width=>test.info().outputPath('cam-'+label.replaceAll(' ','-')+'-'+width+'.png'));
            }
          }
        }
      }
      else if(step==='Deviations') await expect(page.getByText('No pending deviations. Review the results before continuing.')).toBeVisible();
      else if(step==='Recommendation') await expect(page.getByRole('heading',{name:'Recommendation',exact:true,level:3})).toBeVisible();
    }
  }
});
