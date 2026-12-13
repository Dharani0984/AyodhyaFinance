import {test, expect} from '@playwright/test';

test('Credit Analyst dashboard lists only assigned cases without Application-stage access', async ({page}) => {
  const session = {
    employee_id: 7, employee_code: 'CREDITANALYST001', full_name: 'Credit Analyst One',
    role_codes: ['CREDIT_ANALYST'], permissions: [], branches: [1], review_roles: [[1, 'CREDIT_ANALYST']],
  };
  const requested = [];
  await page.addInitScript(value => localStorage.setItem('employee', JSON.stringify(value)), session);
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    requested.push(path);
    let body = {};
    if (path === '/api/workflow-master') body = {configuration: {stages: []}, menu_catalog: [], revision: 1};
    else if (path === '/api/los/credit/queue') body = {items: [
      {id: 1, application_number: 'APP-CAM-DEMO-001', product_code: 'PERSONAL_EMPLOYEE',
        requested_amount: 300000, sub_stage: 'Credit Appraisal', assigned_to_me: true,
        assigned_analyst_name: 'Credit Analyst One'},
      {id: 2, application_number: 'APP-OTHER-002', assigned_to_me: false},
    ]};
    await route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify(body)});
  });

  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'My Credit cases'})).toBeVisible();
  const assigned = page.getByRole('link', {name: /APP-CAM-DEMO-001/});
  await expect(assigned).toBeVisible();
  await expect(page.getByText(/Assigned to Credit Analyst One/)).toBeVisible();
  await expect(page.getByText('APP-OTHER-002')).toHaveCount(0);
  await expect(page.getByRole('button', {name: /Create application/})).toHaveCount(0);
  expect(requested.some(path => path.startsWith('/api/los/application/leads'))).toBe(false);
  await assigned.click();
  await expect(page).toHaveURL(/case=APP-CAM-DEMO-001/);
});
