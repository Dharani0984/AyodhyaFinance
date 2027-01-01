import {test,expect} from '@playwright/test';

const demoSession={employee_id:9,employee_code:'TEST09',full_name:'Synthetic Test User',role_codes:['CREDIT_ANALYST'],branches:[1],permissions:[]};

test('employee login fits six viewports, respects reduced motion and offers keyboard controls',async({page})=>{
  await page.route('**/api/**',route=>route.fulfill({status:200,json:{}}));
  await page.goto('/');
  const id=page.getByLabel('Mobile number, email or employee code');
  const password=page.getByLabel('Password',{exact:true});
  const submit=page.getByRole('button',{name:'Sign in',exact:true});
  await expect(page.getByRole('heading',{name:'Employee sign in'})).toBeVisible();
  await expect(page.getByRole('img',{name:'Ayodhya Finance'})).toBeVisible();
  await expect(page.locator('.af-auth-navbar')).toHaveCSS('background-color','rgb(7, 30, 59)');
  await expect(page.locator('.af-auth-brand')).toHaveCSS('background-color','rgb(237, 244, 250)');
  await expect(submit).toHaveCSS('background-color','rgb(196, 61, 0)');
  for(const [width,height] of [[390,844],[680,900],[1366,768],[1536,864],[1920,1080],[2560,1440]]){
    await page.setViewportSize({width,height});
    await expect(submit).toBeVisible();
    expect(await page.evaluate(()=>{
      const shell=document.querySelector('.af-auth-shell').getBoundingClientRect();
      return document.documentElement.scrollWidth<=window.innerWidth&&shell.left>=0&&shell.right<=window.innerWidth&&shell.top>=56&&shell.bottom<=window.innerHeight&&
        [...document.querySelectorAll('.af-auth input,.af-auth button')].every(el=>{const r=el.getBoundingClientRect();return r.left>=shell.left&&r.right<=shell.right;});
    })).toBe(true);
    await page.screenshot({path:test.info().outputPath('login-'+width+'.png'),fullPage:true,animations:'disabled'});
  }
  await page.setViewportSize({width:390,height:844});
  await page.emulateMedia({reducedMotion:'reduce'});
  expect(await page.locator('.af-auth-submit').evaluate(el=>getComputedStyle(el).transitionDuration)).toBe('0s');
  await page.keyboard.press('Tab');
  await expect(id).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(password).toBeFocused();
  await password.fill('synthetic-password');
  await page.keyboard.press('Tab');
  const show=page.getByRole('button',{name:'Show password'});
  await expect(show).toBeFocused();
  await page.keyboard.press('Space');
  await expect(password).toHaveAttribute('type','text');
  await expect(password).toHaveValue('synthetic-password');
  await page.keyboard.press('Space');
  await expect(password).toHaveAttribute('type','password');
  await page.keyboard.press('Tab');
  await expect(submit).toBeFocused();
});

test('sign-in keeps failure feedback, masks password and sends one request while loading',async({page})=>{
  let loginCount=0,release;
  let nextResult=new Promise(resolve=>{release=resolve;});
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/api/login'){
      loginCount++;
      expect(route.request().postDataJSON()).toEqual({identifier:'TEST09',password:'synthetic-password'});
      const status=await nextResult;
      return route.fulfill({status,json:status===200?demoSession:{detail:'Invalid employee credentials.'}});
    }
    return route.fulfill({status:200,json:path==='/api/session'?demoSession:{items:[]}});
  });
  await page.goto('/');
  await page.getByLabel('Mobile number, email or employee code').fill('TEST09');
  const password=page.getByLabel('Password',{exact:true});
  await password.fill('synthetic-password');
  await page.getByRole('button',{name:'Show password'}).click();
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('button',{name:'Signing in…'})).toBeDisabled();
  await expect(password).toHaveAttribute('type','password');
  await expect(password).toHaveAttribute('readonly','');
  await expect.poll(()=>loginCount).toBe(1);
  release(401);
  const dialog=page.getByRole('alertdialog');
  await expect(dialog).toContainText('Invalid employee credentials.');
  await dialog.getByRole('button',{name:'Close alert'}).click();
  await expect(page.locator('.af-auth-alert')).toHaveText('Invalid employee credentials.');
  expect(await page.evaluate(()=>localStorage.getItem('employee'))).toBeNull();
  nextResult=new Promise(resolve=>{release=resolve;});
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect.poll(()=>loginCount).toBe(2);
  release(200);
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('employee')).employee_code)).toBe('TEST09');
  expect(loginCount).toBe(2);
});

test('cached employee is held on restoration screen until server session resolves',async({page})=>{
  await page.addInitScript(profile=>localStorage.setItem('employee',JSON.stringify(profile)),demoSession);
  let release;
  const pending=new Promise(resolve=>{release=resolve;});
  const calls=[];
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    calls.push(path);
    if(path==='/api/session'){await pending;return route.fulfill({status:200,json:demoSession});}
    return route.fulfill({status:200,json:{items:[]}});
  });
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'Checking your session…'})).toBeVisible();
  await expect(page.getByLabel('Password',{exact:true})).toHaveCount(0);
  expect(calls).toEqual(['/api/session']);
  release();
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
});
