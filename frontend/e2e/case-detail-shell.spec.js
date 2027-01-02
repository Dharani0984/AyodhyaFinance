import {test, expect} from '@playwright/test';
import {checkCaseLayout,syntheticDocumentPng,syntheticDocumentPdf} from './case-layout-checks.js';

async function openCaseFixture(page,{extraDocuments=false,salesSubmission=false,referenceLayout=false,longCase=false,historyRecords=[],editor=false,otpMode=false}={}){
  const stages=[
    {code:'Application',label:'Application',sort_order:1,menus:[
      {code:'borrower',label:'Borrower details',screen_key:'Borrower',sort_order:1,active:true,submenus:[]},
      {code:'financial',label:'Financial',screen_key:'Financial',sort_order:2,active:true,submenus:[]},
      {code:'documents',label:'Documents',screen_key:'Rejected Docs',sort_order:3,active:true,submenus:[]},
    ],steps:[{code:'lead-registration',label:'Lead Registration',sort_order:1},{code:'application-entry',label:'Application Entry',sort_order:2},{code:'documents_upload',label:'Documents Upload',sort_order:3}]},
    {code:'Pre-Ops',label:'Pre-Ops',sort_order:2,steps:[{code:'document-scrutiny',label:'Document Scrutiny',sort_order:1}]},
    ...['Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'].map((label,index)=>({code:label,label,sort_order:index+3,steps:[{code:label.toLowerCase(),label:`${label} review`,sort_order:1}]})),
  ];
  const session={employee_id:9,employee_code:'ADMIN09',full_name:'Admin User',role_codes:['SUPER_ADMIN'],permissions:['*'],branches:[1],access_admin:true,policy_admin:true};
  if(editor)Object.assign(session,{role_codes:['SM'],stage_roles:[[1,'SM']]});
  const savedSections=otpMode?[{section_code:'borrower',payload:{full_name:'Synthetic customer',customer_type:'INDIVIDUAL'},completion_status:'DRAFT'}]:[];
  const changes=[];
  const pageErrors=[];page.on('pageerror',error=>pageErrors.push(error.message));
  let documentReview='PENDING';
  const document={id:44,file_name:'PAN.pdf',stage:'Application',sub_stage:'Documents Upload',category:'pan',
    size_bytes:2048,mime_type:'application/pdf',review_status:documentReview,uploaded_at:'2026-12-11T10:00:00Z'};
  const applicationNumber=longCase?'DEMO-BRANCH-PERSONAL-2027-000001':'APP-DEMO-003';
  const record={id:3,application_number:applicationNumber,branch_id:1,branch_name:'Branch 1',
    sourcing_employee_name_snapshot:'Sample BM',sourcing_employee_role_snapshot:'BM',product_code:'PERSONAL_LOAN',
    product_name:'Personal / Employee Loan',sub_product_code:'STANDARD',requested_amount:'300000',tenure_months:17,
    product_configuration:{required_documents:['aadhaar','pan','address_proof','photograph','salary_slips','employment_id']},
    document_checklist:[],
    stage:'Application',sub_stage:'Application Entry',status:'Draft',created_at:'2026-12-11T10:00:00Z',step_state:{'Lead Registration':'Completed','Application Entry':'In Progress'}};
  if(otpMode)Object.assign(record,{customer_edit_otp_mode:'TEST',assignee_user_id:9,customer_name:'Synthetic customer'});
  if(longCase){record.customer_name='Synthetic Demo Customer';record.customer_code='CUS-DEMO-000001';record.loan_number='AF-DEMO-000001';record.status='Credit approved';record.stage='Sanction';record.sub_stage='Sanction review';}
  if(referenceLayout){record.customer_name='Demo Customer'; record.customer_mobile='98XXXXXX01';}
  if(salesSubmission){
    stages[0].steps.push({code:'sales_submission',label:'Sales Submission',sort_order:4});
    record.sub_stage='Sales Submission';
  }
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    let body={};
    if(path==='/api/session') body=session;
    else if(path==='/api/workflow-master')body={configuration:{stages,products:{PERSONAL_LOAN:{stages,tabs:['Summary','Borrower','Documents','Timeline']}}},revision:1};
    else if(path==='/api/branches/1/cases')body=[record];
    else if(path===`/api/branches/1/cases/${applicationNumber}`)body=record;
    else if(path===`/api/branches/1/cases/${applicationNumber}/readiness`&&salesSubmission)body={ready:false,items:[{rule_code:'TEST',tab:'Documents',label:'Synthetic required document',done:false}]};
    else if(path===`/api/branches/1/cases/${applicationNumber}/readiness`&&referenceLayout)body={ready:false,items:[{rule_code:'CUSTOMER',label:'Customer details',tab:'Borrower',done:true},{rule_code:'CONTACT',label:'Contact details',tab:'Borrower',done:true},{rule_code:'DOC',label:'Mandatory documents',tab:'Documents',done:false},{rule_code:'FIN',label:'Financial details',tab:'Financial',done:false}]};
    else if(path===`/api/branches/1/cases/${applicationNumber}/stage-move`)body={
      stage:record.stage,step:record.sub_stage,status:record.status,
      pending_action:'Complete application entry',eligible_roles:['SM'],assignee_name:'Sample BM',next_stage:'Pre-Ops',
      pending_items:[{label:'Complete financial details',tab:'Financial',eligible_role:'SM'}],
      permissions:{raise:true},history:[],events:[],moves:[],
      tat:{total_seconds:3660,stage_totals:{Application:3660},visits:[{stage:'Application',entered_at:'2026-12-11T10:00:00Z',seconds:3660,open:true}]}
    };
    else if(path===`/api/branches/1/cases/${applicationNumber}/history`)body=historyRecords;
    else if(path===`/api/branches/1/cases/${applicationNumber}/sections`)body=savedSections;
    else if(path===`/api/branches/1/cases/${applicationNumber}/sections/borrower`&&route.request().method()==='PUT'){
      const payload=route.request().postDataJSON();changes.push(payload);
      if(otpMode&&payload.customer_otp!=='123456')return route.fulfill({status:422,contentType:'application/json',body:JSON.stringify({detail:'Invalid test OTP'})});
      savedSections[0]={section_code:'borrower',payload:payload.payload,completion_status:payload.completion_status};body={};
    }
    else if(path===`/api/branches/1/cases/${applicationNumber}/queries`)body=[];
    else if(path===`/api/branches/1/cases/${applicationNumber}/documents`)body=[{...document,review_status:documentReview},...(extraDocuments?[{...document,id:45,file_name:'Synthetic-long-document-name-for-mobile-preview.png',mime_type:'image/png',category:'photograph',review_status:'VERIFIED'},{...document,id:46,file_name:'Synthetic.txt',mime_type:'text/plain',review_status:'VERIFIED'}]:[])];
    else if(path.endsWith('/documents/45/download'))return route.fulfill({contentType:'image/png',body:syntheticDocumentPng});
    else if(path.endsWith('/documents/44/download'))return route.fulfill({contentType:'application/pdf',body:syntheticDocumentPdf()});
    else if(path===`/api/branches/1/cases/${applicationNumber}/documents/44`&&route.request().method()==='PATCH'){
      documentReview=route.request().postDataJSON().review_status;body={review_status:documentReview};
    }
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto(`/?branch=1&case=${applicationNumber}`);
  return {pageErrors,changes};
}

