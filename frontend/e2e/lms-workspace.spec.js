import {test,expect} from '@playwright/test';

test('LMS-only workspace uses no LOS business requests at desktop and mobile widths',async({page})=>{
  const session={employee_id:11,employee_code:'LMSDEMO001',full_name:'LMS fixture',
    modules:['LMS'],module_access:{LMS:{role_codes:['LMS_COLLECTION_EXECUTIVE'],branch_ids:[2]}},
    branches:[1,2],branch_options:[{id:1,name:'LOS fixture'},{id:2,name:'LMS fixture branch'}]};
  const calls=[];
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    calls.push(path);
    if(path==='/api/session'||path==='/api/login') return route.fulfill({json:session});
    if(path==='/api/lms/workspace') return route.fulfill({json:{module:'LMS',role_codes:['LMS_COLLECTION_EXECUTIVE'],branches:[{id:2,name:'LMS fixture branch'}],loan_boarding_available:false}});
    return route.fulfill({status:403,json:{detail:'Unexpected LOS request'}});
  });
  await page.addInitScript(session=>localStorage.setItem('employee',JSON.stringify(session)),session);
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'LMS dashboard'})).toBeVisible();
  await expect(page.getByText('Workspace access')).toBeVisible();
  await expect(page.getByRole('button',{name:'Switch to LOS'})).toHaveCount(0);
  await expect(page.getByRole('option',{name:'LOS fixture'})).toHaveCount(0);
  await page.getByRole('combobox',{name:'LMS branch'}).selectOption('2');
  await page.getByRole('button',{name:'Loan accounts'}).click();
  await expect(page.getByRole('heading',{name:'Loan account list'})).toBeVisible();
  for(const width of [1366,1536,1920,390]){
    await page.setViewportSize({width,height:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  expect(calls.filter(path=>!['/api/session','/api/login','/api/lms/workspace'].includes(path))).toEqual([]);
});
