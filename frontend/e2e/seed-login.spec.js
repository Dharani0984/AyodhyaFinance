import {test, expect} from '@playwright/test';

test('isolated MySQL seed permits Hyderabad BM login and shows the assigned lead', async ({page}) => {
  test.skip(process.env.LOS_E2E !== '1', 'Requires the isolated MySQL runner');
  await page.goto('/');
  await page.getByLabel('Mobile number, email or employee code').fill('DEMO_BM_HYD');
  await page.getByLabel('Password').fill(process.env.DEMO_EMPLOYEE_PASSWORD);
  const login = page.waitForResponse(r => r.url().endsWith('/api/login') && r.request().method() === 'POST');
  await page.getByRole('button', {name:'Sign in'}).click();
  expect((await login).status()).toBe(200);
  await expect(page.getByRole('navigation', {name:'Main navigation'})).toBeVisible();
  await page.getByRole('button', {name:'Leads', exact:true}).click();
  const lead=page.getByRole('row').filter({hasText:'LD-BM-HYD-DEMO-001'});
  await expect(lead).toBeVisible();
  await lead.getByRole('button',{name:'Open',exact:true}).click();
  const summary=page.getByRole('region',{name:'Application summary'});
  await expect(summary).toContainText('LD-BM-HYD-DEMO-001');
  await expect(page.getByRole('heading',{name:'Lead details'})).toBeVisible();
  const convert=page.getByRole('button',{name:'Convert to Application'});
  await expect(convert).toBeVisible();
  if(await convert.isDisabled())await expect(convert).toHaveAccessibleDescription(/Masters > Products/);
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    await page.evaluate(()=>window.scrollTo(0,document.body.scrollHeight));
    const box=await summary.boundingBox();
    expect(box.y).toBeGreaterThanOrEqual(55);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    await page.screenshot({path:test.info().outputPath('hyderabad-lead-'+width+'.png')});
  }
  expect(await page.pageErrors()).toEqual([]);
});

const operations=['Dashboard','Applications','Reports'];
const sales=['Dashboard','Leads','Applications','Reports'];
const policy=[...operations.slice(0,2),'Masters','Reports','Settings'];
const manager=['Dashboard','Allocation','Applications','Reports'];
const menus={
  SM001:sales,BM001:['Dashboard','Allocation','Leads','Applications','Reports'],DEMO_BM_HYD:sales,PREOPS001:manager,
  CREDIT001:operations,CREDITANALYST001:operations,CREDITMGR001:manager,
  REGIONALCREDIT001:operations,CCO001:operations,PRESAN001:operations,
  SANCTION001:manager,POSTOPS001:operations,QC001:manager,DISBURSEMENT001:operations,
  POLICYMAKER01:policy,POLICYAPPROVER01:policy,
  SUPER01:['Dashboard','Allocation','Leads','Applications','Masters','Reports','Governance','Settings']
};

for(const [identifier,expected] of Object.entries(menus)){
  test(identifier+' seeded navigation',async({page},testInfo)=>{
    test.skip(process.env.LOS_E2E!=='1','Requires isolated MySQL');
    const login=await page.request.post('/api/login',{data:{identifier,password:process.env.DEMO_EMPLOYEE_PASSWORD}});
    expect(login.status()).toBe(200);
    await page.addInitScript(data=>localStorage.setItem('employee',JSON.stringify(data)),await login.json());
    await page.goto('/');
    const nav=page.getByRole('navigation',{name:'Main navigation'});
    await expect(nav).toBeVisible();
    const buttons=nav.locator('.accordion-main');
    expect(await buttons.evaluateAll(nodes=>nodes.map(n=>n.getAttribute('aria-label')))).toEqual(expected);
    for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
      await page.setViewportSize({width,height});
      await page.evaluate(()=>document.fonts.ready);
      for(const button of await buttons.all()){
        await button.scrollIntoViewIfNeeded();
        await expect(button).toBeInViewport({ratio:0.98});
      }
      expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await page.screenshot({path:testInfo.outputPath(identifier+'-'+width+'.png')});
    }
    await nav.getByRole('button',{name:'Collapse navigation'}).click();
    await expect(nav.getByRole('button',{name:'Expand navigation'})).toBeVisible();
    expect(await page.pageErrors()).toEqual([]);
  });
}
