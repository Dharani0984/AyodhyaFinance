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
  await expect(page.getByText('LD-BM-HYD-DEMO-001', {exact:true}).first()).toBeVisible();
});
