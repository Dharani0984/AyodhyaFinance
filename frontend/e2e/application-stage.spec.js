import {completeCustomer} from './customer-onboarding';
import {test,expect} from '@playwright/test';
import {checkCaseLayout} from './case-layout-checks.js';

test('SM completes Personal Loan Application stage from lead to Sales Submission',async({page})=>{
  test.setTimeout(60000);
  let converted=false;
  const savedSections=new Map();
  const documents=[];
  const session={employee_id:7,employee_code:'SM007',full_name:'Sample SM',role_codes:['SM'],branches:[1],permissions:[]};
  const workflow=[
    {code:'application',label:'Application',sort_order:1,steps:[
      {code:'lead_registration',label:'Lead Registration',sort_order:1,mandatory:true},
      {code:'application_entry',label:'Application Entry',sort_order:2,mandatory:true},
      {code:'documents_upload',label:'Documents Upload',sort_order:3,mandatory:true},
      {code:'psr_upload',label:'PSR Upload',sort_order:4,mandatory:false},
      {code:'sales_submission',label:'Sales Submission',sort_order:6,mandatory:true},
    ]},
    {code:'pre_ops',label:'Pre-Ops',sort_order:2,steps:[{code:'document_scrutiny',label:'Document Scrutiny',sort_order:1}]},
  ];
  const detail=()=>({id:10,lead_number:'LD-20261211-TEST',application_number:converted?'BR1-PERSONA-2026-000001':null,
    branch_id:1,branch_name_snapshot:'Branch 1',sourcing_employee_id:7,sourcing_employee_name_snapshot:'Sample SM',
    sourcing_employee_code_snapshot:'SM007',sourcing_employee_role_snapshot:'SM',product_code:'PERSONAL_LOAN',
    sub_product_code:'STANDARD',customer_name:'Test Applicant',mobile:'9876543210',email:'test@example.com',
    pan:'ABCDE1234F',date_of_birth:'1990-01-01',requested_amount:'10000',tenure_months:12,stage:converted?'Application':'Application',
    status:converted?'Draft':'Lead',step:converted?'Application Entry':'Application Entry',sales_locked:false,
    step_state:{'Lead Registration':'Completed','Application Entry':'In Progress','Documents Upload':'In Progress','PSR Upload':'Pending','Sales Submission':'Pending'},
    workflow_stages:workflow,product_configuration:{fields:[{key:'employment_type',label:'Employment type',type:'select',options:['Salaried']},{key:'employee_id',label:'Employee ID',required:true},{key:'gross_monthly_salary',label:'Gross monthly salary',type:'number',required:true}],application_stage:{nominee:{allowed_relationships:['Brother'],minimum_age_years:18},tabs:['Summary','Borrower','Co-applicants & Guarantors','Financial','Bureau','Bank Summary','Documents','Deviation','Query','Fees','TAT','Timeline','References','Communication','PSR'].map(label=>({
      label,code:label,required:['Borrower','Financial','References','Communication','Documents','Bureau','Bank Summary'].includes(label),
      ...(['Bureau','Bank Summary'].includes(label)?{owner:'Pre-Ops',required_at_stage:'Pre-Ops'}:{})
    })),mandatory_sections:['borrower','employment_income','references','communication'],sections:{employment_income:{mandatory_fields:['employer_name','employer_type','designation','employment_since','net_salary','employee_id','employment_type','gross_salary','salary_bank_name','salary_account'],must_be_true_fields:['salary_account']}}}},
    document_checklist:[{document_code:'KYC_ID',name:'KYC ID',mandatory:true,allowed_formats:['pdf'],max_size_mb:5}],
    document_requirements:[{code:'kyc_id',label:'KYC ID',upload_code:'KYC_ID',mandatory:true,allowed_formats:['pdf'],max_size_mb:5,uploaded:documents.length>0,review_status:documents.length?'PENDING':'NOT_UPLOADED'}],
    application_readiness:{items:[
      ...Object.entries({Borrower:'borrower',Financial:'employment_income',References:'references',Communication:'communication'})
        .map(([tab,code])=>({tab,section_code:code,done:savedSections.has(code)})),
      {tab:'Documents',step:'Documents Upload',done:documents.length>0},
    ]},
    documents,
    timeline:[{id:1,action:'Customer registered',from_step:'Lead Registration',to_step:'Application Entry',created_at:'2026-12-11T10:00:00Z',actor_id:7,remarks:'Synthetic registration'}],
    sections:Array.from(savedSections.entries()).map(([section_code,payload])=>({section_code,payload,completion_status:'COMPLETE'})),
    fee_breakup:{charges:[],total_fees:'0.00',total_charges:'0.00',gross_sanctioned_amount:'10000.00',net_disbursal:'10000.00',policy_versions:{}},
  });
  await page.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname,method=request.method();
    const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
    if(path==='/api/branches/1/cases')return json([]);
    if(path==='/api/branches/1/cases/BR1-PERSONA-2026-000001'&&converted)return json(detail());
    if(path.startsWith('/api/branches/1/cases/BR1-PERSONA-2026-000001/'))return json([]);
    if(path==='/api/los/application/case-header')return json({application_stage_case_id:10});

    if(path==='/api/login'&&method==='POST')return json(session);
    if(path==='/api/session'&&method==='GET')return json(session);
    if(path==='/api/workflow-master')return json({configuration:{stages:workflow,products:{PERSONAL_LOAN:{stages:workflow}}},menu_catalog:[],revision:1,can_edit:false});
    if(path==='/api/los/application/options')return json({branches:[{id:1,name:'Branch 1',branch_code:'BR1'}],
      employees:[{id:7,full_name:'Sample SM',employee_code:'SM007',role_code:'SM'}],
      products:[{id:1,product_code:'PERSONAL_LOAN',sub_product_code:'STANDARD',product_name:'Personal Loan',
        amount_min:1000,amount_max:500000,tenure_min:6,tenure_max:36,
        configuration:{application_stage:{sources:['walk-in','referral']}}}]});
    if(path==='/api/los/application/branches/1/sourcing-employees')return json({branch_id:1,items:[{id:7,full_name:'Sample SM',employee_code:'SM007',role_code:'SM'}]});
    if(path==='/api/los/application/leads'&&method==='GET')return json({items:[detail()],total:1,page:1,page_size:25});
    if(path==='/api/los/application/leads/export.csv')return route.fulfill({status:200,contentType:'text/csv',body:'application_number,customer_name'});
    if(path==='/api/los/application/dedupe')return json({matches:[],active_same_product_pan:[],admin_override_required:false});
    if(path==='/api/los/application/leads'&&method==='POST')return json({...detail(),id:10},201);
    if(path==='/api/los/application/leads/10/convert'){converted=true;return json({id:10,application_number:detail().application_number,status:'Draft',customer_code:'CUS-TEST12345678',customer_id:99});}
    if(path==='/api/los/application/cases/10'&&method==='GET')return json(detail());
    if(path.match(/\/sections\/[a-z_]+$/)&&method==='PUT'){
      const code=path.split('/').pop(),body=request.postDataJSON();savedSections.set(code,body.payload||{});return json({case_id:10,section_code:code,completion_status:'COMPLETE'});
    }
    if(path.endsWith('/documents')&&method==='POST'){documents.push({id:20,document_code:'KYC_ID',file_name:'kyc.pdf',review_status:'PENDING'});return json({id:20,document_code:'KYC_ID'},201);}
    if(path.endsWith('/submit')&&method==='POST')return json({id:10,application_number:detail().application_number,stage:'Pre-Ops',step:'Document Scrutiny',status:'Submitted',pre_ops_due_at:null});
    if(path.endsWith('/tasks'))return json({items:[]});
    return json({});
  });

  await page.goto('/');
  await page.getByLabel('Mobile number, email or employee code').fill('SM007');
  await page.getByLabel('Password',{exact:true}).fill('test-password');
  await page.getByRole('button',{name:'Sign in'}).click();
  await page.getByRole('button',{name:'Leads'}).click();
  await expect(page.getByRole('heading',{name:'New Lead'}).first()).toBeVisible();

  const form=page.locator('.application-stage-page form').filter({has:page.getByLabel('Customer name')});
  await form.getByLabel('Product').selectOption('PERSONAL_LOAN::STANDARD');
  await form.getByLabel('Branch').selectOption('1');
  await form.getByLabel('SM / BM').selectOption('7');
  await form.getByLabel('Customer name').fill('Test Applicant');
  await form.getByLabel('Mobile').fill('9876543210');
  await form.getByLabel('PAN (optional)').fill('ABCDE1234F');
  await form.getByLabel('Email').fill('test@example.com');
  await form.getByLabel('Date of birth').fill('1990-01-01');
  await form.getByLabel('Loan amount (₹)').fill('10000');
  await form.getByLabel('Tenure (months)').fill('12');
  await form.getByLabel('Source',{exact:true}).fill('walk-in');
  await form.getByRole('button',{name:'Save lead'}).click();
  await completeCustomer(page);
  await expect(page.locator('[name="current_address"]')).toBeVisible();
  await page.goto('/?branch=1&case=BR1-PERSONA-2026-000001');
  await expect(page).toHaveURL(/application_lead=10/);
  await checkCaseLayout(page,'Application',null);


  const applicationsNav=page.getByRole('navigation',{name:'Application sections'});
  await expect(page.locator('.application-tabs')).toHaveCount(0);
  await expect(applicationsNav.getByRole('button',{name:/Borrower/})).toBeVisible();
  await applicationsNav.getByRole('button',{name:/Borrower/}).click();
  for(const [name,value] of Object.entries({current_address:'Current address',current_pincode:'500001',
    permanent_address:'Permanent address',permanent_pincode:'500001',residence_type:'OWNED',years_at_residence:'5',
    marital_status:'MARRIED',dependants:'1'}))await page.locator('[name="'+name+'"]').fill(value);
  const queryAction=page.getByRole('navigation',{name:'Workflow step tabs'}).getByRole('button',{name:'Raise query',exact:true});
  await expect(page.getByRole('heading',{name:'Internal queries'})).toHaveCount(0);
  await queryAction.click();
  const queryPopup=page.getByRole('dialog',{name:'Internal queries'});
  await expect(queryPopup).toHaveCount(0);
  const raise=page.getByRole('dialog',{name:'Raise query'});
  await expect(raise.getByLabel('Subject')).toBeFocused();
  await raise.getByRole('button',{name:'Cancel'}).click();
  await expect(queryPopup).toHaveCount(0);
  await expect(page.locator('[name="current_address"]')).toHaveValue('Current address');
  await expect(queryAction).toBeFocused();
  const historyAction=page.getByRole('button',{name:'Application history',exact:true});
  await historyAction.click();
  const historyPopup=page.getByRole('dialog',{name:'Application history'});
  await expect(historyPopup.getByText('Customer registered')).toBeVisible();
  await expect(historyPopup.getByText('Synthetic registration')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(historyPopup).toHaveCount(0);
  await expect(historyAction).toBeFocused();
  await expect(page.locator('[name="current_address"]')).toHaveValue('Current address');
  await page.getByRole('button',{name:'Complete tab'}).click();
  await applicationsNav.getByRole('button',{name:/Financial/}).click();
  for(const [name,value] of Object.entries({employer_name:'Employer',employer_type:'PRIVATE',designation:'Staff',
    employment_since:'2019-01-01',employee_id:'EMP001',gross_salary:'35000',net_salary:'30000',salary_bank_name:'Sample Bank'}))
    await page.locator('[name="'+name+'"]').fill(value);
  await page.locator('[name="employment_type"]').selectOption('Salaried');
  await page.locator('[name="salary_account"]').check();
  await page.getByRole('button',{name:'Complete tab'}).click();
  await applicationsNav.getByRole('button',{name:/References/}).click();
  for(const [name,value] of Object.entries({reference_1_name:'Ref One',reference_1_relation:'Friend',reference_1_mobile:'9876543211',
    reference_2_name:'Ref Two',reference_2_relation:'Colleague',reference_2_mobile:'9876543212'}))
    await page.locator('[name="'+name+'"]').fill(value);
  await page.getByRole('button',{name:'Complete tab'}).click();
  await applicationsNav.getByRole('button',{name:/Communication/}).click();
  await page.locator('[name="nominee_selection"]').selectOption('OTHER');
  await page.locator('[name="nominee_relation"]').selectOption('Brother');
  for(const [name,value] of Object.entries({nominee_name:'Demo Brother',nominee_date_of_birth:'1990-01-01',
    nominee_mobile:'9876543216',nominee_address:'Demo Address'}))await page.locator('[name="'+name+'"]').fill(value);
  await page.locator('[name="communication_channels"]').first().check();
  await page.locator('[name="communication_language"]').selectOption('English');
  await page.getByRole('button',{name:'Complete tab'}).click();
  await applicationsNav.getByRole('button',{name:/Documents/}).click();
  await page.getByRole('button',{name:'Upload documents',exact:true}).click();
  const checklist=page.getByRole('region',{name:'Document checklist'});
  await expect(checklist.getByText('Missing: KYC ID')).toBeVisible();
  // Check the real checklist-to-upload interaction after scrolling and
  // resizing, rather than assuming the document form starts above the fold.
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    const expand=page.getByRole('button',{name:'Expand navigation',exact:true});
    if(await expand.isVisible())await expand.click();
    await checklist.getByRole('row').filter({hasText:'KYC ID'}).getByRole('button',{name:'Select document'}).click();
    const documentSelect=page.locator('select[name="document_code"]');
    await expect(documentSelect).toHaveValue('KYC_ID');
    await expect(documentSelect).toBeInViewport({ratio:0.95});
    await expect(page.locator('input[name="file"]')).toBeFocused();
    await expect(page.locator('input[name="file"]')).toBeInViewport({ratio:0.95});
    await documentSelect.click({trial:true});
  }
  await page.locator('[name="file"]').setInputFiles({name:'kyc.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.4 sample')});
  await page.getByRole('button',{name:'Upload',exact:true}).click();
  await expect(checklist.getByText('1 of 1 mandatory documents uploaded')).toBeVisible();
  await expect(checklist.getByText('Pending Pre-Ops verification')).toBeVisible();
  await page.getByRole('dialog',{name:'Upload documents'}).getByRole('button',{name:'Close details'}).click();
  await applicationsNav.getByRole('button',{name:/Fees/}).click();
  await expect(page.getByText('Fee breakup')).toBeVisible();
  await expect(page.getByText(/Net disbursal/)).toBeVisible();
  await applicationsNav.getByRole('button',{name:/^[^a-zA-Z]*Summary/}).click();
  await page.locator('.application-detail-content .entry-fields').getByRole('button',{name:'Sales Submission',exact:true}).click();
  await expect(page.getByText(/Submitted to Pre-Ops/)).toBeVisible();
});
