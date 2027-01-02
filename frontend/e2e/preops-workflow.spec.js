import {test, expect} from '@playwright/test';
import {checkCaseLayout,syntheticDocumentPng} from './case-layout-checks.js';

test('submitted Personal/Employee case completes Pre-Ops through real screens and clears a query', async ({page}) => {
  test.setTimeout(90000);
  const preopsSteps=['Document Scrutiny','KYC Verification','Screening (dedupe, bureau, CERSAI)','Query Clearance'];
  const stages=[
    {code:'Application',label:'Application',sort_order:1,entry_substage:'Lead Registration',menus:[
      {code:'borrower',label:'Borrower',screen_key:'Borrower',sort_order:1,active:true,submenus:[]},
      {code:'query',label:'Query',screen_key:'Query',sort_order:2,active:true,submenus:[]},
      {code:'documents',label:'Documents',screen_key:'Rejected Docs',sort_order:3,active:true,submenus:[]},
      {code:'stage',label:'Stage',screen_key:'Stage',sort_order:4,active:true,submenus:[]},
    ],steps:[{code:'lead-registration',label:'Lead Registration',sort_order:1},{code:'application-entry',label:'Application Entry',sort_order:2},{code:'documents-upload',label:'Documents Upload',sort_order:3},{code:'psr-upload',label:'PSR Upload',sort_order:4},{code:'sales-submission',label:'Sales Submission',sort_order:5}]},
    {code:'Pre-Ops',label:'Pre-Ops',sort_order:2,entry_substage:preopsSteps[0],steps:preopsSteps.map((label,index)=>({code:label.toLowerCase().replaceAll(/[^a-z0-9]+/g,'-'),label,sort_order:index+1}))},
    ...['Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'].map((label,index)=>({code:label,label,sort_order:index+3,entry_substage:`${label} review`,steps:[{code:`${label}-review`,label:`${label} review`,sort_order:1}]})),
  ];
  const session={employee_id:7,employee_code:'OPS07',full_name:'Ops User',role_codes:['PREOPS','SM'],permissions:['*'],branches:[1],preops_branches:[1],entry_branches:[1],stage_roles:[[1,'PREOPS'],[1,'SM']]};
  const record={id:73,assignee_user_id:7,application_number:'APP-PREOPS-073',branch_id:1,branch_name:'Branch 1',customer_name:'Test Borrower',customer_mobile:'9000000000',
    product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan',sub_product_code:'STANDARD',requested_amount:'300000',tenure_months:18,
    product_configuration:{required_documents:['pan'],cersai_enabled:false},configuration:{required_documents:['pan'],cersai_enabled:false},
    document_checklist:[{document_code:'pan',code:'pan',label:'PAN',mandatory:true}],stage:'Pre-Ops',sub_stage:preopsSteps[0],status:'Submitted',created_at:'2026-12-11T10:00:00Z'};
  const doc={id:30,file_name:'Synthetic-long-KYC-document-file-name-for-verification.png',stage:'Application',sub_stage:'Documents Upload',category:'pan',size_bytes:1024,mime_type:'image/png',review_status:'PENDING'};
  const state={kyc_consent:{},kyc_results:{},screening:{},completed_steps:[]};
  let queryRows=[];let nextQuery=1;let pageErrors=[];page.on('pageerror',error=>pageErrors.push(error.message));
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url());const path=url.pathname;const method=route.request().method();let body={};
    if(path==='/api/session') body=session;
    else if(path==='/api/workflow-master') body={configuration:{stages,products:{PERSONAL_EMPLOYEE:{stages,tabs:['Summary','Borrower','Query','Documents']}}},revision:1};
    else if(path==='/api/branches/1/cases/APP-PREOPS-073') body=record;
    else if(path.endsWith('/history')) body=[];
    else if(path.endsWith('/sections')) body=[
      {section_code:'borrower',payload:{full_name:'Test Borrower',pan_number:'ABCDE1234F',date_of_birth:'1993-07-08',current_address:'Test address'}},
      {section_code:'co_applicants_guarantors',payload:{parties:[{party_id:'P1',party_type:'CO_APPLICANT',full_name:'Test Co-borrower'}]}}
    ];
    else if(path.endsWith('/documents')&&method==='GET') body=[doc];
    else if(path.endsWith('/documents/30/download'))return route.fulfill({contentType:'image/png',body:syntheticDocumentPng});
    else if(path.endsWith('/queries')&&method==='GET') body=queryRows;
    else if(path.endsWith('/preops/state')) body=state;
    else if(path.endsWith('/preops/readiness')) {
      const step=url.searchParams.get('step');let items=[];
      if(step===preopsSteps[0]) items=[{rule_code:'PREOPS_REQUIRED_DOCUMENTS',label:'Required documents accepted',field:'preops-documents-ready',done:doc.review_status==='VERIFIED'}];
      if(step===preopsSteps[1]) items=[{rule_code:'PREOPS_KYC_CONSENT',label:'Customer consent',field:'preops-kyc-consent',done:Boolean(state.kyc_consent.consented_at)},{rule_code:'PREOPS_KYC_RESULTS',label:'KYC checks',field:'preops-kyc-run',done:['pan','aadhaar','address','bank_account'].every(key=>['VERIFIED','OVERRIDDEN'].includes(state.kyc_results[key]?.status))}];
      if(step===preopsSteps[2]) items=[{rule_code:'PREOPS_SCREENING_DECISION',label:'Screening decision',field:'preops-screening-run',done:Boolean(state.screening.bureau)}];
      if(step===preopsSteps[3]) items=[{rule_code:'PREOPS_QUERY_CLEARANCE',label:'No open queries',field:'query-subject',done:!queryRows.some(row=>['OPEN','RESPONDED','REOPENED'].includes(row.status))}];
      body={items:items.map(item=>({...item,status:item.done?'Done':'Missing',tab:step==='Query Clearance'?'Query':step})),required:items.length,complete:items.filter(item=>item.done).length,ready:items.length>0&&items.every(item=>item.done),error:null};
    }
    else if(path.includes('/reason-codes/')) body=[{code:'DOC_UNCLEAR',text:'Unreadable copy'},{code:'KYC_MANUAL',text:'Verified using alternate record'},{code:'DUPLICATE_REVIEW',text:'Duplicate reviewed'}];
    else if(path.endsWith('/screening/dedupe')) body={checked:true,matches:[]};
    else if(path.endsWith('/kyc/consent')&&method==='POST'){state.kyc_consent={consented_at:new Date().toISOString(),purpose:'Identity verification',source:'CUSTOMER',mode:'IN_PERSON'};body=state.kyc_consent;}
    else if(path.endsWith('/kyc/manual')&&method==='POST'){const values=route.request().postDataJSON();state.kyc_results[values.check]={status:values.status,verification_mode:'MANUAL',remarks:values.remarks,verified_by:7,verified_at:new Date().toISOString()};body=state.kyc_results[values.check];}
    else if(path.includes('/kyc/')&&method==='POST'){const key=path.endsWith('/pan')?'pan':path.endsWith('/aadhaar')?'aadhaar':path.endsWith('/address')?'address':'bank_account';state.kyc_results[key]={status:'VERIFIED',name_match_score:100,aadhaar_last_four:'XXXX1234'};body=state.kyc_results[key];}
    else if(path.endsWith('/screening/run')&&method==='POST'){state.screening={dedupe_checked:true,negative_list_checked:true,negative_list_match:false,bureau:{policy_decision:'PASS',score:742,policy_version:1,active_loans:[],enquiries:[],written_off:false,settled:false},cersai_enabled:false,cersai_status:'DISABLED'};body=state.screening;}
    else if(path.endsWith('/queries')&&method==='POST'){const values=route.request().postDataJSON();const row={id:nextQuery++,...values,status:'OPEN',response_text:null};queryRows=[row,...queryRows];body=row;}
    else if(path.includes('/queries/')&&path.endsWith('/respond')){const id=Number(path.split('/').at(-2));queryRows=queryRows.map(row=>row.id===id?{...row,status:'RESPONDED',response_text:'Updated field'}:row);body={status:'RESPONDED'};}
    else if(path.includes('/queries/')&&path.endsWith('/clear')){const id=Number(path.split('/').at(-2));queryRows=queryRows.map(row=>row.id===id?{...row,status:'CLEARED'}:row);body={status:'CLEARED',tat_pause_seconds:5};}
    else if(path.endsWith('/documents/30')&&method==='PATCH'){doc.review_status=route.request().postDataJSON().review_status;body={review_status:doc.review_status};}
    else if(path.includes('/preops/')&&path.endsWith('/complete')){const step=record.sub_stage;const index=preopsSteps.indexOf(step);if(index===preopsSteps.length-1){record.stage='Credit';record.sub_stage='Credit review';record.status='Pending Review';}else record.sub_stage=preopsSteps[index+1];state.completed_steps.push(step);body={stage:record.stage,step:record.sub_stage,status:record.status};}
    else if(path==='/api/integration/mock-control') body={};
    else if(path==='/api/integration/negative-list') body={items:[]};
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.goto('/?branch=1&case=APP-PREOPS-073');
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Document Scrutiny',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Document Scrutiny'})).toBeVisible();
  await expect(page.getByRole('region',{name:'Document Scrutiny verification checklist'})).toHaveCSS('clip-path','none');
  await checkCaseLayout(page,'Pre-Ops','Document Scrutiny',width=>test.info().outputPath('preops-'+width+'.png'));
  const originalViewport=page.viewportSize();
  for(const [width,height] of [[390,844],[680,900]]){
    await page.setViewportSize({width,height});
    await page.getByRole('button',{name:/^Preview /}).click();
    const preview=page.locator('.verification-document-preview');
    await expect(preview).toBeVisible();
    await expect.poll(()=>preview.locator('img').evaluate(img=>img.complete&&img.naturalWidth>0)).toBeTruthy();
    await preview.scrollIntoViewIfNeeded();
    const toolbar=preview.locator('div').first();
    const controlsFit=()=>toolbar.evaluate(el=>{
      const area=el.getBoundingClientRect();
      return [...el.querySelectorAll('button,a,strong')].every(item=>{
        const r=item.getBoundingClientRect();
        return r.left>=area.left-1&&r.right<=area.right+1&&item.scrollWidth<=item.clientWidth+1;
      });
    });
    await page.screenshot({path:test.info().outputPath('preops-preview-'+width+'.png')});
    expect(await controlsFit()).toBe(true);
    await preview.getByRole('button',{name:'Zoom in'}).click();
    await expect(toolbar).toContainText('125%');
    await preview.getByRole('button',{name:'Rotate'}).click();
    await expect(preview.locator('img')).toHaveCSS('transform','matrix(0, 1.25, -1.25, 0, 0, 0)');
    await preview.getByRole('button',{name:'Zoom out'}).click();
    // Restore rotation to keep the original fixture workflow unchanged.
    for(let index=0;index<3;index++)await preview.getByRole('button',{name:'Rotate'}).click();
    await page.getByRole('button',{name:'Close details'}).click();
  }
  await page.setViewportSize(originalViewport);

  await page.getByRole('button',{name:'Show application details'}).click();
  await page.getByRole('tab',{name:'Co-applicants & guarantors'}).click();
  await expect(page.getByText('Test Co-borrower',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close details'}).click();
  await expect(page.getByRole('button',{name:'Save and go to next check'})).toBeDisabled();
  await page.getByRole('button',{name:'Accept',exact:true}).click();
  await page.getByRole('button',{name:'Save and go to next check'}).click();
  await expect(page.getByRole('status').filter({hasText:'Saved successfully.'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Complete step'})).toBeEnabled();
  await page.getByRole('button',{name:'Complete step'}).click();
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'KYC Verification',exact:true}).click();
  await expect(page.getByRole('heading',{name:'KYC Verification',exact:true})).toBeVisible();
  await checkCaseLayout(page,'Pre-Ops','KYC Verification',width=>test.info().outputPath('kyc-'+width+'.png'));
  await page.getByLabel('Customer consent captured').check();
  await page.getByRole('button',{name:'Record consent'}).click();
  await expect(page.getByText(/Consent taken on/)).toBeVisible();
  await expect(page.getByLabel('PAN',{exact:true})).toHaveValue('ABCDE1234F');
  await expect(page.getByLabel('Date of birth',{exact:true})).toHaveValue('1993-07-08');
  for (let index=0; index<4; index+=1) {
    await expect(page.getByRole('tab',{selected:true})).toContainText(['PAN','Aadhaar','Address','Bank'][index]);
    await page.getByRole('button',{name:'Verified',exact:true}).click();
    await page.getByRole('button',{name:'Save and go to next check'}).click();
  }
  await expect(page.getByRole('button',{name:'Complete step'})).toBeEnabled();
  await page.getByRole('button',{name:'Complete step'}).click();
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Screening (dedupe, bureau, CERSAI)',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Screening',exact:true})).toBeVisible();
  await checkCaseLayout(page,'Pre-Ops','Screening (dedupe, bureau, CERSAI)',width=>test.info().outputPath('screening-'+width+'.png'));
  await page.getByRole('button',{name:'Verified',exact:true}).click();
  await page.getByRole('button',{name:'Save and go to next check'}).click();
  await expect(page.getByRole('button',{name:'Complete step'})).toBeEnabled();
  await page.getByRole('button',{name:'Complete step'}).click();
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Query Clearance',exact:true}).click();
  await checkCaseLayout(page,'Pre-Ops','Query Clearance',width=>test.info().outputPath('query-clearance-'+width+'.png'));
  await page.locator('.verification-domain-content').getByRole('button',{name:'Raise query',exact:true}).click();
  const queryDialog=page.getByRole('dialog',{name:'Raise query'});
  await expect(queryDialog).toBeVisible();
  await queryDialog.getByLabel('Subject').fill('Update employer name'); await page.getByLabel('Assigned role').selectOption('SM');
  await page.getByLabel('Linked field').fill('field-employer_name'); await page.getByLabel('Due date').fill('2026-12-15T16:00'); await page.getByLabel('Details',{exact:true}).fill('Please confirm employer name'); await queryDialog.getByRole('button',{name:'Raise query',exact:true}).click();
  await expect(queryDialog).toHaveCount(0);
  const applications=page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name:'Applications',exact:true});
  await applications.click();
  await page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name:/^Query(?: \(\d+\))?$/}).click();
  await page.getByRole('dialog',{name:'Internal queries'}).getByRole('button',{name:'Respond',exact:true}).click();
  const reply=page.getByRole('dialog',{name:'Respond to query'});
  await reply.getByLabel('Response').fill('Employer updated in Financial tab');
  await reply.getByRole('button',{name:'Save response'}).click();
  await expect(reply).toHaveCount(0);
  await page.getByRole('dialog',{name:'Internal queries'}).getByRole('button',{name:'Clear',exact:true}).click();
  await expect(page.getByRole('dialog',{name:'Internal queries'}).getByRole('cell',{name:'CLEARED',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close internal queries'}).click();
  await page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Query Clearance',exact:true}).click();
  await expect(page.getByRole('button',{name:'Complete step'})).toBeEnabled();
  await page.getByRole('button',{name:'Complete step'}).click();
  await expect(page.getByRole('region',{name:'Current workflow position'})).toContainText('Credit · Credit review');
  await expect(page.getByText('This workflow stage is assigned to another role.',{exact:false})).toBeVisible();
  await expect(page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Credit review',exact:true})).toHaveCount(0);
  await expect(page.getByRole('navigation',{name:'Case workflow stages'}).getByRole('button',{name:/^Credit\./})).toHaveAttribute('aria-disabled','true');
  expect(pageErrors).toEqual([]);
});
