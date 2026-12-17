import {expect} from '@playwright/test';

export async function completeCustomer(page,{pan='ABCDE1234F',email='customer@example.invalid',verifyDraft=false}={}){
  const panel=page.locator('.customer-onboarding');
  await expect(panel).toBeVisible();
  const submit=panel.getByRole('button',{name:'Submit customer and proceed'});
  await expect(submit).toBeDisabled();
  for(const [key,value] of Object.entries({prefix:'Mr',gender:'Male',marital_status:'Married',residential_status:'Resident',occupation_type:'Salaried',sub_occupation_type:'Private employee',income_category:'Salary',residence_type:'OWNED',preferred_language:'English'}))
    await panel.locator('[name="'+key+'"]').selectOption(value);
  for(const [key,value] of Object.entries({father_name:'Synthetic Father',mother_name:'Synthetic Mother',spouse_name:'Synthetic Spouse',email,monthly_income:'30000',residence_months:'60',dependants:'1'}))
    await panel.locator('[name="'+key+'"]').fill(value);
  if(await panel.locator('[name="pan"]').isEditable())await panel.locator('[name="pan"]').fill(pan);
  await expect(panel.locator('[name="yearly_income"]')).toHaveValue('360000');
  if(verifyDraft){
    const saved=page.waitForResponse(r=>r.url().endsWith('/customer-profile')&&r.request().method()==='PUT');
    await panel.getByRole('button',{name:'Save customer draft'}).click();
    const response=await saved;expect(response.status(),await response.text()).toBe(200);
    await expect(panel.getByText('Draft saved.',{exact:true})).toBeVisible();
    const leadId=response.url().split('/').at(-2);
    const persisted=await (await page.request.get('/api/los/application/cases/'+leadId)).json();
    expect(persisted.payload.customer_onboarding_draft.father_name).toBe('Synthetic Father');
    expect(persisted.application_number).toBeNull();
    expect(persisted.customer_id).toBeUndefined();
  }
  await panel.getByRole('button',{name:'Continue to address'}).click();
  for(const [key,value] of Object.entries({current_house:'12',current_street:'Demo Street',current_landmark:'Demo Landmark',current_place:'Hyderabad',current_pincode:'500001',current_district:'Hyderabad'}))
    await panel.locator('[name="'+key+'"]').fill(value);
  await panel.locator('[name="current_proof"]').selectOption('AADHAAR');
  await panel.getByLabel('Permanent address is the same as communication address').check();
  await panel.getByRole('button',{name:'Continue to review'}).click();
  await expect(submit).toBeEnabled();
  const converted=page.waitForResponse(r=>r.url().endsWith('/convert')&&r.request().method()==='POST');
  await submit.click();
  const response=await converted;
  expect(response.status(),await response.text()).toBe(200);
  const result=await response.json();
  expect(result.customer_code).toMatch(/^CUS-/);
  return result;
}
