import {test,expect} from '@playwright/test';

test('expired cached session does not request protected workspace endpoints',async({page})=>{
  const stale={employee_id:1,employee_code:'STALE',full_name:'Stale profile',role_codes:['SUPER_ADMIN'],branches:[2]};
  await page.addInitScript(profile=>localStorage.setItem('employee',JSON.stringify(profile)),stale);
  const calls=[];
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    calls.push(path);
    await route.fulfill({status:401,json:{detail:'Not authenticated'}});
  });
  await page.goto('/?branch=2');
  await expect(page.getByRole('heading',{name:'Employee sign in'})).toBeVisible();
  await expect(page.getByRole('alert').filter({hasText:'Your session expired'})).toBeVisible();
  expect(await page.evaluate(()=>localStorage.getItem('employee'))).toBeNull();
  expect(calls).toEqual(['/api/session']);
});

test('real MySQL session restoration and expired cookie require sign in',async({page,context})=>{
  test.skip(process.env.LOS_E2E!=='1','Requires isolated MySQL');
  const login=await page.request.post('/api/login',{data:{identifier:'DEMO_BM_HYD',password:process.env.DEMO_EMPLOYEE_PASSWORD}});
  expect(login.status()).toBe(200);
  const profile=await login.json();
  await page.addInitScript(profile=>localStorage.setItem('employee',JSON.stringify({...profile,branches:[1,...profile.branches]})),profile);
  const urls=[];
  page.on('request',r=>{if(r.url().includes('/api/'))urls.push(new URL(r.url()).pathname);});
  await page.goto('/?branch=1');
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
  await expect(page).not.toHaveURL(/branch=1(?:&|$)/);
  expect(urls[0]).toBe('/api/session');
  expect(urls).not.toContain('/api/branches/1/cases');
  await page.waitForLoadState("networkidle");
  await context.clearCookies();
  urls.length=0;
  await page.reload();
  await expect(page.getByRole('heading',{name:'Employee sign in'})).toBeVisible();
  await expect(page.getByRole('alert').filter({hasText:'Your session expired'})).toBeVisible();
  expect(urls).toEqual(['/api/session']);
  await page.getByLabel('Mobile number, email or employee code').fill('DEMO_BM_HYD');
  await page.getByLabel('Password',{exact:true}).fill(process.env.DEMO_EMPLOYEE_PASSWORD);
  await page.getByRole('button',{name:'Sign in'}).click();
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
});
