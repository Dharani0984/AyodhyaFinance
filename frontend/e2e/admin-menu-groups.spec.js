import {test,expect} from '@playwright/test';

async function openAdmin(page){
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url());const path=url.pathname;
    let data={items:[],total:0,page:1,page_size:200};
    if(path.endsWith('/workflow-master'))data={configuration:{stages:[]},menu_catalog:[],revision:1,can_edit:true};
    if(path.endsWith('/project-checklist'))data={items:[],can_edit:true};
    if(path.endsWith('/source-users'))data={items:[]};
    if(path.endsWith('/login')||path.endsWith('/session'))data={employee_id:1,employee_code:'ADMIN01',full_name:'Admin User',role_codes:['SUPER_ADMIN'],permissions:['*'],branches:[1],access_admin:true,policy_admin:true,can_check_approvals:true,can_edit_policy:true,can_approve_policy:true};
    await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)});
  });
  await page.addInitScript(()=>localStorage.setItem('employee',JSON.stringify({employee_id:1,employee_code:'ADMIN01',full_name:'Admin User',role_codes:['SUPER_ADMIN'],permissions:['*'],branches:[1],access_admin:true,policy_admin:true,can_check_approvals:true,can_edit_policy:true,can_approve_policy:true})));
  await page.goto('/');
  await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
}

test('Organisation menu opens Branches',async({page})=>{await openAdmin(page);await page.getByRole('button',{name:'Masters'}).click();await page.getByRole('button',{name:'Branches'}).click();await expect(page.getByText('BRANCH MASTER')).toBeVisible();});
test('Products menu opens Product master',async({page})=>{await openAdmin(page);await page.getByRole('button',{name:'Masters'}).click();await page.getByRole('button',{name:'Products',exact:true}).click();await expect(page.getByRole('heading',{name:'Product masters'})).toBeVisible();});
test('Vendors & Partners menu opens Vendors',async({page})=>{await openAdmin(page);await page.getByRole('button',{name:'Masters'}).click();await page.getByRole('button',{name:'Vendors'}).click();await expect(page.getByRole('heading',{name:'Vendors'})).toBeVisible();});
test('Geography menu opens States',async({page})=>{await openAdmin(page);await page.getByRole('button',{name:'Masters'}).click();await page.getByRole('button',{name:'States'}).click();await expect(page.getByRole('heading',{name:'States'})).toBeVisible();});
test('Support menu opens Reason Codes',async({page})=>{await openAdmin(page);await page.getByRole('button',{name:'Masters'}).click();await page.getByRole('button',{name:'Reason Codes'}).click();await expect(page.getByRole('heading',{name:'Reason codes'})).toBeVisible();});
test('Governance menu opens Pending Approvals',async({page})=>{await openAdmin(page);await page.getByRole('button',{name:'Governance'}).click();await page.getByRole('button',{name:'Pending Approvals'}).click();await expect(page.getByRole('heading',{name:'Pending Approvals'})).toBeVisible();});
test('Settings menu opens Settings',async({page})=>{await openAdmin(page);await page.getByRole('button',{name:'Settings',exact:true}).first().click();await page.getByRole('button',{name:'Settings',exact:true}).last().click();await expect(page.getByRole('heading',{name:'Settings'})).toBeVisible();});
