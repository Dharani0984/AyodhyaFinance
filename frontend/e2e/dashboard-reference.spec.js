import {test,expect} from '@playwright/test';

const session={employee_id:9,employee_code:'ADMIN09',full_name:'Admin User',role_codes:['SUPER_ADMIN'],permissions:['*'],branches:[1],branch_options:[{id:1,name:'Hyderabad'}],access_admin:true,policy_admin:true};
const fixtureRows=[
  ...Array.from({length:7},(_,index)=>({id:index+1,application_number:'APP-FIXTURE-00'+(index+1),branch_id:1,product_code:index===6?'BUSINESS_LOAN':'PERSONAL_EMPLOYEE',sub_product_code:index===6?'BUSINESS':'STANDARD',requested_amount:150000+index*25000,stage:['Application','Pre-Ops','Credit','Sanction','QC','Disbursal','Credit'][index],status:['Draft','Submitted','Approved','Approved','Pending Review','Disbursed','Assigned'][index],created_at:index===5?'2026-12-21T10:00:00Z':'2027-01-01T10:00:00Z'})),
  {id:8,application_number:'APP-FIXTURE-008',branch_id:1,product_code:'PERSONAL_EMPLOYEE',sub_product_code:'STANDARD',requested_amount:250000,stage:'Credit',status:'Rejected',created_at:'2026-12-15T10:00:00Z'},
];
async function openDashboard(page){
  await page.clock.setFixedTime(new Date('2027-01-01T12:00:00Z'));
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    let body={items:[],total:0};
    if(path==='/api/session')body=session;
    else if(path==='/api/branches/1/cases')body=fixtureRows;
    else if(path==='/api/workflow-master')body={configuration:{stages:[]},menu_catalog:[],revision:1};
    await route.fulfill({status:200,json:body});
  });
  await page.goto('/');
  await expect(page.getByRole('article',{name:'Logins',exact:true})).toBeVisible();
  const refreshToast=page.locator('.feedback-item').filter({hasText:'Data refresh completed.'});
  await refreshToast.waitFor({state:'visible',timeout:1500}).catch(()=>{});
  if(await refreshToast.isVisible())await refreshToast.getByRole('button',{name:'Dismiss message'}).click();
}

test('dashboard reference layout, filters and graph reconcile with accessible register records',async({page})=>{
  await page.setViewportSize({width:1366,height:768});
  await openDashboard(page);
  const logins=page.getByRole('article',{name:'Logins',exact:true});
  await expect(logins.locator('.enterprise-metric-figure strong')).toHaveText('8');
  await expect(page.getByRole('article',{name:'Bureau Cleared'})).toContainText('Data unavailable');
  await expect(page.getByRole('article',{name:'Bureau Cleared'}).getByRole('button')).toHaveCount(0);
  const filters=page.getByRole('region',{name:'Dashboard filters'});
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080],[2560,1440],[768,1024],[390,844]]){
    await page.setViewportSize({width,height});
    expect(await page.evaluate(()=>{
      const dashboard=document.querySelector('.enterprise-dashboard');
      return document.documentElement.scrollWidth<=innerWidth&&dashboard.scrollWidth<=dashboard.clientWidth+1&&
        [...dashboard.querySelectorAll('.enterprise-metric,.dashboard-widget')].every(node=>node.getBoundingClientRect().right<=innerWidth+1);
    })).toBe(true);
    if(width>=1366)expect(await logins.locator('.enterprise-metric-periods').evaluate(node=>[...node.children].every(child=>Math.abs(child.offsetTop-node.firstElementChild.offsetTop)<=1))).toBe(true);
    await page.screenshot({path:test.info().outputPath('dashboard-'+width+'.png'),animations:'disabled'});
  }
  await page.setViewportSize({width:1366,height:768});
  await page.locator('.enterprise-stage-breakdown').scrollIntoViewIfNeeded();
  await page.screenshot({path:test.info().outputPath('dashboard-analytics-1366.png'),animations:'disabled'});
  await page.getByRole('button',{name:'Data',exact:true}).click();
  await expect(page.locator('.enterprise-stage-breakdown tfoot')).toContainText('8');
  await filters.getByLabel('Product',{exact:true}).selectOption('PERSONAL_EMPLOYEE');
  await expect(logins.locator('.enterprise-metric-figure strong')).toHaveText('7');
  await filters.getByLabel('Sub product',{exact:true}).selectOption('STANDARD');
  await filters.getByLabel('Date period').selectOption('Today');
  await expect(logins.locator('.enterprise-metric-figure strong')).toHaveText('5');
  await expect(page.locator('.enterprise-stage-breakdown tfoot')).toContainText('5');
  await filters.getByLabel('Product',{exact:true}).selectOption('BUSINESS_LOAN');
  await expect(filters.getByLabel('Sub product',{exact:true})).toHaveValue('');
  await expect(logins.locator('.enterprise-metric-figure strong')).toHaveText('1');
  await filters.getByRole('button',{name:'Reset filters'}).click();
  await expect(logins.locator('.enterprise-metric-figure strong')).toHaveText('8');
  await page.getByRole('article',{name:'Credit Approved',exact:true}).locator('.enterprise-metric-figure').click();
  await expect(page.getByRole('heading',{name:'Credit Approved applications'})).toBeVisible();
  await expect(page.locator('#register tbody tr')).toHaveCount(1);
  await expect(page.locator('#register tbody')).toContainText('APP-FIXTURE-003');
});
test('dashboard shows loading and error instead of false zero counts, then retries',async({page})=>{
  let failure=true;
  await page.clock.setFixedTime(new Date('2027-01-01T12:00:00Z'));
  await page.addInitScript(value=>localStorage.setItem('employee',JSON.stringify(value)),session);
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/api/branches/1/cases'){
      if(failure){await new Promise(resolve=>setTimeout(resolve,300));return route.fulfill({status:500,json:{detail:'Synthetic failure'}});}
      return route.fulfill({status:200,json:fixtureRows});
    }
    return route.fulfill({status:200,json:path==='/api/session'?session:path==='/api/workflow-master'?{configuration:{stages:[]}}:{items:[],total:0}});
  });
  await page.goto('/');
  await expect(page.getByText('Loading dashboard figures…')).toBeVisible();
  await expect(page.locator('.enterprise-metric')).toHaveCount(0);
  await expect(page.getByText('Dashboard data could not be loaded.')).toBeVisible();
  await expect(page.locator('.enterprise-metric')).toHaveCount(0);
  failure=false;
  const dialog=page.getByRole('alertdialog');
  if(await dialog.isVisible())await dialog.getByRole('button',{name:'Close alert'}).click();
  await page.locator('.enterprise-dashboard-state').getByRole('button',{name:'Retry'}).click();
  await expect(page.getByRole('article',{name:'Logins',exact:true}).locator('.enterprise-metric-figure strong')).toHaveText('8');
});