test('application case opens with compact ribbon, summary and configured workflow accordion',async({page})=>{
  await page.setViewportSize({width:1366,height:900});
  const {pageErrors}=await openCaseFixture(page);
  await expect(page.getByLabel('Page breadcrumb')).toContainText('APP-DEMO-003');
  await expect(page.getByLabel('Application summary')).toContainText('Branch 1');
  await expect(page.getByLabel('Application summary')).toContainText('₹ 3,00,000');
  await expect(page.getByRole('navigation',{name:'Case workflow stages'})).toBeVisible();
  await expect(page.locator('.case-stage-navigation.is-tracker')).toBeVisible();
  await expect(page.locator('.app-shell .app-sidebar')).toHaveCSS('width','56px');
  await expect(page.locator('.case-stage-navigation.enterprise-horizontal.is-tracker')).toBeVisible();
  expect(await page.locator('.case-stage-navigation.enterprise-horizontal').evaluate(node=>node.getBoundingClientRect().width)).toBeGreaterThan(1200);
  const narrowContentWidth=await page.locator('.application-detail-content').evaluate(element=>element.getBoundingClientRect().width);
  expect(narrowContentWidth).toBeGreaterThanOrEqual(1250);
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080],[2560,1440]]){
    await page.setViewportSize({width,height});
    const content=page.locator('.application-detail-content');
    const dataTabs=page.getByRole('navigation',{name:'Application data tabs'});
    await expect(dataTabs.getByRole('button',{name:'Co-applicants and guarantors'})).toBeVisible();
    await expect(dataTabs.getByRole('button',{name:'Financial'})).toBeVisible();
    const layout=await dataTabs.evaluate(node=>({wrap:getComputedStyle(node).flexWrap, overflow:getComputedStyle(node).overflowX, tops:[...node.children].map(button=>button.getBoundingClientRect().top)}));
    expect(layout.wrap).toBe('nowrap');expect(layout.overflow).toBe('auto');
    expect(new Set(layout.tops).size).toBe(1);
    await dataTabs.getByRole('button',{name:'PSR',exact:true}).scrollIntoViewIfNeeded();
    await expect(dataTabs.getByRole('button',{name:'PSR',exact:true})).toBeInViewport();
    await dataTabs.evaluate(node=>node.scrollLeft=0);
    await content.evaluate(node=>node.scrollTop=200);
    const dimensions=await page.evaluate(()=>({
      summary:document.querySelector('.case-summary-strip').getBoundingClientRect().bottom,
      content:document.querySelector('.application-detail-content').getBoundingClientRect().top,
      pageWidth:document.documentElement.scrollWidth
    }));
    expect(dimensions.summary).toBeLessThanOrEqual(dimensions.content);
    expect(dimensions.pageWidth).toBeLessThanOrEqual(width);
    await page.screenshot({path:test.info().outputPath('case-'+width+'.png')});
    await content.evaluate(node=>node.scrollTop=0);
  }
  await page.setViewportSize({width:1366,height:900});
  await expect(page.getByRole('navigation',{name:'Case workflow stages'})).toBeVisible();
  await expect(page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Application Entry',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:/^Pre-Ops\./})).toHaveAttribute('aria-disabled','true');
  await expect(page.locator('.application-tabs')).toHaveCount(0);
  const appNav=page.getByRole('navigation',{name:'Main navigation'});
  await expect(appNav.getByRole('button',{name:'Applications'})).toBeVisible();
  await appNav.getByRole('button',{name:'Applications'}).click();
  await expect(appNav.getByRole('button',{name:'Borrower details'})).toBeVisible();
  await appNav.getByRole('button',{name:'Borrower details'}).click();
  await expect(page.locator('.application-tabs')).toHaveCount(0);
  await appNav.getByRole('button',{name:'Applications'}).click();
  await appNav.getByRole('button',{name:'Financial'}).click();
  await expect(page.getByRole('heading',{name:'Employment & Income'})).toBeVisible();
  await expect(page.getByLabel('Employer name')).toBeVisible();
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Documents Upload',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Application · Documents'})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Customer Details'})).toHaveCount(0);
  await expect(page.locator('.pack-management')).toHaveCount(0);
  const documentCategory=page.getByLabel('Document category');
  for(const [code,label] of [['aadhaar','Aadhaar'],['pan','PAN'],['address_proof','Address Proof'],['photograph','Photograph'],['salary_slips','Salary Slips'],['employment_id','Employment ID']]){
    await expect(documentCategory.locator(`option[value="${code}"]`)).toHaveText(label);
  }
  await expect(documentCategory).toHaveValue('aadhaar');
  await documentCategory.selectOption('employment_id');
  await expect(documentCategory).toHaveValue('employment_id');
  await expect(page.getByRole('button',{name:'Verify'})).toBeVisible();
  await page.getByRole('button',{name:'Verify'}).click();
  await expect(page.getByText('VERIFIED')).toBeVisible();
  await expect(page.getByRole('button',{name:/^Sanction\./})).toHaveAttribute('aria-disabled','true');
  await expect(page.getByRole('button',{name:/Sanction review/})).toHaveCount(0);
  await expect(page.locator('.case-stage-flyout')).toHaveCount(0);
  expect(pageErrors).toEqual([]);
  await page.screenshot({path:'test-results/case-detail-shell.png',fullPage:true});
  await page.setViewportSize({width:1920,height:1080});
  await page.reload();
  await expect(page.locator('.case-stage-navigation.is-tracker')).toBeVisible();
  await expect(page.locator('.app-shell .app-sidebar')).toHaveCSS('width','56px');
  const wideContentWidth=await page.locator('.application-detail-content').evaluate(element=>element.getBoundingClientRect().width);
  expect(wideContentWidth).toBeGreaterThan(1500);
  await page.evaluate(()=>localStorage.removeItem('ayodhya-case-stage-panel:ADMIN09'));
  await page.reload();
  await expect(page.locator('.case-stage-navigation.enterprise-horizontal.is-tracker')).toBeVisible();
  await page.getByLabel('Search workspace',{exact:true}).fill('APP-DEMO-003');
  await page.getByLabel('Search workspace',{exact:true}).press('Enter');
  await expect(page.getByRole('heading',{name:'Application register',level:1})).toBeVisible();
  await expect(page.getByLabel('Search applications',{exact:true})).toHaveValue('APP-DEMO-003');
  await expect(page.getByRole('link',{name:'APP-DEMO-003',exact:true})).toBeVisible();
  expect(new URL(page.url()).searchParams.has('case')).toBeFalsy();

});

