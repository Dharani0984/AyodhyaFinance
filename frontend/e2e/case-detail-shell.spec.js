import {test, expect} from '@playwright/test';
import {checkCaseLayout,syntheticDocumentPng,syntheticDocumentPdf} from './case-layout-checks.js';

async function openCaseFixture(page,{extraDocuments=false,salesSubmission=false,referenceLayout=false}={}){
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
  const pageErrors=[];page.on('pageerror',error=>pageErrors.push(error.message));
  let documentReview='PENDING';
  const document={id:44,file_name:'PAN.pdf',stage:'Application',sub_stage:'Documents Upload',category:'pan',
    size_bytes:2048,mime_type:'application/pdf',review_status:documentReview,uploaded_at:'2026-12-11T10:00:00Z'};
  const record={id:3,application_number:'APP-DEMO-003',branch_id:1,branch_name:'Branch 1',
    sourcing_employee_name_snapshot:'Sample BM',sourcing_employee_role_snapshot:'BM',product_code:'PERSONAL_LOAN',
    product_name:'Personal / Employee Loan',sub_product_code:'STANDARD',requested_amount:'300000',tenure_months:17,
    product_configuration:{required_documents:['aadhaar','pan','address_proof','photograph','salary_slips','employment_id']},
    document_checklist:[],
    stage:'Application',sub_stage:'Application Entry',status:'Draft',created_at:'2026-12-11T10:00:00Z',step_state:{'Lead Registration':'Completed','Application Entry':'In Progress'}};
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
    else if(path==='/api/branches/1/cases/APP-DEMO-003')body=record;
    else if(path==='/api/branches/1/cases/APP-DEMO-003/readiness'&&salesSubmission)body={ready:false,items:[{rule_code:'TEST',tab:'Documents',label:'Synthetic required document',done:false}]};
    else if(path==='/api/branches/1/cases/APP-DEMO-003/readiness'&&referenceLayout)body={ready:false,items:[{rule_code:'CUSTOMER',label:'Customer details',tab:'Borrower',done:true},{rule_code:'CONTACT',label:'Contact details',tab:'Borrower',done:true},{rule_code:'DOC',label:'Mandatory documents',tab:'Documents',done:false},{rule_code:'FIN',label:'Financial details',tab:'Financial',done:false}]};
    else if(path==='/api/branches/1/cases/APP-DEMO-003/history')body=[];
    else if(path==='/api/branches/1/cases/APP-DEMO-003/sections'||path==='/api/branches/1/cases/APP-DEMO-003/queries')body=[];
    else if(path==='/api/branches/1/cases/APP-DEMO-003/documents')body=[{...document,review_status:documentReview},...(extraDocuments?[{...document,id:45,file_name:'Synthetic-long-document-name-for-mobile-preview.png',mime_type:'image/png',category:'photograph',review_status:'VERIFIED'},{...document,id:46,file_name:'Synthetic.txt',mime_type:'text/plain',review_status:'VERIFIED'}]:[])];
    else if(path.endsWith('/documents/45/download'))return route.fulfill({contentType:'image/png',body:syntheticDocumentPng});
    else if(path.endsWith('/documents/44/download'))return route.fulfill({contentType:'application/pdf',body:syntheticDocumentPdf()});
    else if(path==='/api/branches/1/cases/APP-DEMO-003/documents/44'&&route.request().method()==='PATCH'){
      documentReview=route.request().postDataJSON().review_status;body={review_status:documentReview};
    }
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto('/?branch=1&case=APP-DEMO-003');
  return {pageErrors};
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
    const fits=await dataTabs.evaluate(node=>node.scrollWidth<=node.clientWidth);expect(fits).toBe(true);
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
  await page.getByRole('button',{name:'Expand stage panel'}).click();
  await expect(page.getByRole('navigation',{name:'Case workflow stages'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Application Entry'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Pre-Ops'})).toHaveAttribute('aria-expanded','false');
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
  await page.getByRole('button',{name:'Documents Upload'}).click();
  await expect(page.getByRole('heading',{name:'Application · Documents'})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Borrower'})).toHaveCount(0);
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
  await page.getByRole('button',{name:'Sanction',exact:true}).click();
  await expect(page.getByRole('button',{name:/Sanction review/})).toBeDisabled();
  await expect(page.locator('.pack-management')).toHaveCount(0);
  await page.getByRole('button',{name:'Pre-Ops',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Document Scrutiny'})).toBeVisible();
  expect(pageErrors).toEqual([]);
  await page.screenshot({path:'test-results/case-detail-shell.png',fullPage:true});
  await page.setViewportSize({width:1920,height:1080});
  await page.reload();
  await expect(page.locator('.case-stage-navigation.is-expanded')).toBeVisible();
  await expect(page.locator('.application-detail-menu.case-stage-navigation')).toHaveCSS('width','232px');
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
    await more.click();
    await nodes.first().click();
    const flyout=page.getByRole('group',{name:'Application steps'});
    await expect(flyout).toBeVisible();
    const bounds=await flyout.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);
    await expect(flyout.getByRole('button',{name:'Application Entry'})).toBeVisible();
    await flyout.getByRole('button',{name:'Application Entry'}).focus();
    await page.keyboard.press('Escape');
    await expect(flyout).toHaveCount(0);
    await expect(nodes.first()).toBeFocused();
    await nodes.last().click();
    const last=page.getByRole('group',{name:'Disbursal steps'});
    await expect(last).toBeVisible();
    await expect(last.getByRole('button',{name:/Disbursal review/})).toBeDisabled();
    const lastBounds=await last.boundingBox();
    expect(lastBounds.x).toBeGreaterThanOrEqual(0);
    expect(lastBounds.x+lastBounds.width).toBeLessThanOrEqual(width);
    if(width===390)await page.screenshot({path:test.info().outputPath('mobile-stage-390.png')});
    await page.keyboard.press('Escape');
    await nodes.first().click();
    await flyout.getByRole('button',{name:'Application Entry'}).click();
    await expect(page.getByRole('heading',{name:'Borrower',exact:true})).toBeVisible();
    await expect(flyout).toHaveCount(0);
    await page.getByRole('button',{name:'Application history',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Application history',exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
  }
  await page.setViewportSize({width:1920,height:1080});
  await expect(page.getByRole('button',{name:'Expand stage panel'})).toBeVisible();
  await page.getByRole('button',{name:'Expand stage panel'}).click();
  await expect(page.locator('.case-stage-navigation.is-expanded')).toBeVisible();
  expect(pageErrors).toEqual([]);
});


test('document checklist and preview remain usable at narrow and desktop widths',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  const {pageErrors}=await openCaseFixture(page,{extraDocuments:true});
  const tracker=page.getByRole('navigation',{name:'Case workflow stages'});
  await tracker.getByRole('button',{name:/Application\. In progress/}).click();
  await page.getByRole('group',{name:'Application steps'}).getByRole('button',{name:/Documents Upload/}).click();
  const workspace=page.locator('.document-workspace');
  await expect(workspace).toBeVisible();
  const imageButton=workspace.getByRole('button',{name:'Preview Synthetic-long-document-name-for-mobile-preview.png'});
  await imageButton.click();
  await expect(imageButton).toHaveAttribute('aria-pressed','true');
  const preview=workspace.getByRole('region',{name:'Document preview'});
  await expect(preview.getByRole('img')).toBeVisible();
  await expect.poll(()=>preview.getByRole('img').evaluate(img=>img.complete&&img.naturalWidth>0)).toBeTruthy();
  for(const [width,height] of [[390,844],[680,900],[1024,768],[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    await workspace.scrollIntoViewIfNeeded();
    const bounds=await workspace.evaluate(el=>{
      const a=el.getBoundingClientRect(),l=el.querySelector('.document-checklist').getBoundingClientRect(),p=el.querySelector('.document-preview').getBoundingClientRect();
      return {width:a.width,left:a.left,right:a.right,listWidth:l.width,listBottom:l.bottom,previewWidth:p.width,previewTop:p.top,previewHeight:p.height,viewport:document.documentElement.clientWidth};
    });
    await expect.poll(()=>preview.evaluate(el=>{
      const p=el.getBoundingClientRect(),img=el.querySelector('img')?.getBoundingClientRect();
      return !!img&&img.left>=p.left-1&&img.right<=p.right+1&&img.top>=p.top-1&&img.bottom<=p.bottom+1;
    })).toBeTruthy();
    if(width>=1366)await expect.poll(()=>page.locator('.application-detail-layout').evaluate(el=>{
      const menu=el.querySelector(':scope > .application-detail-menu').getBoundingClientRect();
      const content=el.querySelector('.application-detail-content').getBoundingClientRect();
      return menu.right<=content.left+1||menu.bottom<=content.top+1;
    })).toBeTruthy();
    await preview.scrollIntoViewIfNeeded();
    await page.screenshot({path:test.info().outputPath('documents-'+width+'.png')});
    if(width<=680){
      expect(bounds.previewTop).toBeGreaterThanOrEqual(bounds.listBottom-1);
      expect(bounds.previewWidth).toBeGreaterThanOrEqual(bounds.width-4);
    }
    if(width<=1024)await expect(workspace.getByRole('button',{name:'Resize document checklist'})).toHaveCount(0);
    else await expect(workspace.getByRole('button',{name:'Resize document checklist'})).toBeVisible();
    expect(bounds.previewHeight).toBeGreaterThanOrEqual(240);
    expect(bounds.right).toBeLessThanOrEqual(bounds.viewport+1);
    await workspace.getByRole('button',{name:'Preview PAN.pdf'}).click({timeout:5000});
    await expect(preview.locator('iframe[title="Preview PAN.pdf"]')).toBeVisible();
    await workspace.getByRole('button',{name:'Preview Synthetic.txt'}).click({timeout:5000});
    await expect(preview.getByText('Preview is unavailable for this file type.')).toBeVisible();
    await expect(preview.getByRole('link',{name:'Open document'})).toBeVisible();
    await imageButton.click({timeout:5000});
  }
  expect(pageErrors).toEqual([]);
});


test('Application case-shell submission explains incomplete readiness at five widths',async({page})=>{
  await openCaseFixture(page,{salesSubmission:true});
  await page.getByRole('button',{name:'Expand stage panel'}).click();
  await page.getByRole('navigation',{name:'Case workflow stages'}).getByRole('button',{name:'Sales Submission',exact:true}).click();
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
  await expect(page.getByRole('heading',{name:'Borrower',exact:true})).toBeVisible();
  const notice=page.getByRole('button',{name:'Dismiss message'}); if(await notice.count())await notice.first().click();
  for(const [width,height] of [[1366,768],[1920,1080],[2560,1440],[390,844]]){
    await page.setViewportSize({width,height});
    const layout=await page.evaluate(()=>{
      const nodes=[...document.querySelectorAll('.case-stage-node')].map(node=>node.getBoundingClientRect());
      const form=document.querySelector('.enterprise-customer-card').getBoundingClientRect();
      const ready=document.querySelector('.enterprise-reference-readiness').getBoundingClientRect();
      return {sameRow:nodes.every(node=>Math.abs(node.top-nodes[0].top)<4),right:ready.left>=form.right-1,below:ready.top>=form.bottom-1,fit:document.documentElement.scrollWidth<=innerWidth+1};
    });
    expect(layout.fit).toBe(true);
    if(width>=1366){expect(layout.sameRow).toBe(true);expect(layout.right).toBe(true);}
    else expect(layout.below).toBe(true);
    await page.screenshot({path:test.info().outputPath('reference-case-'+width+'.png'),fullPage:true});
  }
});
