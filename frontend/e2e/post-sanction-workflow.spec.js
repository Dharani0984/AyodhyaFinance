import {test,expect} from '@playwright/test';
import {checkCaseLayout} from './case-layout-checks.js';

for (const scenario of ['decision','postops','acceptance','fixed','mandate','qc','disbursal']) test(scenario==='fixed'?'Active Sanction fixed document signing fits three desktop widths':scenario==='qc'?'QC checklist fits all desktop widths':scenario==='disbursal'?'Disbursal bank verification fits all desktop widths':scenario==='mandate'?'Post-Ops eNACH pending status and retry controls fit three widths':scenario==='postops'?'Post-Ops readiness blocker and agreement verification at three widths':scenario==='acceptance'?'Sanction issuance, digital start and manual evidence fit five widths':'Sanction case opens its configured maker-checker workspace',async({page})=>{
  const mandateScenario=scenario==='mandate', postOps=scenario==='postops'||mandateScenario, manual=scenario==='acceptance',fixed=scenario==='fixed';
  let mandateState={};
  let ready=false, packReady=false, openQueries=scenario==='postops'?1:0;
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
  if(postOps){
    Object.assign(session,{role_codes:['POSTOPS'],full_name:'Post-Ops Owner',review_roles:[[1,'POSTOPS']]});
    Object.assign(record,{stage:'Post-Ops',sub_stage:mandateScenario?'eNACH Mandate':'Agreement Generation',status:'In Progress'});
  }
  if(scenario==='qc'||scenario==='disbursal'){
    const role=scenario==='qc'?'QC':'DISBURSEMENT';
    Object.assign(session,{role_codes:[role],review_roles:[[1,role]]});
    Object.assign(record,{stage:scenario==='qc'?'QC':'Disbursal',sub_stage:scenario==='qc'?'QC Checklist':'Bank Verification',status:'In Progress'});
  }
  if(manual||fixed)Object.assign(record,{sub_stage:'Customer Acceptance',status:'In Progress'});
  const issued=[{id:21, category:'SANCTION_ORDER',language:'English',file_name:'order.pdf',sha256:'order-hash'},
    {id:22,category:'KFS',language:'English',file_name:'kfs.pdf',sha256:'kfs-hash'}];
  const flow={stages,post_sanction_workflow:{enabled:true}};
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    let body={};
    if(path==='/api/session') body=session;
    else if(path==='/api/workflow-master')body={configuration:{stages,products:{PERSONAL_EMPLOYEE:{...flow,tabs:['Summary','Borrower','Financial','Bureau','Bank Summary','Deviation','Query','Fees','TAT','Timeline']}}},menu_catalog:[],revision:3};
    else if(path==='/api/branches/1/cases/APP-DEMO-003')body=record;
    else if(path==='/api/branches/1/cases/APP-DEMO-003/history'||path==='/api/branches/1/cases/APP-DEMO-003/sections'||path==='/api/branches/1/cases/APP-DEMO-003/documents'||path==='/api/branches/1/cases/APP-DEMO-003/queries')body=[];
    else if(fixed&&path.endsWith('/consolidated-issue'))return route.fulfill({status:422,contentType:'application/json',body:JSON.stringify({detail:'Company-approved legal source is unavailable.'})});
    else if(path.endsWith('/consolidated-readiness'))body=packReady?{ready:true,execution_enabled:false,message:'Approved sections ready for review',execution_blockers:['Confirm insured co-applicant selection'],slots:[{name:'agreement',sections:[{template_id:1,name:'Loan Agreement'}],signers:[{key:'borrower',role:'Borrower',name:'Test Borrower'},{key:'guarantors:G1',role:'Guarantor',name:'Test Guarantor'}],stamp_rule:{state_code:'TS',required:true,amount:'50.00'}}]}:{ready:false,execution_enabled:false,message:'Approve reusable legal section content: ABFPL/PL/LD-14'};
    else if(path.endsWith('/consolidated-preview'))body={review_only:true,pdf_base64:Buffer.from('%PDF-test').toString('base64'),file_name:'REVIEW-ONLY-agreement-English.pdf',page_count:1,sha256:'a'.repeat(64)};
    else if(path.endsWith('/agreement/readiness'))body=openQueries?{ready:false,message:'Clear all outstanding case queries in the Query tab before continuing.'}:ready?{ready:true,language:'English',templates:[{id:1,title:'Consolidated loan document',version:1}]}:{ready:false,message:'Approve the Post-Ops document mapping first.'};
    else if(path.endsWith('/agreement/generate')){record.sub_stage='Agreement Verification';body={next_step:'Agreement Verification'};}
    else if(path.endsWith('/enach/refresh')){mandateState={status:'FAILED',mandate_reference:'NACH-TEST',attempts:[{attempt:1,status:'FAILED',mandate_reference:'NACH-TEST',timeline:[{status:'PENDING'},{status:'FAILED'}]}]};body=mandateState;}
    else if(path.endsWith('/enach')){mandateState={status:'PENDING',mandate_reference:'NACH-TEST',attempts:[{attempt:1,status:'PENDING',mandate_reference:'NACH-TEST'}]};body=mandateState;}
    else if(path==='/api/los/post-sanction/cases/3')body={application_id:3,...(fixed?{product_code:'PERSONAL_EMPLOYEE',sanction_access:{'los.sanction.acceptance':true}}:{}),open_query_count:openQueries,application_number:record.application_number,stage:record.stage,sub_stage:record.sub_stage,status:record.status,flow,settings:flow.post_sanction_workflow,roles:session.role_codes,actor_id:41,branch_id:1,assignee_user_id:41,approved_credit_terms:{amount:'300000',tenure_months:17,annual_interest_rate:'24'},...(manual?{issued_sanction_documents:issued,sanction_documents_reviewed:true,sanction_execution_configuration:{environment:'UAT',mode:'SIGNDESK',ready:false,start_ready:true,configured_execution_states:['TS'],message:'Synthetic configuration only'}}:{}),...(mandateScenario?{enach_configuration:{mock_ready:true,bank:{name:'Test Bank',last_four:'1234'}}}:{}),state:{step_state:{'Sanction Decision':'Pending'},documents:[],conditions:[],approvals:[],...(postOps?{sanction:{workflow_owner_id:41,customer_acceptance:{document_language:'English'}},enach:mandateState,esign:mandateScenario?{status:'SUCCESS'}:{},agreement:mandateScenario?{schedule:{emi:'879.16'}}:record.sub_stage==='Agreement Verification'?{configured_documents:[{id:18,title:'Consolidated loan document'}]}:{}}:(manual||fixed)?{sanction:{amount:'300000',tenure_months:17,annual_interest_rate:'24',valid_until:'2099-01-01',document_mode:'APPROVED_TEMPLATES',document_language:'English'},documents:issued}:{})},conditions:[],documents:[],templates:{}};
    else if(path==='/api/los/post-sanction/cases/3/options')body={qc_reasons:[],sanction_validity_days:null,payment_mode_rules:[]};
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto('/?branch=1&case=APP-DEMO-003');
  await expect(page.getByLabel('Page breadcrumb')).toContainText('APP-DEMO-003');
  await page.getByRole('button',{name:'Expand stage panel'}).click();
  await checkCaseLayout(page,record.stage,record.sub_stage,width=>test.info().outputPath(scenario+'-'+width+'.png'));
  if(scenario==='qc'||scenario==='disbursal'){
    await expect(page.getByRole('heading',{name:record.sub_stage,exact:true}).first()).toBeVisible();
    await expect(page.locator('.post-sanction-workspace')).toBeVisible();
    if(scenario==='qc'){
      const submit=page.getByRole('button',{name:'Submit QC checklist'});
      await expect(submit).toBeDisabled();
      await expect(submit).toHaveAccessibleDescription(/No QC checklist is configured/);
    }
    if(scenario==='disbursal'){
      const checklist=page.getByRole('region',{name:'Bank Verification verification checklist'});
      await expect(checklist).toHaveCSS('display','grid');
      await expect(checklist).toHaveCSS('clip-path','none');
      await checkCaseLayout(page,record.stage,record.sub_stage,width=>test.info().outputPath(scenario+'-'+width+'.png'));
    }
    return;
  }

  if(mandateScenario){
    await expect(page.getByRole('heading',{name:'eNACH mandate · test only'})).toBeVisible();
    await expect(page.getByLabel('Test account reference')).toHaveValue('TEST-1234');
    await page.getByRole('button',{name:'Register test mandate'}).click();
    await expect(page.getByRole('button',{name:'Check test authorization status'})).toBeEnabled();
    for(const width of [1366,1536,1920]){
      await page.setViewportSize({width,height:900});
      await expect(page.getByText(/Test authorization reference: NACH-TEST/)).toBeVisible();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
    }
    await page.getByRole('button',{name:'Check test authorization status'}).click();
    await expect(page.getByRole('button',{name:'Retry failed test mandate'})).toBeEnabled();
    await expect(page.getByText('Attempt 1 · FAILED')).toBeVisible();
    return;
  }
  if(postOps){
    await expect(page.getByText('1 outstanding query')).toBeVisible();
    await expect(page.getByRole('button',{name:'Generate agreement PDF'})).toBeDisabled();
    await page.getByRole('button',{name:'Open Query',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Internal queries'})).toBeVisible();
    openQueries=0;
    await page.getByRole('button',{name:'Agreement Generation',exact:true}).click();
    await expect(page.getByText('1 outstanding query')).toHaveCount(0);
    await expect(page.getByText('Approve the Post-Ops document mapping first.')).toBeVisible();
    await expect(page.getByRole('button',{name:'Generate agreement PDF'})).toBeDisabled();
    ready=true;
    await page.getByRole('button',{name:'Refresh readiness'}).click();
    await expect(page.getByRole('button',{name:'Generate agreement PDF'})).toBeEnabled();
    await page.getByRole('button',{name:'Generate agreement PDF'}).click();
    await page.getByRole('button',{name:'Agreement Verification',exact:true}).click();
    await expect(page.getByRole('checkbox',{name:'Accepted Sanction evidence verified'})).toBeEnabled();
    await expect(page.getByRole('checkbox',{name:'Required signatures verified'})).toHaveCount(0);
    for(const width of [1366,1536,1920]){
      await page.setViewportSize({width,height:900});
      await expect(page.getByRole('heading',{name:'Agreement verification checklist'})).toBeVisible();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      await expect(page.getByRole('navigation',{name:'Case workflow stages'}).locator('[aria-current="page"]')).toHaveCount(1);
    }
    await expect(page.getByRole('button',{name:'Verify agreement'})).toBeDisabled();
    for(const checkbox of await page.locator('.agreement-verification-panel input[type=checkbox]').all())await checkbox.check();
    await expect(page.getByRole('button',{name:'Verify agreement'})).toBeEnabled();
    return;
  }
  const stageToggle=page.getByRole('button',{name:'Sanction',exact:true});
  if(await stageToggle.getAttribute('aria-expanded')!=='true') await stageToggle.click();
  if(fixed){
    await expect(page.getByRole('heading',{name:'Loan documents & signing'})).toBeVisible();
    for(const width of [1366,1536,1920]){
      await page.setViewportSize({width,height:900});
      await expect(page.getByText('Loan Agreement',{exact:true})).toBeVisible();
      await expect(page.getByText('Insurance',{exact:true})).toBeVisible();
      await expect(page.getByRole('button',{name:'Generate Sanction Order'})).toBeEnabled();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
    }
    await page.getByRole('button',{name:'Generate Sanction Order'}).click();
    await expect(page.getByText('Company-approved legal source is unavailable.').first()).toBeVisible();
    return;
  }
  if(manual){
    await page.getByRole('button',{name:'Sanction Order + KFS',exact:true}).click();
    await page.getByRole('button',{name:'Check consolidated pack'}).click();
    await expect(page.getByText('Approve reusable legal section content: ABFPL/PL/LD-14')).toBeVisible();
    packReady=true;
    await page.getByRole('button',{name:'Check consolidated pack'}).click();
    await page.getByRole('button',{name:'Render agreement review PDF'}).click();
    await expect(page.getByText('Review copy only · 1 pages')).toBeVisible();
    for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
      await page.setViewportSize({width,height});
      await expect(page.getByRole('link',{name:'Download review PDF'})).toBeVisible();
      await expect(page.getByText('Guarantor: Test Guarantor')).toBeVisible();
      await expect(page.getByText('Confirm insured co-applicant selection')).toBeVisible();
      await expect(page.getByRole('button',{name:'Issue or re-issue consolidated originals'})).toBeDisabled();
      await expect(page.getByRole('button',{name:'Issue or re-issue consolidated originals'})).toHaveAccessibleDescription(/Final issuance is blocked/);
      await expect(page.getByText('Final issuance is blocked until signing requirements and the approved schedule are complete.')).toBeVisible();
      await expect(page.getByText('Approved stamp duty: ₹50.00 (TS)')).toBeVisible();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
    }
    await page.getByRole('button',{name:'Close review PDF'}).click();

    await page.getByRole('button',{name:'Customer Acceptance',exact:true}).click();
    const start=page.getByRole('button',{name:'Start UAT e-Stamp and e-Sign'});
    for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
      await page.setViewportSize({width,height});
      await expect(start).toBeDisabled();
      await expect(start).toHaveAccessibleDescription(/Select an approved execution state/);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
    }
    await page.getByLabel('Execution state (two-letter stamp code)').selectOption('TS');
    await expect(start).toHaveAccessibleDescription(/Confirm the use of test customer data/);
    await page.getByRole('checkbox',{name:/I confirm the execution state/}).check();
    await expect(start).toBeEnabled();
    await expect(start).not.toHaveAttribute('aria-describedby');
    // The fixture only verifies gates; it never starts provider execution.
    await page.getByLabel('Acceptance mode').selectOption('SIGNED_COPY');
    for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
      await page.setViewportSize({width,height});
      await expect(page.getByRole('heading',{name:'Manual signing'})).toBeVisible();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      await expect(page.getByLabel('Upload signed PDF').first()).toBeDisabled();
      await expect(page.getByLabel('Upload signed PDF').first()).toHaveAccessibleDescription(/Confirm the signed copy/);
      await expect(page.getByRole('button',{name:'Verify signed documents & move to Post-Ops'})).toHaveAccessibleDescription(/Upload every required signed PDF/);
    }
    await page.getByLabel(/I have compared the signed PDF/).first().check();
    await expect(page.getByLabel('Upload signed PDF').first()).toBeEnabled();
    await expect(page.getByLabel('Upload signed PDF').first()).not.toHaveAttribute('aria-describedby');
    await expect(page.getByLabel('Upload signed PDF').nth(1)).toBeDisabled();
    return;
  }
  await page.getByRole('button',{name:'Sanction Decision',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Final Credit-approved terms'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Submit sanction for checker'})).toBeVisible();
});