test('mobile case stage tracker and detail remain inside the viewport',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  const {pageErrors}=await openCaseFixture(page);
  const tracker=page.getByRole('navigation',{name:'Case workflow stages'});
  const summary=page.getByRole('region',{name:'Application summary'});
  await expect(tracker).toBeVisible();
  for(const [width,height] of [[390,844],[680,900],[1024,768]]){
    await page.setViewportSize({width,height});
    await expect(tracker).toBeVisible();
    const position=page.getByRole('region',{name:'Current workflow position'});
    await expect(position).toHaveCount(1);
    await expect(page.locator('.case-stage-current-position').getByRole('region',{name:'Current workflow position'})).toBeVisible();
    await expect(page.locator('.application-detail-content .workflow-position')).toHaveCount(0);
    if(width>=1366){
      const historyAction=page.getByRole('button',{name:'Application history',exact:true});
      await expect.poll(async()=>{const p=await position.boundingBox(),h=await historyAction.boundingBox();return !!p&&!!h&&p.x+p.width<=h.x+1&&p.y<h.y+h.height&&h.y<p.y+p.height;}).toBeTruthy();
    }
    const nodes=tracker.locator('.case-stage-node');
    await expect(nodes).toHaveCount(8);
    await expect.poll(()=>tracker.evaluate(el=>{
      const area=el.getBoundingClientRect();
      const nodes=[...el.querySelectorAll('.case-stage-node')];
      return area.width>250&&nodes.every(node=>{
        const r=node.getBoundingClientRect();
        return r.x>=area.x-1&&r.right<=area.right+1&&r.right<=window.innerWidth&&r.bottom<=area.bottom+1;
      });
    })).toBeTruthy();
    await expect(nodes.first()).toContainText('Application');
    await expect(summary.getByText('Personal / Employee Loan',{exact:false})).toBeVisible();
    const more=summary.getByLabel('More application details');
    await more.click();
    await expect(summary.getByText('Sample BM · BM',{exact:true})).toBeVisible();
    await page.getByRole('dialog',{name:'Application details'}).getByRole('button',{name:'Close details'}).click();
    await nodes.first().click();
    const stepTabs=page.getByRole('navigation',{name:'Workflow step tabs'});
    await expect(stepTabs.getByRole('button',{name:'Application Entry'})).toBeVisible();
    await expect(nodes.last()).toHaveAttribute('aria-disabled','true');
    await expect(page.locator('.case-stage-flyout')).toHaveCount(0);
    await stepTabs.getByRole('button',{name:'Application Entry'}).click();
    await expect(page.getByRole('heading',{name:'Customer Details',exact:true})).toBeVisible();
    if(width===390)await page.screenshot({path:test.info().outputPath('mobile-stage-390.png')});
    await page.getByRole('button',{name:'Application history',exact:true}).click();
    const history=page.getByRole('dialog',{name:'Application history'});
    await expect(history).toBeVisible();
    await expect(history).toContainText('No stage movements recorded yet.');
    await page.keyboard.press('Escape');
    await expect(history).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Application history',exact:true})).toBeFocused();
    await expect(page.getByRole('heading',{name:'Customer Details',exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
  }
  await page.setViewportSize({width:1920,height:1080});
  await expect(page.getByRole('button',{name:'Expand stage panel'})).toHaveCount(0);
  await expect(page.locator('.case-stage-navigation.is-tracker')).toBeVisible();
  expect(pageErrors).toEqual([]);
});


test('document checklist and preview remain usable at narrow and desktop widths',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  const {pageErrors}=await openCaseFixture(page,{extraDocuments:true});
  const tracker=page.getByRole('navigation',{name:'Case workflow stages'});
  await tracker.getByRole('button',{name:/Application\. In progress/}).click();
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:/Documents Upload/}).click();
  const documents=page.getByRole('region',{name:'Document records'});
  await expect(documents).toBeVisible();
  await expect(page.locator('.document-workspace')).toHaveCount(0);
  for(const [width,height] of [[390,844],[680,900],[1024,768],[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    await documents.getByRole('button',{name:'Preview Synthetic-long-document-name-for-mobile-preview.png'}).click();
    const preview=page.getByRole('dialog',{name:'Synthetic-long-document-name-for-mobile-preview.png'});
    await expect(preview.getByRole('img')).toBeVisible();
    await expect.poll(()=>preview.getByRole('img').evaluate(img=>img.complete&&img.naturalWidth>0)).toBeTruthy();
    const bounds=await preview.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1);
    expect(bounds.y+bounds.height).toBeLessThanOrEqual(height+1);
    await page.screenshot({path:test.info().outputPath('documents-'+width+'.png')});
    await preview.getByRole('button',{name:'Close details'}).click();
    await documents.getByRole('button',{name:'Preview PAN.pdf'}).click();
    await expect(page.getByRole('dialog',{name:'PAN.pdf'}).locator('iframe')).toBeVisible();
    await page.keyboard.press('Escape');
    await documents.getByRole('button',{name:'Preview Synthetic.txt'}).click();
    await expect(page.getByRole('dialog',{name:'Synthetic.txt'}).getByText('Preview unavailable for this file type.')).toBeVisible();
    await page.keyboard.press('Escape');
  }
  expect(pageErrors).toEqual([]);
});


