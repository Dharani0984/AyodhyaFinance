import {test,expect} from '@playwright/test';

test('blocking API errors show a reference, persistent toast and fit three desktop widths',async({page})=>{
  await page.route('**/api/login',route=>route.fulfill({status:500,
    headers:{'X-Request-ID':'alert-regression-001'},json:{detail:{message:'database password=private',
      technical_details:{exception_summary:'OperationalError',traceback:'secret payload'}}}}));
  await page.goto('/');
  await page.getByLabel('Mobile number, email or employee code').fill('TEST');
  await page.getByLabel('Password',{exact:true}).fill('invalid-test');
  await page.getByRole('button',{name:'Sign in'}).click();
  const dialog=page.getByRole('alertdialog');
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText('alert-regression-001');
  await expect(dialog).not.toContainText('private');
  await dialog.getByText('Show technical details').click();
  await expect(dialog).toContainText('HTTP status: 500');
  await expect(dialog).not.toContainText('secret payload');
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const box=await dialog.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  await dialog.getByRole('button',{name:'Close alert'}).click();
  const toast=page.locator('.feedback-item.error').filter({hasText:'alert-regression-001'});
  await expect(toast).toBeVisible();
  const box=await toast.boundingBox();
  expect(box.y).toBeLessThan(100);
  await page.waitForTimeout(5500);
  await expect(toast).toBeVisible();
  await toast.getByRole('button',{name:'Dismiss message'}).click();
  await expect(toast).toHaveCount(0);
  await page.route('**/api/login',route=>route.fulfill({status:422,json:{detail:[{loc:['body','identifier'],msg:'Enter a valid employee code'}]}}));
  await page.getByRole('button',{name:'Sign in'}).click();
  await expect(page.getByText('Enter a valid employee code')).toBeVisible();
  await expect(page.getByLabel('Mobile number, email or employee code')).toHaveAttribute('aria-invalid','true');
  await expect(page.locator('.feedback-item.error')).toBeVisible();
  await expect(dialog).toHaveCount(0);
});
