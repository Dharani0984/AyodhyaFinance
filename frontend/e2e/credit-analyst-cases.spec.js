import {test, expect} from '@playwright/test';

test('Credit Analyst dashboard lists only assigned cases without Application-stage access', async ({page}) => {
  const session = {
    employee_id: 7, employee_code: 'CREDITANALYST001', full_name: 'Credit Analyst One',
    role_codes: ['CREDIT_ANALYST'], permissions: [], branches: [1], review_roles: [[1, 'CREDIT_ANALYST']],
  };
  const requested = [];
  const stages = [
    {code: 'Application', label: 'Application', sort_order: 1, steps: [{code: 'sales_submission', label: 'Sales Submission', sort_order: 1}]},
    {code: 'Credit', label: 'Credit', sort_order: 2, steps: [{code: 'credit_allocation', label: 'Credit Allocation', sort_order: 1}, {code: 'cam', label: 'CAM (Credit Appraisal Memo)', sort_order: 2}]},
  ];
  const application = {id: 1, application_number: 'APP-CAM-DEMO-001', branch_id: 1,
    branch_name: 'Branch 1', product_code: 'PERSONAL_EMPLOYEE', product_name: 'Personal / Employee Loan',
    sub_product_code: 'STANDARD', requested_amount: 300000, tenure_months: 24,
    stage: 'Credit', sub_stage: 'CAM (Credit Appraisal Memo)', status: 'Assigned', step_state: {}};
  const creditCase = {application_id: 1, application_number: application.application_number, branch_id: 1,
    stage: 'Credit', step: 'CAM (Credit Appraisal Memo)', status: 'Assigned', requested_amount: 300000, tenure_months: 24,
    product_code: 'PERSONAL_EMPLOYEE', product_name: 'Personal / Employee Loan',
    roles: ['CREDIT_ANALYST'], assigned_analyst_id: 7, product_limits: {}, sections: {}, bureau_summary: {},
    appraisal_draft: {payload: {}, completed_tabs: []}, cam_readiness: {items: [], required: 7, complete: 0, ready: false},
    appraisals: [], deviations: [], conditions: [], assignments: []};
  await page.addInitScript(value => localStorage.setItem('employee', JSON.stringify(value)), session);
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    requested.push(path);
    let body = {};
    if(path==='/api/session') body=session;
    else if(path==='/api/workflow-master') body = {configuration: {stages, products: {
      PERSONAL_EMPLOYEE: {stages, tabs: ['Borrower', 'Bureau']},
    }}, menu_catalog: [], revision: 1};
    else if (path === '/api/los/credit/queue') body = {items: [
      {id: 1, application_number: 'APP-CAM-DEMO-001', product_code: 'PERSONAL_EMPLOYEE',
        requested_amount: 300000, sub_stage: 'CAM (Credit Appraisal Memo)', assigned_to_me: true,
        assigned_analyst_name: 'Credit Analyst One'},
      {id: 2, application_number: 'APP-OTHER-002', assigned_to_me: false},
    ]};
    else if (path === '/api/branches/1/cases/APP-CAM-DEMO-001') body = application;
    else if (path === '/api/branches/1/cases/APP-CAM-DEMO-001/history' ||
      path === '/api/branches/1/cases/APP-CAM-DEMO-001/sections' ||
      path === '/api/branches/1/cases/APP-CAM-DEMO-001/documents' ||
      path === '/api/branches/1/cases/APP-CAM-DEMO-001/queries') body = [];
    else if (path === '/api/los/credit/cases/1') body = creditCase;
    else if (path === '/api/los/credit/options') body = {deviation_reasons: [], rejection_reasons: []};
    await route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify(body)});
  });

  await page.goto('/');
  await expect(page.getByRole('heading', {name: 'My Credit cases', level:2})).toBeVisible();
  const assigned = page.getByRole('link', {name: /APP-CAM-DEMO-001/});
  await expect(assigned).toBeVisible();
  await expect(page.getByText(/Assigned to Credit Analyst One/)).toBeVisible();
  await expect(page.getByText('APP-OTHER-002')).toHaveCount(0);
  await expect(page.getByRole('button', {name: /Create application/})).toHaveCount(0);
  expect(requested.some(path => path.startsWith('/api/los/application/leads'))).toBe(false);
  await assigned.click();
  await expect(page).toHaveURL(/case=APP-CAM-DEMO-001/);
  await expect(page.getByRole('heading', {name: 'Credit Appraisal Memo'})).toBeVisible();
  await expect(page.getByRole('heading', {name: 'Bureau', exact: true})).toHaveCount(0);
});