test('Application case-shell submission explains incomplete readiness at five widths',async({page})=>{
  await openCaseFixture(page,{salesSubmission:true});
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Sales Submission',exact:true}).click();
  const submit=page.getByRole('button',{name:'Submit to Pre-Ops'});
  await expect(submit).toBeDisabled();
  await expect(submit).toHaveAccessibleDescription('Complete the listed readiness requirements before submitting.');
  await checkCaseLayout(page,'Application','Sales Submission',width=>test.info().outputPath('sales-readiness-'+width+'.png'));
});

test('reference case shows horizontal tracker, compact summary, customer form and calculated readiness',async({page})=>{
  await page.setViewportSize({width:1366,height:768});
  await openCaseFixture(page,{referenceLayout:true});
  const panel=page.getByRole('region',{name:'Application readiness'});
  await expect(panel.getByText('50%',{exact:false})).toBeVisible();
  await expect(page.locator('.app-shell .app-sidebar')).toHaveCSS('width','56px');
  await expect(page.getByRole('heading',{name:'Supporting Documents'})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Customer Details',exact:true})).toBeVisible();
  const notice=page.getByRole('button',{name:'Dismiss message'}); if(await notice.count())await notice.first().click();
  await expect(page.locator('.app-ribbon')).toHaveCSS('background-color','rgb(7, 30, 59)');
  await expect(page.locator('.enterprise-module-nav button.is-active')).toHaveCSS('background-color','rgb(255, 81, 0)');
  await expect(page.locator('.enterprise-module-nav button.is-active')).toHaveCSS('color','rgb(255, 255, 255)');
  await expect(page.locator('.case-stage-node.is-current .case-stage-narrow-label')).toHaveCSS('color','rgb(196, 61, 0)');
  await expect(page.locator('.case-stage-node.is-locked .case-stage-narrow-label').first()).toHaveCSS('color','rgb(20, 36, 60)');
  for(const [width,height] of [[1270,555],[1366,768],[1920,1080],[2560,1440],[390,844]]){
    await page.setViewportSize({width,height});
    const layout=await page.evaluate(()=>{
      const nodes=[...document.querySelectorAll('.case-stage-node')].map(node=>node.getBoundingClientRect());
      const form=document.querySelector('.enterprise-customer-card').getBoundingClientRect();
      const ready=document.querySelector('.enterprise-reference-readiness').getBoundingClientRect();
      return {sameRow:nodes.every(node=>Math.abs(node.top-nodes[0].top)<4),right:ready.left>=form.right-1,below:ready.top>=form.bottom-1,fit:document.documentElement.scrollWidth<=innerWidth+1};
    });
    expect(layout.fit).toBe(true);
    if(width>=1270){expect(layout.sameRow).toBe(true);expect(layout.right).toBe(true);}
    else expect(layout.below).toBe(true);
    await page.screenshot({path:test.info().outputPath('reference-case-'+width+'.png'),fullPage:true});
  }
});

test('long case identifiers and return dialog remain reachable without clipping at zoomed desktop and mobile widths',async({page})=>{
  await page.setViewportSize({width:1366,height:768});
  const {pageErrors}=await openCaseFixture(page,{longCase:true});
  const trigger=page.getByRole('button',{name:'Return to an earlier step',exact:true});
  await expect(trigger).toBeEnabled();
  await page.getByRole('button',{name:/^Pre-Sanction\./}).click();
  await expect(page.getByRole('navigation',{name:'Application data tabs'})).toBeVisible();
  const notice=page.getByRole('button',{name:'Dismiss message'});if(await notice.count())await notice.first().click();
  for(const [width,height] of [[1366,768],[1270,555],[1015,830],[820,600],[390,844],[1920,1080]]){
    await page.setViewportSize({width,height});
    await expect.poll(()=>page.evaluate(()=>{
      const rects=[...document.querySelectorAll('.case-stage-node,.enterprise-case-metrics,.case-common-data-tabs')].map(el=>el.getBoundingClientRect());
      return document.documentElement.scrollWidth<=innerWidth+1&&rects.every(r=>r.left>=-1&&r.right<=innerWidth+1);
    })).toBe(true);
    await trigger.click();
    const dialog=page.getByRole('dialog',{name:'Return to an earlier step'});
    await expect(dialog).toBeVisible();
    await expect(dialog.getByLabel('Return case to')).toBeFocused();
    await dialog.getByLabel('Return case to').selectOption('');
    await expect(dialog.getByRole('button',{name:'Return case',exact:true})).toBeDisabled();
    await expect.poll(()=>dialog.evaluate(el=>{
      const r=el.getBoundingClientRect();
      return el.matches(':modal')&&r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight&&el.scrollWidth<=el.clientWidth+1;
    })).toBe(true);
    await dialog.getByLabel('Return case to').selectOption({label:'Application · Lead Registration'});
    await dialog.getByLabel('Reason for return').fill('Synthetic correction reason');
    await expect(dialog.getByRole('button',{name:'Return case',exact:true})).toBeEnabled();
    await page.screenshot({path:test.info().outputPath('return-case-'+width+'.png')});
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(trigger).toBeFocused();
  }
  expect(pageErrors).toEqual([]);
});


test('Raise query opens the form directly and history is only available after a query exists',async({page})=>{
  await page.setViewportSize({width:1366,height:768});
  await openCaseFixture(page);
  const posted=[];
  let rows=[];
  await page.route('**/api/branches/1/cases/APP-DEMO-003/queries',async route=>{
    if(route.request().method()==='POST'){
      const payload=route.request().postDataJSON();posted.push(payload);
      rows=[{id:8,...payload,status:'OPEN',permissions:{respond:true,clear:false,reopen:false}}];
      return route.fulfill({status:201,contentType:'application/json',body:JSON.stringify(rows[0])});
    }
    return route.fulfill({contentType:'application/json',body:JSON.stringify(rows)});
  });
  const workflow=page.locator('.case-stage-utilities');
  const trigger=workflow.getByRole('button',{name:'Raise query',exact:true});
  const queryAction=workflow.getByRole('button',{name:'Query history',exact:true});
  const borrower=page.getByRole('navigation',{name:'Application data tabs'}).getByRole('button',{name:'Borrower',exact:true});
  const panel=page.getByRole('dialog',{name:'Internal queries'});
  await expect(borrower).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('.internal-query-panel')).toHaveCount(0);
  await expect(queryAction).toHaveCount(0);
  for(const [width,height] of [[1366,768],[1920,1080],[1015,760],[390,720]]){
    await page.setViewportSize({width,height});
    await trigger.click();
    const dialog=page.getByRole('dialog',{name:'Raise query'});
    await expect(dialog.getByLabel('Subject')).toBeFocused();
    await expect(panel).toHaveCount(0);
    await expect(page.getByRole('dialog')).toHaveCount(1);
    await expect(borrower).toHaveAttribute('aria-pressed','true');
    await dialog.getByLabel('Subject').fill('Temporary query');
    const bounds=await dialog.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.y).toBeGreaterThanOrEqual(0);
    expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1);
    expect(bounds.y+bounds.height).toBeLessThanOrEqual(height+1);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
    await page.screenshot({path:test.info().outputPath('query-dialog-'+width+'.png')});
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(trigger).toBeFocused();
  }
  await page.setViewportSize({width:1366,height:768});
  await trigger.click();
  const dialog=page.getByRole('dialog',{name:'Raise query'});
  await expect(dialog.getByLabel('Subject')).toHaveValue('');
  await dialog.getByLabel('Subject').fill('Confirm employer');
  await dialog.getByLabel('Assign to role').selectOption('CREDIT');
  await dialog.getByLabel('Linked field').fill('field-employer_name');
  await dialog.getByLabel('Linked document').selectOption('44');
  await dialog.getByLabel('Due date').fill('2030-01-02T10:30');
  await dialog.getByLabel('Query',{exact:true}).fill('Confirm updated evidence.');
  await dialog.getByRole('button',{name:'Raise query',exact:true}).click();
  await expect(dialog).toHaveCount(0);
  await expect(panel).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await queryAction.click();
  await expect(panel.getByText('Confirm employer')).toBeVisible();
  await expect(panel.getByText('Confirm updated evidence.')).toBeVisible();
  await expect(panel.getByText('1 pending · 1 total')).toBeVisible();
  await expect(panel.getByRole('button',{name:'Raise query',exact:true})).toHaveCount(0);
  await expect(panel.getByRole('button',{name:'Clear',exact:true})).toHaveCount(0);
  expect(posted).toHaveLength(1);
  expect(posted[0]).toMatchObject({subject:'Confirm employer',assigned_role:'CREDIT',linked_field:'field-employer_name',linked_document_id:44,query_text:'Confirm updated evidence.'});
  expect(Number.isNaN(Date.parse(posted[0].due_at))).toBe(false);
  await page.screenshot({path:test.info().outputPath('query-list-1366.png')});
  await panel.getByRole('button',{name:'Close internal queries'}).click();
  await expect(panel).toHaveCount(0);
  await expect(page.locator('.internal-query-panel')).toHaveCount(0);
  await expect(borrower).toHaveAttribute('aria-pressed','true');
  await expect(queryAction).toBeFocused();
  await queryAction.click();
  await expect(panel.getByText('Confirm employer')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(panel).toHaveCount(0);
  await expect(queryAction).toHaveAttribute('aria-expanded','false');
  await expect(queryAction).toBeFocused();
});

