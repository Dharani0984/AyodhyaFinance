import {test,expect} from '@playwright/test';

test('LMS-only boarding list, detail and issues stay scoped at desktop and mobile widths',async({page})=>{
  const session={employee_id:11,employee_code:'LMSDEMO001',full_name:'LMS fixture',
    modules:['LMS'],module_access:{LMS:{role_codes:['LMS_COLLECTION_EXECUTIVE'],branch_ids:[2]}},
    branches:[1,2],branch_options:[{id:1,name:'LOS fixture'},{id:2,name:'LMS fixture branch'}]};
  const account={application_id:21,application_number:'TEST-APPLICATION-21',loan_number:'AF2600021',customer_number:'TEST-CUSTOMER-21',
    borrower_name:'Synthetic applicant',branch_id:2,product_code:'PERSONAL_LOAN',gross_principal:'10000',net_disbursal:'9500',simulated:true};
  const detail={...account,annual_interest_rate:'30',tenure_months:12,utr:'MOCK-21',disbursement_date:'2026-12-30',
    parties:[{role:'borrower',name:'Synthetic applicant'},{role:'guarantor',name:'Synthetic guarantor'}],
    repayment_schedule:[{period:1,payment:'1000',principal:'800',interest:'200',balance:'9200'}]};
  const calls=[];
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    calls.push(path);
    if(path==='/api/session'||path==='/api/login')return route.fulfill({json:session});
    if(path==='/api/lms/workspace')return route.fulfill({json:{module:'LMS',role_codes:['LMS_COLLECTION_EXECUTIVE'],branches:[{id:2,name:'LMS fixture branch'}],
      loan_boarding_available:true,summary:{live_accounts:0,test_accounts:1,boarding_issues:1}}});
    if(path==='/api/lms/accounts')return route.fulfill({json:{items:[account],total:1,page_size:25}});
    if(path==='/api/lms/accounts/21/ledger')return route.fulfill({json:{
      simulated:true,opening_principal:'10000',net_disbursal:'9500',deducted_fees:'500',
      calendar_status:'CALCULATED',calendar_message:'Due dates use the approved disbursement-anniversary rule.',
      entries:[{type:'PRINCIPAL_OPENING',effective_date:'2026-12-30',reference:'MOCK-21',principal_debit:'10000',principal_credit:'0',balance_after_entry:'10000'}],
      scheduled_principal:'10000',scheduled_interest:'200',scheduled_payment:'10200',principal_rounding_difference:'0',
      instalments:[{period:1,due_date:'2027-01-30',payment:'1000',principal:'800',interest:'200',balance:'9200'}]}});
    if(path==='/api/lms/accounts/21')return route.fulfill({json:detail});
    if(path==='/api/lms/boarding-issues')return route.fulfill({json:{items:[{application_id:22,application_number:'TEST-22',branch_id:2,reason:'Complete the post-disbursement documents in LOS.'}],total:1,page_size:25}});
    return route.fulfill({status:403,json:{detail:'Unexpected LOS request'}});
  });
  await page.addInitScript(session=>localStorage.setItem('employee',JSON.stringify(session)),session);
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'LMS dashboard'})).toBeVisible();
  await expect(page.getByText('Workspace access')).toBeVisible();
  await expect(page.getByRole('button',{name:'Switch to LOS'})).toHaveCount(0);
  await expect(page.getByRole('option',{name:'LOS fixture'})).toHaveCount(0);
  await page.getByRole('combobox',{name:'LMS branch'}).selectOption('2');
  await page.getByRole('button',{name:'Loan accounts',exact:true}).click();
  await expect(page.getByText('TEST · Boarded')).toBeVisible();
  for(const width of [1366,1536,1920,390]){
    await page.setViewportSize({width,height:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  await page.getByRole('button',{name:'View AF2600021'}).click();
  await expect(page.getByRole('heading',{name:'Issued repayment schedule'})).toBeVisible();
  for(const width of [1366,1536,1920,390]){
    await page.setViewportSize({width,height:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  await page.getByRole('button',{name:'Loan ledger'}).click();
  await expect(page.getByRole('heading',{name:'Principal ledger'})).toBeVisible();
  await expect(page.getByText('30-01-2027')).toBeVisible();
  for(const width of [1366,1536,1920,390]){
    await page.setViewportSize({width,height:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  await page.getByRole('button',{name:'Boarding issues'}).click();
  await expect(page.getByText('Complete the post-disbursement documents in LOS.')).toBeVisible();
  for(const width of [1366,1536,1920,390]){
    await page.setViewportSize({width,height:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  expect(calls.filter(path=>!['/api/session','/api/login'].includes(path)&&!path.startsWith('/api/lms/'))).toEqual([]);
});
