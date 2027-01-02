import {test,expect} from '@playwright/test';
import {checkCaseLayout} from './case-layout-checks.js';

for (const scenario of ['decision','postops','acceptance','fixed','mandate','clearance','qc','qc-active','qc-approval','qc-rework','disbursal','disbursal-request','disbursal-approval','disbursal-payout']) test(scenario==='fixed'?'Active Sanction fixed document signing and floating status fit six widths':scenario==='disbursal-request'?'Disbursement request locked bank evidence and amount-matched modes fit five widths':scenario==='disbursal-approval'?'Disbursement independent approval controls fit five widths':scenario==='disbursal-payout'?'Approved payout execution guards fit five widths':scenario==='qc-active'?'QC checklist pass and rework controls fit five widths':scenario==='qc-approval'?'Independent QC approval and recorded evidence fit five widths':scenario==='qc-rework'?'QC recorded rework view fits five widths':scenario==='clearance'?'Post-Ops clearance excludes superseded conditions and respects condition owner at five widths':scenario==='qc'?'QC checklist fits all desktop widths':scenario==='disbursal'?'Disbursal bank verification fits all desktop widths':scenario==='mandate'?'Post-Ops eNACH pending status and retry controls fit three widths':scenario==='postops'?'Post-Ops readiness, verification and signing evidence fit five widths':scenario==='acceptance'?'Sanction issuance, digital start and manual evidence fit five widths':'Sanction case opens its configured maker-checker workspace',async({page})=>{
  const mandateScenario=scenario==='mandate', clearanceScenario=scenario==='clearance', postOps=scenario==='postops'||mandateScenario||clearanceScenario, manual=scenario==='acceptance',fixed=scenario==='fixed';
  const qcScenario=scenario.startsWith('qc'), disbursalScenario=scenario.startsWith('disbursal');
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
    Object.assign(record,{stage:'Post-Ops',sub_stage:mandateScenario?'eNACH Mandate':clearanceScenario?'Pre-disbursement Clearance':'Agreement Generation',status:'In Progress'});
  }
  if(qcScenario||disbursalScenario){
    const role=qcScenario?'QC':'DISBURSEMENT';
    Object.assign(session,{role_codes:[role],review_roles:[[1,role]]});
    Object.assign(record,{stage:qcScenario?'QC':'Disbursal',sub_stage:scenario==='qc-approval'?'QC Approval':scenario==='qc-rework'?'Rework':qcScenario?'QC Checklist':scenario==='disbursal-request'?'Disbursement Request':scenario==='disbursal-approval'?'Disbursement Approval':scenario==='disbursal-payout'?'Payout (UTR)':'Bank Verification',status:'In Progress'});
  }
  if(manual||fixed)Object.assign(record,{sub_stage:'Customer Acceptance',status:'In Progress'});
  const clearanceConditions=[{id:1,description:'Old synthetic condition',condition_type:'PRE_DISBURSAL',status:'SUPERSEDED',owner_role:'CREDIT'},{id:2,description:'Independent Credit evidence',condition_type:'PRE_DISBURSAL',status:'OPEN',owner_role:'CREDIT'}];
  const qcChecks=[{code:'IDENTITY',title:'Identity verified'},{code:'SIGNATURE',title:'Signatures verified'}];
  const qcState={sanction:{workflow_owner_id:39},postops_maker_id:39,qc_maker_id:40,step_state:{'Pre-disbursement Clearance':'Completed'},...(scenario==='qc-approval'?{qc:{status:'PASSED',evidence_hash:'synthetic',maker_id:40,checks:{IDENTITY:true,SIGNATURE:true},remarks:'Reviewed synthetic evidence'}}:scenario==='qc-rework'?{qc:{status:'REWORK',maker_id:40,checks:{IDENTITY:true,SIGNATURE:false},failed_step:'Agreement Verification',reason_code:'MISSING',remarks:'Missing synthetic evidence'}}:{})};
  const payoutProposal={amount:'9900.00',beneficiary_name:'Synthetic Applicant',account_reference:'TEST-1234',ifsc:'TEST0001',payment_mode:'NEFT',authority_role:'DISBURSEMENT',idempotency_key:'test-key'};
  const disbursalState={sanction:{workflow_owner_id:41},qc:{status:'PASSED',approved_by:39,evidence_hash:'synthetic'},
    fee_breakup:{net_disbursal:'9900.00'},bank_verification:scenario==='disbursal'?{}:{verified_by:41,beneficiary_name:'Synthetic Applicant',account_reference:'TEST-1234',ifsc:'TEST0001'},
    ...(scenario==='disbursal-approval'||scenario==='disbursal-payout'?{disbursement_request:payoutProposal}:{}),
    ...(scenario==='disbursal-payout'?{disbursement_approval:{status:'APPROVED',proposal_hash:'synthetic'},payout_idempotency_key:'test-key'}:{})};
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
    else if(path==='/api/branches/1/cases/APP-DEMO-003/history'||path==='/api/branches/1/cases/APP-DEMO-003/sections'||path==='/api/branches/1/cases/APP-DEMO-003/documents')body=[];
    else if(path==='/api/branches/1/cases/APP-DEMO-003/queries')body=scenario==='postops'?[{id:81,subject:'Synthetic outstanding verification',assigned_role:'POSTOPS',status:openQueries?'RESPONDED':'CLEARED',permissions:{clear:Boolean(openQueries)}}]:[];
    else if(path.endsWith('/queries/81/clear')&&route.request().method()==='POST'){openQueries=0;body={status:'CLEARED'};}
    else if(fixed&&path.endsWith('/consolidated-readiness'))body={ready:false,execution_enabled:false,message:'Company-approved legal source is unavailable.'};
    else if(fixed&&path.endsWith('/consolidated-issue'))return route.fulfill({status:422,contentType:'application/json',body:JSON.stringify({detail:'Company-approved legal source is unavailable.'})});
    else if(path.endsWith('/consolidated-readiness'))body=packReady?{ready:true,execution_enabled:false,message:'Approved sections ready for review',execution_blockers:['Confirm insured co-applicant selection'],slots:[{name:'agreement',sections:[{template_id:1,name:'Loan Agreement'}],signers:[{key:'borrower',role:'Borrower',name:'Test Borrower'},{key:'guarantors:G1',role:'Guarantor',name:'Test Guarantor'}],stamp_rule:{state_code:'TS',required:true,amount:'50.00'}}]}:{ready:false,execution_enabled:false,message:'Approve reusable legal section content: ABFPL/PL/LD-14'};
    else if(path.endsWith('/consolidated-preview'))body={review_only:true,pdf_base64:Buffer.from('%PDF-test').toString('base64'),file_name:'REVIEW-ONLY-agreement-English.pdf',page_count:1,sha256:'a'.repeat(64)};
    else if(path.endsWith('/agreement/readiness'))body=openQueries?{ready:false,message:'Clear all outstanding case queries in the Query tab before continuing.'}:ready?{ready:true,language:'English',templates:[{id:1,title:'Consolidated loan document',version:1}]}:{ready:false,message:'Approve the Post-Ops document mapping first.'};
    else if(path.endsWith('/agreement/generate')){record.sub_stage='Agreement Verification';body={next_step:'Agreement Verification'};}
    else if(path.endsWith('/agreement/verify')){record.sub_stage='eSign';body={next_step:'eSign'};}
    else if(path.endsWith('/enach/refresh')){mandateState={status:'FAILED',mandate_reference:'NACH-TEST',attempts:[{attempt:1,status:'FAILED',mandate_reference:'NACH-TEST',timeline:[{status:'PENDING'},{status:'FAILED'}]}]};body=mandateState;}
    else if(path.endsWith('/enach')){mandateState={status:'PENDING',mandate_reference:'NACH-TEST',attempts:[{attempt:1,status:'PENDING',mandate_reference:'NACH-TEST'}]};body=mandateState;}
    else if(path==='/api/los/post-sanction/cases/3')body={application_id:3,...(fixed?{product_code:'PERSONAL_EMPLOYEE',sanction_access:{'los.sanction.acceptance':true}}:{}),open_query_count:openQueries,application_number:record.application_number,stage:record.stage,sub_stage:record.sub_stage,status:record.status,flow,settings:flow.post_sanction_workflow,roles:session.role_codes,actor_id:scenario==='disbursal-approval'?42:41,branch_id:1,assignee_user_id:41,approved_credit_terms:{amount:'300000',tenure_months:17,annual_interest_rate:'24'},...(qcScenario?{qc_checks:scenario==='qc'?[]:qcChecks}:{}),...(disbursalScenario?{payout_configuration:{mock_ready:true},approvals:scenario==='disbursal-approval'?[{id:12,approval_type:'DISBURSEMENT',status:'PENDING',maker_id:41,proposed:payoutProposal}]:[]}:{}),...(manual?{issued_sanction_documents:issued,sanction_documents_reviewed:true,sanction_execution_configuration:{environment:'UAT',mode:'SIGNDESK',ready:false,start_ready:true,configured_execution_states:['TS'],message:'Synthetic configuration only'}}:{}),...(mandateScenario?{enach_configuration:{mock_ready:true,bank:{name:'Test Bank',last_four:'1234'}}}:{}),...(postOps?{sanction_execution_configuration:{ready:true,mode:'MOCK',environment:'LOCAL'}}:{}),state:{step_state:{'Sanction Decision':'Pending'},documents:[],conditions:[],approvals:[],...(qcScenario?qcState:{}),...(disbursalScenario?disbursalState:{}),...(postOps?{sanction:{workflow_owner_id:41,customer_acceptance:{document_language:'English'}},enach:clearanceScenario?{status:'SUCCESS'}:mandateState,esign:mandateScenario||clearanceScenario?{status:'SUCCESS'}:{},agreement:mandateScenario?{schedule:{emi:'879.16'}}:['Agreement Verification','eSign'].includes(record.sub_stage)?{configured_documents:[{id:18,title:'Consolidated loan document',sha256:'test-hash',signers:['borrower','company'],estamp:true,signing_method:'BOTH'}]}:{}}:(manual||fixed)?{sanction:{amount:'300000',tenure_months:17,annual_interest_rate:'24',valid_until:'2099-01-01',document_mode:'APPROVED_TEMPLATES',document_language:'English'},documents:issued}:{})},conditions:clearanceScenario?clearanceConditions:[],documents:[],templates:{}};
    else if(path==='/api/los/post-sanction/cases/3/options')body={qc_reasons:qcScenario?[{code:'MISSING',label:'Missing evidence'}]:[],sanction_validity_days:null,payment_mode_rules:disbursalScenario?{bands:[{max_amount:'10000',modes:['NEFT']},{min_amount:'10000.01',modes:['RTGS']}]}:[],disbursement_reasons:[{code:'REVIEW',label:'Review again'}],bank_verification_reasons:[{code:'MISMATCH',label:'Mismatch'}]};
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto('/?branch=1&case=APP-DEMO-003');
  await expect(page.getByLabel('Page breadcrumb')).toContainText('APP-DEMO-003');
  const workflowTabs=page.getByRole('navigation',{name:'Workflow step tabs'});
  await expect(workflowTabs.getByRole('button',{name:record.sub_stage,exact:true})).toBeVisible();
  await expect(page.locator('.case-stage-utilities').getByRole('button',{name:'Raise query',exact:true})).toBeVisible();
  await expect(page.getByRole('navigation',{name:'Application data tabs'})).toHaveCount(0);
  await expect(page.locator('.case-stage-flyout')).toHaveCount(0);
  if(scenario==='decision'){
    const creditStage=page.getByRole('button',{name:/^Credit\./});
    await expect(creditStage).toHaveAttribute('aria-disabled','true');
    await expect(workflowTabs.getByRole('button',{name:'CAM (Credit Appraisal Memo)'})).toHaveCount(0);
    const creditRequests=[];
    page.on('request',req=>{if(new URL(req.url()).pathname.startsWith('/api/los/credit/'))creditRequests.push(req.url());});
    await creditStage.focus();
    await page.keyboard.press('Enter');
    await expect(workflowTabs.getByRole('button',{name:'Sanction Decision',exact:true})).toHaveAttribute('aria-pressed','true');
    expect(creditRequests).toEqual([]);
  }
  if(scenario==='postops'){
    const tracker=page.getByRole('navigation',{name:'Case workflow stages'});
    await tracker.getByRole('button',{name:/^Pre-Sanction\./}).click();
    const dataTabs=page.getByRole('navigation',{name:'Application data tabs'});
    await expect(dataTabs.getByRole('button',{name:'Borrower'})).toHaveAttribute('aria-pressed','true');
    await expect(workflowTabs.getByRole('button',{name:'Conditions Review'})).toHaveCount(0);
    await tracker.getByRole('button',{name:/^Post-Ops\./}).click();
    await expect(dataTabs).toHaveCount(0);
    await expect(workflowTabs.getByRole('button',{name:'Agreement Generation'})).toHaveAttribute('aria-pressed','true');
  }

  await checkCaseLayout(page,record.stage,record.sub_stage,width=>test.info().outputPath(scenario+'-'+width+'.png'));
  if(qcScenario&&scenario!=='qc'){
    if(scenario==='qc-active'){
      const submit=page.getByRole('button',{name:'Submit QC checklist'});
      for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
        await page.setViewportSize({width,height});
        await expect(submit).toBeDisabled();
        await expect(submit).toHaveAccessibleDescription(/Select a Post-Ops rework step/);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      }
      await page.getByLabel('Failed Post-Ops step').selectOption('Agreement Verification');
      await expect(submit).toHaveAccessibleDescription(/Select an active QC rework reason/);
      await page.getByLabel('Rework reason code').selectOption('MISSING');
      await expect(submit).toHaveAccessibleDescription(/Enter QC remarks/);
      await page.getByLabel('QC remarks').fill('Synthetic missing signature');
      await expect(submit).toBeEnabled();
      await page.getByLabel('Identity verified').check();
      await page.getByLabel('Signatures verified').check();
      await expect(page.getByLabel('Failed Post-Ops step')).toHaveCount(0);
      await expect(submit).toBeEnabled();
    }else if(scenario==='qc-approval'){
      const approve=page.getByRole('button',{name:'Approve QC and release to Disbursal'});
      for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
        await page.setViewportSize({width,height});
        await expect(page.getByText('Identity verified: Confirmed')).toBeVisible();
        await expect(approve).toBeDisabled();
        await expect(approve).toHaveAccessibleDescription(/Enter approval remarks/);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      }
      await page.getByLabel('Approval remarks').fill('Synthetic independent review');
      await expect(approve).toBeEnabled();
    }else{
      for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
        await page.setViewportSize({width,height});
        await expect(page.getByRole('heading',{name:'QC rework record'})).toBeVisible();
        await expect(page.getByText('Returned to: Agreement Verification')).toBeVisible();
        await expect(page.getByText('Signatures verified: Not confirmed')).toBeVisible();
        await expect(page.getByRole('button',{name:'Submit QC checklist'})).toHaveCount(0);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      }
    }
    return;
  }
  if(disbursalScenario&&scenario!=='disbursal'){
    if(scenario==='disbursal-request'){
      const submit=page.getByRole('button',{name:'Submit for approval'});
      for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
        await page.setViewportSize({width,height});
        await expect(page.getByLabel('Beneficiary name')).toHaveValue('Synthetic Applicant');
        await expect(page.getByLabel('Beneficiary name')).not.toBeEditable();
        await expect(page.getByRole('option',{name:'RTGS'})).toHaveCount(0);
        await expect(submit).toHaveAccessibleDescription(/Choose an approved payment mode/);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      }
      await page.getByLabel('Payment mode').selectOption('NEFT');
      await page.getByLabel('Disbursement date').fill('2099-01-02');
      await expect(submit).toHaveAccessibleDescription(/Enter disbursement remarks/);
      await page.getByLabel('Remarks').fill('Synthetic request only');
      await expect(submit).toBeEnabled();
    }else if(scenario==='disbursal-approval'){
      const approve=page.getByRole('button',{name:'Approve request'});
      const reject=page.getByRole('button',{name:'Reject and return to request'});
      for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
        await page.setViewportSize({width,height});
        await expect(approve).toHaveAccessibleDescription(/Enter approval comment/);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      }
      await page.getByLabel('Approval comment').fill('Synthetic checker review');
      await expect(approve).toBeEnabled();
      await expect(reject).toHaveAccessibleDescription(/Choose a rejection reason/);
      await page.getByLabel('Rejection reason').selectOption('REVIEW');
      await expect(reject).toBeEnabled();
    }else{
      const execute=page.getByRole('button',{name:'Execute test payout'});
      for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
        await page.setViewportSize({width,height});
        await expect(execute).toBeDisabled();
        await expect(execute).toHaveAccessibleDescription(/Enter payout remarks/);
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      }
      await page.getByLabel('Remarks').fill('Synthetic test only');
      await expect(execute).toBeEnabled();
    }
    return;
  }
  if(scenario==='qc'||scenario==='disbursal'){
    await expect(page.getByRole('button',{name:'Step details'})).toHaveAccessibleDescription(new RegExp(record.sub_stage));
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
      await page.getByRole('button',{name:'Verified',exact:true}).click();
      await expect(page.getByRole('button',{name:'Save and go to next check'})).toHaveAccessibleDescription(/Enter the account holder name/);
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
  if(clearanceScenario){
    const complete=page.getByRole('button',{name:'Mark condition complete'});
    const advance=page.getByRole('button',{name:'Complete clearance and send to QC'});
    for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
      await page.setViewportSize({width,height});
      await expect(page.getByText('Open pre-disbursal conditions: 1')).toBeVisible();
      await expect(complete).toHaveCount(1);
      await expect(complete).toBeDisabled();
      await expect(complete).toHaveAccessibleDescription(/Only the condition owner or Admin/);
      await expect(advance).toBeDisabled();
      await expect(advance).toHaveAccessibleDescription(/Complete outstanding Credit conditions/);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
    }
    return;
  }
  if(postOps){
    await expect(page.getByText('1 outstanding query')).toBeVisible();
    await expect(page.getByRole('button',{name:'Generate agreement PDF'})).toBeDisabled();
    await page.getByRole('button',{name:'Open Query',exact:true}).click();
    await expect(page.getByRole('heading',{name:'Internal queries'})).toBeVisible();
    await page.getByRole('dialog',{name:'Internal queries'}).getByRole('button',{name:'Clear',exact:true}).click();
    await expect(page.getByRole('dialog',{name:'Internal queries'}).getByText('CLEARED',{exact:true})).toBeVisible();
    await page.getByRole('button',{name:'Close internal queries'}).click();
    await expect(page.getByText('1 outstanding query')).toHaveCount(0);
    await expect(page.getByText('Approve the Post-Ops document mapping first.')).toBeVisible();
    await expect(page.getByRole('button',{name:'Generate agreement PDF'})).toBeDisabled();
    await expect(page.getByRole('button',{name:'Generate agreement PDF'})).toHaveAccessibleDescription(/Approve the Post-Ops document mapping first/);
    ready=true;
    await page.getByRole('button',{name:'Refresh readiness'}).click();
    await expect(page.getByRole('button',{name:'Generate agreement PDF'})).toBeEnabled();
    await page.getByRole('button',{name:'Generate agreement PDF'}).click();
    await page.getByRole('button',{name:'Agreement Verification',exact:true}).click();
    await expect(page.getByRole('checkbox',{name:'Accepted Sanction evidence verified'})).toBeEnabled();
    await expect(page.getByRole('checkbox',{name:'Required signatures verified'})).toHaveCount(0);
    for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
      await page.setViewportSize({width,height});
      await expect(page.getByRole('heading',{name:'Agreement verification checklist'})).toBeVisible();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      await expect(page.getByRole('navigation',{name:'Case workflow stages'}).locator('[aria-current="step"]')).toHaveCount(1);
    }
    await expect(page.getByRole('button',{name:'Verify agreement'})).toBeDisabled();
    for(const checkbox of await page.locator('.agreement-verification-panel input[type=checkbox]').all())await checkbox.check();
    await expect(page.getByRole('button',{name:'Verify agreement'})).toBeEnabled();
    await page.getByRole('button',{name:'Verify agreement'}).click();
    await page.getByRole('button',{name:'eSign',exact:true}).click();
    const verify=page.getByRole('button',{name:'Verify signed PDF'});
    for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080]]){
      await page.setViewportSize({width,height});
      await expect(verify).toBeDisabled();
      await expect(verify).toHaveAccessibleDescription(/Select the signed PDF/);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
    }
    await page.getByLabel('Signed PDF',{exact:true}).setInputFiles({name:'synthetic.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-test')});
    await expect(verify).toHaveAccessibleDescription(/Confirm every required signer/);
    await page.getByLabel('Verified signature: borrower').check();
    await page.getByLabel('Verified signature: company').check();
    await expect(verify).toHaveAccessibleDescription(/Verify the physical stamp evidence/);
    await page.getByLabel('Verified physical stamp evidence').check();
    await expect(verify).toBeEnabled();
    await page.getByLabel('Signing method').selectOption('MOCK');
    await expect(page.getByLabel('Confirm test signer: borrower')).not.toBeChecked();
    await page.getByLabel('Signing method').selectOption('MANUAL');
    await expect(verify).toBeDisabled();
    await expect(verify).toHaveAccessibleDescription(/Select the signed PDF/);
    return;
  }
  if(fixed){
    await expect(page.getByRole('heading',{name:'Loan documents & signing'})).toBeVisible();
    for(const width of [390,680,1015,1366,1536,1920]){
      await page.setViewportSize({width,height:900});
      await expect(page.getByLabel('Document language',{exact:true})).toHaveCount(0);
      await page.getByRole('button',{name:'Documents',exact:true}).click();
      const documents=page.getByRole('dialog',{name:'Loan documents & signing · Documents'});
      await expect(documents.getByText('Loan Agreement',{exact:true})).toBeVisible();
      await expect(documents.getByText('Insurance',{exact:true})).toBeVisible();
      await documents.getByRole('button',{name:'Close details'}).click();
      await expect(page.getByRole('button',{name:'Generate Sanction Order'})).toBeDisabled();
      await expect(page.getByRole('button',{name:'Generate Sanction Order'})).toHaveAccessibleDescription(/Company-approved legal source is unavailable/);
      const status=page.getByRole('button',{name:'Step details'});
      await expect(page.locator('.post-sanction-status-strip')).toHaveCount(0);
      await expect(status).toHaveAccessibleDescription(/Customer Acceptance.*In Progress/);
      const circle=await status.boundingBox();
      expect(circle.width).toBeLessThanOrEqual(45);
      expect(circle.height).toBeLessThanOrEqual(45);
      expect(circle.x+circle.width).toBeLessThanOrEqual(width);
      expect(circle.x).toBeGreaterThan(width-70);
      await page.keyboard.press('Tab');
      await status.focus();
      const preview=status.locator('.floating-step-preview');
      await expect(preview).toBeVisible();
      await status.evaluate(el=>el.blur());
      await status.hover();
      await expect(preview).toBeVisible();
      const bounds=await preview.boundingBox();
      expect(bounds.x).toBeGreaterThanOrEqual(0);
      expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);
      await page.screenshot({path:test.info().outputPath('status-hover-'+width+'.png')});
      await status.click();
      const popup=page.getByRole('dialog',{name:'Customer Acceptance · Details'});
      await expect(popup).toBeVisible();
      await expect(popup.getByRole('group',{name:'What to do next'})).toContainText('Generate Sanction Order');
      await expect(popup).toContainText('In Progress');
      await expect(popup).toContainText('SANCTION');
      const popupBox=await popup.boundingBox();
      expect(popupBox.width).toBeLessThanOrEqual(Math.min(width-28,410)+1);
      await page.screenshot({path:test.info().outputPath('status-popup-'+width+'.png')});
      await page.keyboard.press('Escape');
      await expect(popup).toHaveCount(0);
      await expect(status).toBeFocused();
      await page.mouse.move(1,1);
      await page.getByRole('button',{name:'Documents',exact:true}).click();
      const tableBox=await page.locator('.fixed-sanction-table').boundingBox();
      if(width>=1366)expect(tableBox.y).toBeLessThan(650);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBe(true);
      await page.screenshot({path:test.info().outputPath('compact-sanction-'+width+'.png')});
      await documents.getByRole('button',{name:'Close details'}).click();
    }
    await page.getByRole('button',{name:'Refresh readiness'}).click();
    await expect(page.getByRole('button',{name:'Generate Sanction Order'})).toBeDisabled();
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