test('Application history opens a searchable overlay without changing the current screen',async({page})=>{
  const {pageErrors}=await openCaseFixture(page,{historyRecords:[
    {id:1,from_stage:'Application',from_sub_stage:'Lead Registration',to_stage:'Application',to_sub_stage:'Application Entry',from_status:'Lead',to_status:'Draft',remarks:'Synthetic customer registered',actor_id:7,elapsed_seconds:35,created_at:'2026-12-11T10:00:00Z'},
    {id:2,from_stage:'Pre-Ops',to_stage:'Application',from_status:'Pending Review',to_status:'Draft',remarks:'Synthetic correction requested',actor_id:8,elapsed_seconds:123,created_at:'2026-12-11T11:00:00'}
  ]});
  const trigger=page.getByRole('button',{name:'Application history',exact:true});
  const borrower=page.getByRole('heading',{name:'Customer Details',exact:true});
  await expect(borrower).toBeVisible();
  for(const width of [390,680,1015,1366,1920]){
    await page.setViewportSize({width,height:800});
    await trigger.click();
    const popup=page.getByRole('dialog',{name:'Application history'});
    await expect(popup).toBeVisible();
    await expect(popup.getByRole('row')).toHaveCount(3);
    await expect(popup).toContainText('Synthetic correction requested');
    await expect(popup).toContainText('123 s');
    await expect(popup).toContainText(/04:30:00.*IST/i);
    if(width>=1366)expect(await popup.getByRole('region',{name:'Application history records'}).evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBeTruthy();
    const bounds=await popup.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1);
    expect(bounds.y+bounds.height).toBeLessThanOrEqual(801);
    await popup.getByLabel('Search history').fill('correction');
    await expect(popup.getByRole('status')).toHaveText('1 of 2 records');
    await expect(popup.getByRole('row')).toHaveCount(2);
    await popup.getByLabel('Search history').fill('unmatched');
    await expect(popup.getByText('No matching history records.')).toBeVisible();
    await popup.getByLabel('Search history').clear();
    await page.screenshot({path:test.info().outputPath('history-popup-'+width+'.png')});
    await popup.getByRole('button',{name:'Close application history'}).click();
    await expect(popup).toHaveCount(0);
    await expect(trigger).toBeFocused();
    await expect(borrower).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
  }
  expect(pageErrors).toEqual([]);
});


