import {test,expect} from '@playwright/test';

test('reference masters save blank effective dates on real MySQL',async({page,request})=>{
  test.skip(process.env.LOS_E2E!=='1','Requires isolated MySQL');
  const password=process.env.DEMO_EMPLOYEE_PASSWORD;
  const login=await request.post('/api/login',{data:{identifier:'SUPER01',password}});
  expect(login.ok(),await login.text()).toBeTruthy();
  const branches=(await login.json()).branch_options;
  expect(branches.length).toBeGreaterThan(0);
  for(const path of ['/api/workflow-master',...branches.map(b=>'/api/branches/'+b.id+'/cases')]){
    const response=await request.get(path);
    expect(response.status(),await response.text()).toBe(200);
  }
  for(const resource of ['cities','pincodes','reason_codes']){
    const list=await request.get('/api/masters/'+resource);
    expect(list.ok(),await list.text()).toBeTruthy();
    const item=(await list.json()).items[0];
    expect(item).toBeTruthy();
    const path='/api/masters/'+resource+'/'+item.id;
    const update=await request.put(path,{data:{effective_from:'',effective_to:''}});
    expect(update.status(),await update.text()).toBe(200);
    expect(await update.json()).toMatchObject({effective_from:null,effective_to:null});
    expect((await request.put(path,{data:{effective_from:'2026-02-30'}})).status()).toBe(422);
  }
  await page.goto('/');
  await page.getByLabel('Mobile number, email or employee code').fill('SUPER01');
  await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('button',{name:'Sign in'}).click();
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Cities',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Cities'})).toBeVisible();
  await page.getByRole('button',{name:'Open',exact:true}).first().click();
  await expect(page.getByLabel('Effective from',{exact:true})).toHaveCount(0);
  await expect(page.getByLabel('Effective to',{exact:true})).toHaveCount(0);
  const saved=page.waitForResponse(r=>r.request().method()==='PUT'&&r.url().includes('/api/masters/cities/'));
  await page.getByRole('button',{name:'Save changes'}).click();
  const response=await saved;
  expect(response.status(),await response.text()).toBe(200);
  expect(response.request().postDataJSON()).not.toHaveProperty('effective_from');
  expect(response.request().postDataJSON()).not.toHaveProperty('effective_to');
});