test('View-only eye opens compact details and retains query hover color',async({page})=>{
  await openCaseFixture(page);
  const eye=page.getByRole('button',{name:'View-only access'});
  await expect(eye).toBeVisible();
  await expect(page.locator('.case-readonly-banner')).toHaveCount(0);
  for(const width of [390,1015,1366,1920]){
    await page.setViewportSize({width,height:800});
    const bounds=await eye.boundingBox();expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);
    await eye.click();
    const popup=page.getByRole('dialog',{name:'View-only access'});
    await expect(popup).toContainText('Decisions are made by the assigned authority role.');
    await page.keyboard.press('Escape');
    await expect(eye).toBeFocused();
  }
  const query=page.getByRole('button',{name:'Raise query',exact:true});
  await page.mouse.move(80,80);
  const before=await query.evaluate(el=>getComputedStyle(el).backgroundColor);
  await query.hover();
  expect(await query.evaluate(el=>getComputedStyle(el).backgroundColor)).toBe(before);
  await page.screenshot({path:test.info().outputPath('view-only-hover.png')});
});

test('Saved customer edits prompt for the configured test OTP and send it only in the envelope',async({page})=>{
  const {changes,pageErrors}=await openCaseFixture(page,{editor:true,otpMode:true});
  await expect(page.getByRole('button',{name:'View-only access'})).toHaveCount(0);
  const name=page.locator('input[name="full_name"]');
  await name.fill('Synthetic corrected customer');
  await page.locator('input[name="change_reason"]').fill('Synthetic correction');
  const save=page.getByRole('button',{name:'Save draft',exact:true});
  await save.click();
  const modal=page.getByRole('dialog',{name:'Customer edit OTP'});
  await expect(modal).toBeVisible();
  await modal.getByRole('button',{name:'Cancel',exact:true}).click();
  await expect(name).toHaveValue('Synthetic corrected customer');
  expect(changes).toHaveLength(0);
  await save.click();
  await modal.getByLabel('Customer OTP',{exact:true}).fill('000000');
  await modal.getByRole('button',{name:'Verify and save'}).click();
  await expect(page.getByText('Invalid test OTP').first()).toBeVisible();
  await page.getByRole('button',{name:'Close alert',exact:true}).click();
  await expect(name).toHaveValue('Synthetic corrected customer');
  await save.click();
  await modal.getByLabel('Customer OTP',{exact:true}).fill('123456');
  await modal.getByRole('button',{name:'Verify and save'}).click();
  await expect.poll(()=>changes.length).toBe(2);
  expect(changes[1]).toMatchObject({customer_otp:'123456',change_reason:'Synthetic correction',payload:{full_name:'Synthetic corrected customer'}});
  expect(changes[1].payload).not.toHaveProperty('customer_otp');
  await expect(modal).toHaveCount(0);
  expect(pageErrors).toEqual([]);
});

test('Historical Pre-Ops customer view keeps real readiness, compact read-only fields and direct document preview',async({page})=>{
  await page.setViewportSize({width:1920,height:1080});
  const {pageErrors}=await openCaseFixture(page,{longCase:true,referenceLayout:true,extraDocuments:true});
  await page.getByRole('button',{name:/^Pre-Ops\./}).click();
  await page.getByRole('navigation',{name:'Application data tabs'}).getByRole('button',{name:'Borrower',exact:true}).click();
  const panel=page.getByRole('region',{name:'Application readiness'});
  await expect(panel).toContainText('50%');
  await expect(panel).toContainText('Application requirements');
  await expect(page.getByLabel('Borrower full name')).toBeDisabled();
  await expect(page.getByRole('button',{name:'Save draft',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Request change',exact:true})).toHaveCount(0);
  const additional=page.getByText('Address & identity details',{exact:true});
  await expect(page.getByLabel('Current address',{exact:true})).not.toBeVisible();
  await additional.click();
  await expect(page.getByLabel('Current address',{exact:true})).toBeVisible();
  await additional.click();
  await page.getByRole('button',{name:'Read-only customer details'}).click();
  await expect(page.getByRole('dialog',{name:'Customer details access'})).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('region',{name:'Supporting document records'})).toHaveCount(0);
  for (const [width,height] of [[1366,768],[1920,1080],[390,844]]) {
    await page.setViewportSize({width,height});
    const form=await page.locator('.enterprise-customer-card').boundingBox();
    const ready=await panel.boundingBox();
    if(width>=1366)expect(ready.x).toBeGreaterThanOrEqual(form.x+form.width-1);
    else expect(ready.y).toBeGreaterThan(form.y);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    await page.screenshot({path:test.info().outputPath('historical-customer-'+width+'.png'),fullPage:true});
  }
  await page.getByRole('button',{name:'Supporting Documents',exact:true}).click();
  const documents=page.getByRole('region',{name:'Supporting document records'});
  await expect(documents.getByRole('row')).toHaveCount(4);
  await expect(documents).toContainText('03:30');
  await documents.getByRole('button',{name:'Preview Synthetic-long-document-name-for-mobile-preview.png'}).click();
  await expect(page.getByRole('dialog',{name:'Synthetic-long-document-name-for-mobile-preview.png'})).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog',{name:'Supporting Documents'})).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('heading',{name:'Customer Details'})).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('Stage and TAT open a right-side overlay without shifting application content',async({page})=>{
  await page.setViewportSize({width:1366,height:768});
  const {pageErrors}=await openCaseFixture(page);
  const launchers=page.getByRole('group',{name:'Stage and TAT'});
  const stageButton=launchers.getByRole('button',{name:'Stage',exact:true});
  const tatButton=launchers.getByRole('button',{name:'TAT',exact:true});
  const drawer=page.getByRole('dialog',{name:'Stage & TAT'});
  const tabs=page.getByRole('navigation',{name:'Application data tabs'});
  await expect(stageButton).toBeVisible();
  await expect(tabs).toBeVisible();
  await expect(drawer).toHaveCount(0);
  const original=await tabs.boundingBox();
  expect(original.y).toBeLessThan(400);
  for(const [width,height] of [[1366,768],[1920,1080],[390,844]]){
    await page.setViewportSize({width,height});
    const before=await tabs.boundingBox();
    await stageButton.click();
    await expect(drawer).toBeVisible();
    await expect(drawer.getByText('Complete application entry')).toBeVisible();
    await expect(drawer.getByRole('button',{name:'Stage Move',exact:true})).toBeVisible();
    const bounds=await drawer.boundingBox();
    expect(Math.abs(bounds.x+bounds.width-width)).toBeLessThan(2);
    expect(bounds.width).toBeLessThanOrEqual(Math.min(width,480)+1);
    expect(bounds.height).toBeLessThanOrEqual(height+1);
    expect(await drawer.evaluate(element=>element.matches(':modal'))).toBe(true);
    const after=await tabs.boundingBox();
    expect(Math.abs(after.y-before.y)).toBeLessThan(2);
    await drawer.getByRole('button',{name:'TAT',exact:true}).click();
    await expect(drawer.getByText('Total elapsed:')).toBeVisible();
    await expect(drawer.getByText('0d 1h 1m 0s').first()).toBeVisible();
    await drawer.getByRole('button',{name:'Close Stage and TAT'}).click();
    await expect(drawer).toHaveCount(0);
    await expect(stageButton).toBeFocused();
    await tatButton.click();
    await expect(drawer.getByText('Total elapsed:')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(drawer).toHaveCount(0);
  }
  await stageButton.click();
  await drawer.getByText('Mandatory pending items (1)',{exact:true}).click();
  await drawer.getByRole('button',{name:'Complete financial details'}).click();
  await expect(drawer).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Employment & Income'})).toBeVisible();
  expect(pageErrors).toEqual([]);
});
