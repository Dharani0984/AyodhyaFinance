import {completeCustomer} from './customer-onboarding';
import {test, expect} from '@playwright/test';

test('isolated MySQL seed permits Hyderabad BM login and shows the assigned lead', async ({page,request}) => {
  test.skip(process.env.LOS_E2E !== '1', 'Requires the isolated MySQL runner');
  test.setTimeout(120000);
  await page.goto('/?branch=1&case=OLD-UNAVAILABLE-CASE');
  await page.getByLabel('Mobile number, email or employee code').fill('DEMO_BM_HYD');
  await page.getByLabel('Password',{exact:true}).fill(process.env.DEMO_EMPLOYEE_PASSWORD);
  const login = page.waitForResponse(r => r.url().endsWith('/api/login') && r.request().method() === 'POST');
  await page.getByRole('button', {name:'Sign in'}).click();
  const loginResponse=await login;
  expect(loginResponse.status()).toBe(200);
  const loginData=await loginResponse.json();
  expect(loginData.branches).not.toContain(1);
  await expect(page).not.toHaveURL(/OLD-UNAVAILABLE-CASE/);
  // Even a stale localStorage branch must not survive a server denial.
  await page.evaluate(()=>{const employee=JSON.parse(localStorage.getItem('employee'));employee.branches=[1,...employee.branches];localStorage.setItem('employee',JSON.stringify(employee));});
  await page.goto('/?branch=1');
  await expect(page.getByRole('banner').getByLabel('Branch',{exact:true})).toHaveValue(String(loginData.branches[0]));
  await expect(page).not.toHaveURL(/branch=1(?:&|$)/);

  await expect(page.getByRole('navigation', {name:'Main navigation'})).toBeVisible();
  await page.getByRole('button', {name:'Leads', exact:true}).click();
  const lead=page.getByRole('row').filter({hasText:'LD-BM-HYD-DEMO-001'});
  await expect(lead).toBeVisible();
  await lead.getByRole('button',{name:'Open',exact:true}).click();
  const summary=page.getByRole('region',{name:'Application summary'});
  await expect(summary).toContainText('LD-BM-HYD-DEMO-001');
  await expect(page.getByRole('heading',{name:'Lead details'})).toBeVisible();
  const leadList=await (await page.request.get('/api/los/application/leads')).json();
  const intakeId=leadList.items.find(item=>item.lead_number==='LD-BM-HYD-DEMO-001').id;
  const leadUrl='/api/los/application/leads/'+intakeId;
  expect((await page.request.post(leadUrl+'/convert',{data:{}})).status()).toBe(422);
  const before=await (await page.request.get('/api/los/application/cases/'+intakeId)).json();
  expect(before.application_number).toBeNull();
  expect(before.customer_id).toBeUndefined();
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    await page.evaluate(()=>window.scrollTo(0,document.body.scrollHeight));
    const box=await summary.boundingBox();
    expect(box.y).toBeGreaterThanOrEqual(55);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    await page.screenshot({path:test.info().outputPath('hyderabad-lead-'+width+'.png')});
  }
  page.on('response',async r=>{
    if (r.status()>=400 && r.url().includes('/api/')) console.log(r.url(),r.status(),(await r.text()).slice(0,280));
  });
  const conversion=await completeCustomer(page,{pan:'HYDPA1234Z',verifyDraft:true});
  const retry=await (await page.request.post(leadUrl+'/convert',{data:{}})).json();
  expect(retry.customer_id).toBe(conversion.customer_id);
  expect(retry.customer_code).toBe(conversion.customer_code);
  expect(retry.application_number).toBe(conversion.application_number);
  const registered=await (await page.request.get('/api/los/application/cases/'+conversion.id)).json();
  expect(registered.customer_code).toBe(conversion.customer_code);
  expect(registered.customer_profile.father_name).toBe('Synthetic Father');
  expect(registered.customer_profile.current_state).toBe('Telangana');
  const borrower=registered.sections.find(item=>item.section_code==='borrower').payload;
  expect(borrower.father_name).toBe('Synthetic Father');
  expect(borrower.current_address).toContain('Demo Street');
  expect(borrower.permanent_address).toBe(borrower.current_address);
  expect(borrower.pan).toBe('HYDPA1234Z');
  const intakeUrl='/api/los/application/cases/'+conversion.id;
  await expect(page.locator('[name="current_address"]')).toBeVisible();
  await page.getByText('View registered customer profile',{exact:true}).click();
  await expect(page.getByText('Synthetic Father',{exact:true})).toBeVisible();
  // Reopen via the canonical Application Register URL, not the original lead URL.
  const openedBranch=(await (await page.request.get(intakeUrl)).json()).branch_id;
  await page.goto('/?branch='+openedBranch+'&case='+encodeURIComponent(conversion.application_number));
  await expect(page).toHaveURL(/application_lead=/);
  await expect(page.locator('[name="current_address"]')).toBeVisible();
  const nav=page.getByRole('navigation',{name:'Application sections'});
  await expect(nav.getByRole('button',{name:/Bank Summary/})).toBeVisible();
  await expect(page.getByText(/Application · Due/)).toBeVisible();
  await page.getByText(/Query inbox .*Raise a query/).click();
  await page.getByLabel('Question',{exact:true}).fill('Please confirm the address');
  await page.getByLabel('Due date and time').fill('2030-10-20T10:30');
  const opened=page.waitForResponse(r=>r.url().endsWith('/queries')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Raise query',exact:true}).click();
  const raised=await opened;
  expect(raised.status(),await raised.text()).toBe(201);
  const queryUrl=raised.url()+'/'+(await raised.json()).id;
  await expect(page.getByText('Application · Paused (query)')).toBeVisible();
  await page.getByLabel('Response',{exact:true}).fill('Verified address');
  await page.getByRole('button',{name:'Respond',exact:true}).click();
  await expect(page.getByText(/· RESPONDED/)).toBeVisible();
  const loginAdmin=await request.post('/api/login',{data:{identifier:'SUPER01',password:process.env.DEMO_EMPLOYEE_PASSWORD}});
  expect(loginAdmin.ok()).toBeTruthy();
  expect((await request.post(queryUrl+'/clear')).ok()).toBeTruthy();
  expect((await request.post(queryUrl+'/reopen')).ok()).toBeTruthy();
  expect((await page.request.post(queryUrl+'/respond',{data:{response_text:'Checked again'}})).ok()).toBeTruthy();
  expect((await request.post(queryUrl+'/clear')).ok()).toBeTruthy();
  // Reproduce a real seeded catalogue with only Aadhaar approved.
  const checker=await request.post('/api/login',{data:{identifier:'POLICYAPPROVER01',password:process.env.DEMO_EMPLOYEE_PASSWORD}});
  expect(checker.ok()).toBeTruthy();
  const catalog=await request.get('/api/masters/documents');
  expect(catalog.ok()).toBeTruthy();
  const mandatoryCodes=['AADHAAR','PAN','ADDRESS_PROOF','PHOTOGRAPH','SALARY_SLIPS','BANK_STATEMENT','EMPLOYMENT_ID'];
  const mapped=(await catalog.json()).items.filter(item=>mandatoryCodes.includes(item.document_type)&&item.version===1);
  expect(mapped).toHaveLength(7);
  const approve=async item=>request.post('/api/masters/documents/'+item.id+'/approve',{data:{remarks:'Isolated document catalogue regression review'}});
  expect((await approve(mapped.find(item=>item.document_type==='AADHAAR'))).ok()).toBeTruthy();
  await nav.getByRole('button',{name:/Documents/}).click();
  await page.getByRole('button',{name:'Refresh checklist'}).click();
  const select=page.locator('select[name="document_code"]');
  await expect(select.locator('option[value="AADHAAR"]')).toHaveCount(1);
  await expect(select.locator('option:disabled')).toHaveCount(6);
  await expect(page.getByText(/6 mandatory document types need configuration review/)).toBeVisible();
  // A forged upload and an unauthorized BM checker action still fail.
  const pan=mapped.find(item=>item.document_type==='PAN');
  expect((await page.request.post('/api/masters/documents/'+pan.id+'/approve',{data:{remarks:'Should be denied'}})).status()).toBe(403);
  expect((await page.request.post(intakeUrl+'/documents',{multipart:{document_code:'PAN',file:{name:'fake.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.4 synthetic')}}})).status()).toBe(422);
  await page.screenshot({path:test.info().outputPath('partial-approval.png')});
  for(const item of mapped.filter(item=>item.document_type!=='AADHAAR')){
    const response=await approve(item);
    expect(response.status(),await response.text()).toBe(200);
  }
  await page.getByRole('button',{name:'Refresh checklist'}).click();
  await expect(select.locator('option:disabled')).toHaveCount(0);
  await expect(select.locator('option')).toHaveCount(8);
  // An approved new document version is not automatically selected by an existing product.
  const linkedPAN=(await (await request.get('/api/masters/documents')).json()).items.find(item=>item.id===pan.id);
  const link=linkedPAN.mapped_products.find(item=>item.product_code==='PERSONAL_EMPLOYEE'&&item.sub_product_code==='STANDARD'&&item.effective);
  expect(link).toBeTruthy();
  const activeProduct=(await (await request.get('/api/masters/products')).json()).items.find(item=>item.id===link.product_version_id);
  expect((await request.post('/api/login',{data:{identifier:'POLICYMAKER01',password:process.env.DEMO_EMPLOYEE_PASSWORD}})).ok()).toBeTruthy();
  const newPANResponse=await request.put('/api/masters/documents/'+pan.id,{data:{...pan,max_size_mb:6,change_reason:'Update PAN upload size for mapping regression'}});
  expect(newPANResponse.status(),await newPANResponse.text()).toBe(200);
  const newPAN=await newPANResponse.json();
  const mappingUrl='/api/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD';
  const mappingState=await (await request.get(mappingUrl)).json();
  const saveMapping=await request.post(mappingUrl,{data:{product_version_id:activeProduct.id,expected_active_id:mappingState.active_revision?.id??null,expected_pending_id:mappingState.pending_revision?.id??null,change_reason:'Revise PAN mapping without changing terms',items:mappingState.active_items.map(item=>({...item,document_version_id:item.document_version_id===pan.id?newPAN.id:item.document_version_id}))}});
  expect(saveMapping.status(),await saveMapping.text()).toBe(201);
  const pending=await saveMapping.json();
  expect((await request.post('/api/login',{data:{identifier:'POLICYAPPROVER01',password:process.env.DEMO_EMPLOYEE_PASSWORD}})).ok()).toBeTruthy();
  expect((await request.post('/api/masters/documents/'+newPAN.id+'/approve',{data:{remarks:'Verify new PAN version'}})).ok()).toBeTruthy();
  const panLimit=async()=>Number((await (await page.request.get(intakeUrl)).json()).document_requirements.find(item=>item.code==='pan').max_size_mb);
  expect(await panLimit()).toBe(Number(pan.max_size_mb));
  const publish=await request.post(mappingUrl+'/'+pending.id+'/approve',{data:{remarks:'Verify independent mapping'}});
  expect(publish.status(),await publish.text()).toBe(200);
  const unchanged=(await (await request.get('/api/masters/products')).json()).items.find(item=>item.id===activeProduct.id);
  expect(unchanged).toEqual(activeProduct);
  expect((await (await request.get(mappingUrl)).json()).product_version_id).toBe(activeProduct.id);
  await page.getByRole('button',{name:'Refresh checklist'}).click();
  expect(await panLimit()).toBe(6);
  await expect(select.locator('option:disabled')).toHaveCount(0);
  expect((await request.post('/api/login',{data:{identifier:'SUPER01',password:process.env.DEMO_EMPLOYEE_PASSWORD}})).ok()).toBeTruthy();
  const checklist=page.getByRole('region',{name:'Document checklist'});
  await expect(checklist.getByText(/Missing:/)).toBeVisible();
  const workflow=page.getByRole('navigation',{name:'Case workflow stages'});
  await expect(workflow.getByRole('button',{name:/^Borrower/})).toHaveCount(0);
  await expect(page.getByRole('navigation',{name:'Main navigation'}).getByRole('button',{name:/^Borrower/})).toHaveCount(0);
  // Also reproduce the user's expanded global sidebar layout.
  const expand=page.getByRole('button',{name:'Expand navigation',exact:true});
  if(await expand.isVisible())await expand.click();
  const stageLabels=['Application','Pre-Ops','Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal'];
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    let previousBottom=0;
    for(const label of stageLabels) {
      const stage=workflow.getByRole('button',{name:label,exact:true});
      await expect(stage).toBeInViewport({ratio:0.95});
      const rect=await stage.boundingBox();
      expect(rect.y).toBeGreaterThanOrEqual(previousBottom-1);
      previousBottom=rect.y+rect.height;
      expect(await stage.evaluate(el=>getComputedStyle(el).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)');
    }
    for(const label of await nav.locator('button > span').all()){
      expect(await label.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBeTruthy();
    }
    const checkbox=await page.locator('[name="password_protected"]').boundingBox();
    expect(checkbox.width).toBeLessThanOrEqual(20);
    // A resized/previously scrolled case is not guaranteed to start at the
    // upload form. Use the real checklist action and verify it brings the
    // controls into view and keeps keyboard focus on the file input.
    const choose=checklist.getByRole('row').filter({hasText:/Aadhaar/i}).getByRole('button',{name:'Select document'});
    await choose.click();
    const documentSelect=page.locator('select[name="document_code"]');
    await expect(documentSelect).toHaveValue('AADHAAR');
    await expect(documentSelect).toBeInViewport({ratio:0.95});
    await expect(page.locator('input[name="file"]')).toBeFocused();
    await expect(page.locator('input[name="file"]')).toBeInViewport({ratio:0.95});
    // Trial action additionally rejects controls hidden behind sticky UI.
    await documentSelect.click({trial:true});
    await page.screenshot({path:test.info().outputPath('document-checklist-'+width+'.png')});
  }
  await expect(page.getByRole('navigation',{name:'Application sections'})).toHaveCount(1);
  const upload=page.locator('input[name="file"]');
  const codes=await page.locator('select[name="document_code"] option').evaluateAll(nodes=>nodes.filter(n=>!n.disabled).map(n=>n.value).filter(Boolean));
  expect(codes.length).toBeGreaterThan(0);
  for(const code of codes){
    await page.locator('[name="document_code"]').selectOption(code);
    await upload.setInputFiles({name:code+'.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.4 synthetic')});
    const saved=page.waitForResponse(r=>r.url().endsWith('/documents')&&r.request().method()==='POST');
    await page.getByRole('button',{name:'Upload',exact:true}).click();
    expect((await saved).status()).toBe(201);
    await expect(upload).toHaveValue('');
    await expect(page.getByRole('link',{name:code+'.pdf',exact:true})).toBeVisible();
  }
  const documentState=await (await page.request.get(intakeUrl)).json();
  expect(documentState.document_requirements.filter(item=>item.mandatory&&!item.uploaded)).toEqual([]);
  await expect(checklist.getByText(/of [0-9]+ mandatory documents uploaded/)).toBeVisible();
  await expect(checklist.getByText(/Missing:/)).toHaveCount(0);
  await expect(checklist.getByText('Pending Pre-Ops verification').first()).toBeVisible();
  expect(documentState.step_state['Documents Upload']).toBe('Completed');
  await nav.getByRole('button',{name:/PSR/}).click();
  await expect(page.getByText(/minimum 3/i)).toBeVisible();
  const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR1EAAAAASUVORK5CYII=','base64');
  const image=(name)=>({name,mimeType:'image/png',buffer:png});
  await page.locator('input[name="files"]').setInputFiles([image('house.png'),image('business.png'),image('selfie.png')]);
  const types=page.locator('select[name="photo_types"]');
  await types.nth(0).selectOption('house');
  await types.nth(1).selectOption('business');
  await types.nth(2).selectOption('selfie_with_customer');
  await page.locator('[name="latitude"]').fill('17.385');
  await page.locator('[name="longitude"]').fill('78.487');
  const photos=page.waitForResponse(r=>r.url().endsWith('/psr/photos')&&r.request().method()==='POST',{timeout:15000});
  await page.getByRole('button',{name:'Upload photos',exact:true}).click();
  const photoResponse=await photos;
  expect(photoResponse.status(),await photoResponse.text()).toBe(201);
  await expect(page.locator('input[name="files"]')).toHaveValue('');
  await expect(page.getByRole('img',{name:'house.png'})).toBeVisible();
  await page.locator('[name="visit_date"]').fill('2026-12-15');
  await page.locator('[name="officer"]').fill('Demo BM');
  await page.locator('[name="visit_notes"]').fill('Synthetic field visit');
  await complete();
  async function complete(){
    const result=page.waitForResponse(r=>r.url().includes('/sections/')&&r.request().method()==='PUT'&&r.request().postDataJSON().completion_status==='COMPLETE');
    await page.getByRole('button',{name:'Complete tab'}).click();
    const response=await result;
    expect(response.status(),await response.text()).toBe(200);
    await expect(page.getByRole('button',{name:'Complete tab'})).toBeEnabled();
  }
  await nav.getByRole('button',{name:/Borrower/}).click();
  // Registered borrower data is prefilled and edits must carry an audit reason.
  await page.getByLabel('Reason for modifying saved data').fill('Complete synthetic borrower residence details for acceptance');
  for(const [name,value] of Object.entries({current_address:'Current address',current_pincode:'500001',
    permanent_address:'Permanent address',permanent_pincode:'500001',residence_type:'OWNED',years_at_residence:'5',
    marital_status:'MARRIED',dependants:'1'}))await page.locator('[name="'+name+'"]').fill(value);
  await expect(page.getByText(/^Saved [0-9]+:[0-9]+$/)).toBeVisible();
  await expect.poll(async()=>{const result=await page.request.get(intakeUrl);expect(result.ok()).toBeTruthy();return (await result.json()).sections.find(s=>s.section_code==='borrower')?.payload?.current_address;}).toBe('Current address');
  await nav.getByRole('button',{name:/Financial/}).click();
  await nav.getByRole('button',{name:/Borrower/}).click();
  await expect(page.locator('[name="current_address"]')).toHaveValue('Current address');
  await complete();
  await nav.getByRole('button',{name:/Financial/}).click();
  for(const [name,value] of Object.entries({employer_name:'Employer',employer_type:'PRIVATE',designation:'Staff',
    employment_since:'2019-01-01',employee_id:'EMP001',gross_salary:'35000',net_salary:'30000',salary_bank_name:'Sample Bank'}))
    await page.locator('[name="'+name+'"]').fill(value);
  await page.locator('[name="employment_type"]').selectOption('Salaried');
  await page.locator('[name="salary_account"]').check();
  await complete();
  await nav.getByRole('button',{name:/References/}).click();
  for(const [name,value] of Object.entries({reference_1_name:'Ref One',reference_1_relation:'Friend',reference_1_mobile:'9876543211',
    reference_2_name:'Ref Two',reference_2_relation:'Colleague',reference_2_mobile:'9876543212'}))
    await page.locator('[name="'+name+'"]').fill(value);
  await complete();
  await nav.getByRole('button',{name:/Co-applicants/}).click();
  await page.getByRole('button',{name:'Add co-applicant or guarantor'}).click();
  await page.locator('[name="party_0_full_name"]').fill('Demo Brother');
  await page.locator('[name="party_0_relationship"]').fill('Brother');
  await page.locator('[name="party_0_date_of_birth"]').fill('1990-01-01');
  await page.locator('[name="party_0_mobile"]').fill('9876543216');
  await page.locator('[name="party_0_current_address"]').fill('Demo Address');
  const partySaved=page.waitForResponse(r=>r.url().endsWith('/sections/co_applicants_guarantors')&&r.request().method()==='PUT'&&r.request().postDataJSON().completion_status==='COMPLETE');
  await page.getByRole('button',{name:'Save parties'}).click();
  expect((await partySaved).status()).toBe(200);
  await expect(page.getByRole('button',{name:'Save parties'})).toBeEnabled();
  await nav.getByRole('button',{name:/Communication/}).click();
  await page.locator('[name="nominee_selection"]').selectOption({label:'Demo Brother · Brother'});
  await expect(page.locator('[name="nominee_name"]')).toHaveValue('Demo Brother');
  await expect(page.locator('[name="nominee_date_of_birth"]')).toHaveValue('1990-01-01');
  await page.locator('[name="nominee_relation"]').selectOption('Brother');
  for(const [name,value] of Object.entries({nominee_name:'Demo Brother',nominee_date_of_birth:'1990-01-01',
    nominee_mobile:'9876543216',nominee_address:'Demo Address'}))await page.locator('[name="'+name+'"]').fill(value);
  await page.locator('[name="communication_channels"]').first().check();
  await page.locator('[name="communication_language"]').selectOption('English');
  await complete();
  await nav.getByRole('button',{name:/^[^a-zA-Z]*Summary/}).click();
  await expect(page.getByText('All mandatory Application tabs are complete')).toBeVisible();
  const ready=await (await page.request.get(intakeUrl)).json();
  expect(ready.application_readiness.ready).toBe(true);
  expect(ready.step_state['Application Entry']).toBe('Completed');
  const submitted=page.waitForResponse(r=>r.url().endsWith('/submit')&&r.request().method()==='POST');
  await page.locator('.application-detail-content').getByRole('button',{name:'Sales Submission',exact:true}).click();
  const response=await submitted;
  expect(response.status(),await response.text()).toBe(200);
  expect((await response.json()).stage).toBe('Pre-Ops');
  const persisted=await (await page.request.get(intakeUrl)).json();
  expect(persisted.stage).toBe('Pre-Ops');
  expect(persisted.sales_locked).toBeTruthy();
  expect(persisted.application_clocks.stage.status).toBe('Completed');
  // Operations reviews the canonical copy after the proper stage handoff.
  const reviewDoc=persisted.documents.find(doc=>doc.canonical_id&&doc.review_status==='PENDING');
  expect(reviewDoc).toBeTruthy();
  const reviewPath='/api/branches/'+openedBranch+'/cases/'+encodeURIComponent(conversion.application_number)+'/documents/'+reviewDoc.canonical_id;
  const reviewBody={data:{review_status:'VERIFIED',remarks:'Isolated regression verification'}};
  expect((await page.request.patch(reviewPath,reviewBody)).status()).toBe(403);
  const reviewResponse=await request.patch(reviewPath,reviewBody);
  expect(reviewResponse.status(),await reviewResponse.text()).toBe(200);
  const reviewed=await (await page.request.get(intakeUrl)).json();
  expect(reviewed.documents.find(doc=>doc.id===reviewDoc.id).review_status).toBe('VERIFIED');
  expect(reviewed.document_requirements.some(item=>item.review_status==='VERIFIED'&&item.uploaded)).toBeTruthy();

  expect((await page.request.put(intakeUrl+'/sections/borrower',{data:{payload:{},completion_status:'DRAFT'}})).status()).toBeGreaterThanOrEqual(400);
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
    // Navigation alone cannot prove the queue loads: use the real
    // separate Identity and LOS MySQL schemas for every manager role.
    if(expected.includes('Allocation')){
      const loaded=page.waitForResponse(r=>r.url().endsWith('/api/los/allocation/queue')&&r.request().method()==='GET');
      await nav.getByRole('button',{name:'Allocation',exact:true}).click();
      const response=await loaded;
      expect(response.status(),await response.text()).toBe(200);
      const queue=await response.json();
      await expect(page.getByRole('heading',{name:'Allocation',exact:true})).toBeVisible();
      await expect(page.getByRole('heading',{name:'Unassigned cases',exact:true})).toBeVisible();
      expect(queue.can_manage).toBe(true);
      const ids=queue.cases.map(row=>row.application_id);
      expect(new Set(ids).size).toBe(ids.length);
      const teamIds=queue.teams.map(team=>team.id);
      expect(teamIds.length).toBeGreaterThan(0);
      for(const row of queue.cases.filter(item=>teamIds.includes(item.team_id))){
        expect(row.team_name).toBe(queue.teams.find(team=>team.id===row.team_id).name);
        expect(Number.isFinite(row.tat_left_hours)).toBe(true);
      }
      if(identifier==='SUPER01'){
        expect(queue.cases.length).toBeGreaterThan(0);
        expect(queue.cases.some(row=>row.assignment_id&&row.team_name)).toBeTruthy();
        expect(queue.cases.some(row=>row.application_number==='APP-PREOPS-KYC-DEMO-001')).toBeTruthy();
      }else{
        expect(queue.cases.every(row=>teamIds.includes(row.team_id))).toBeTruthy();
        const denied=await page.request.get('/api/los/allocation/queue?team_id=99999999');
        expect(denied.status()).toBe(403);
      }
      const filtered=await page.request.get('/api/los/allocation/overview?team_id='+teamIds[0]);
      expect(filtered.status(),await filtered.text()).toBe(200);
      expect((await filtered.json()).cases.every(row=>row.team_id===teamIds[0])).toBeTruthy();
    }else if(identifier==='SM001'){
      expect((await page.request.get('/api/los/allocation/queue')).status()).toBe(403);
    }
    await nav.getByRole('button',{name:'Collapse navigation'}).click();
    await expect(nav.getByRole('button',{name:'Expand navigation'})).toBeVisible();
    expect(await page.pageErrors()).toEqual([]);
  });
}

// Run after the seeded navigation/queue inventory checks, which expect
// this practice application to remain in its original Pre-Ops stage.
// This is actual HTTP + isolated MySQL, not provider acceptance or a
// continuation of the other synthetic lead (which is in branch 5).
test('isolated MySQL KYC practice enforces consent, checks and referral handoff to CAM',async({page,request})=>{
  test.skip(process.env.LOS_E2E!=='1','Requires isolated MySQL');
  const login=async(api,identifier)=>{
    const response=await api.post('/api/login',{data:{identifier,password:process.env.DEMO_EMPLOYEE_PASSWORD}});
    expect(response.status(),await response.text()).toBe(200);
  };
  const json=async(response,status=200)=>{
    expect(response.status(),await response.text()).toBe(status);
    return response.json();
  };
  await login(page.request,'PREOPS001');
  await login(request,'SM001');
  const api=page.request;
  const root='/api/branches/1/cases/APP-PREOPS-KYC-DEMO-001';
  const preops=root+'/preops';
  const readiness=async()=>json(await api.get(preops+'/readiness',{params:{step:'KYC Verification'}}));
  const state=async()=>json(await api.get(preops+'/state'));
  const complete=()=>api.post(preops+'/kyc-verification/complete',{data:{remarks:'Synthetic KYC acceptance'}});
  const evidence={check:'pan',status:'VERIFIED',remarks:'Synthetic test KYC evidence only'};
  expect(await json(await api.get(root))).toMatchObject({stage:'Pre-Ops',sub_stage:'KYC Verification'});
  const initial=await state();
  expect(initial.kyc_consent).toEqual({});
  expect(initial.kyc_results).toEqual({});
  expect((await readiness()).ready).toBe(false);
  expect((await complete()).status()).toBe(409);
  expect((await api.post(preops+'/kyc/manual',{data:evidence})).status()).toBe(409);
  const consent={consented:true,purpose:'Synthetic isolated KYC verification',source:'CUSTOMER',consent_mode:'IN_PERSON'};
  expect((await request.post(preops+'/kyc/consent',{data:consent})).status()).toBe(403);
  await json(await api.post(preops+'/kyc/consent',{data:consent}));
  expect((await state()).kyc_consent).toMatchObject({source:'CUSTOMER',purpose:consent.purpose});
  expect((await complete()).status()).toBe(409);
  for(const check of ['pan','aadhaar','address','bank_account']){
    await json(await api.post(preops+'/kyc/manual',{data:{...evidence,check,status:check==='pan'?'MISMATCH':'VERIFIED'}}));
  }
  expect((await readiness()).ready).toBe(false);
  expect((await complete()).status()).toBe(409);
  await json(await api.post(preops+'/kyc/manual',{data:evidence}));
  expect((await readiness()).ready).toBe(true);
  for(const check of ['pan','aadhaar','address','bank_account']){
    expect((await state()).kyc_results[check]).toMatchObject({status:'VERIFIED',verification_mode:'MANUAL'});
  }
  expect(await json(await complete())).toMatchObject({stage:'Pre-Ops',step:'Screening (dedupe, bureau, CERSAI)'});
  expect(await json(await api.get(root))).toMatchObject({stage:'Pre-Ops',sub_stage:'Screening (dedupe, bureau, CERSAI)'});
  expect((await state()).completed_steps).toContain('KYC Verification');
  expect((await api.post(preops+'/kyc/manual',{data:evidence})).status()).toBe(409);
  expect((await complete()).status()).toBe(409);

  // Only the isolated mock adapter is used here. A retry outcome produces
  // REFER without depending on an invented bureau score/threshold.
  const screeningInput={outcome:'retry'};
  const duplicates=await json(await api.get(preops+'/screening/dedupe'));
  if(duplicates.matches.length){
    expect((await api.post(preops+'/screening/run',{data:screeningInput})).status()).toBe(409);
    let reasons=await json(await api.get(preops+'/reason-codes/DUPLICATE_OVERRIDE'));
    if(!reasons.length){
      await login(request,'SUPER01');
      await json(await request.post('/api/masters/reason_codes',{data:{code:'E2E_DUPLICATE_REVIEW',
        reason_type:'DUPLICATE_OVERRIDE',text:'Synthetic isolated duplicate review',stage:'Pre-Ops',status:'ACTIVE'}}),201);
      await login(request,'SM001');
      reasons=await json(await api.get(preops+'/reason-codes/DUPLICATE_OVERRIDE'));
    }
    expect(reasons.length).toBeGreaterThan(0);
    screeningInput.duplicate_override_reason_code=reasons[0].code;
    screeningInput.duplicate_override_reason='Reviewed synthetic test duplicate';
  }
  const screenComplete=preops+'/screening-dedupe-bureau-cersai/complete';
  expect((await api.post(screenComplete,{data:{remarks:'Synthetic screening'}})).status()).toBe(409);
  const result=await json(await api.post(preops+'/screening/run',{data:screeningInput}));
  expect(result.bureau).toMatchObject({mode:'MOCK',policy_decision:'REFER'});
  expect(await json(await api.post(screenComplete,{data:{remarks:'Synthetic referral screening'}})))
    .toMatchObject({stage:'Pre-Ops',step:'Query Clearance'});
  const clearance=()=>api.post(preops+'/query-clearance/complete',{data:{remarks:'Synthetic referral handoff'}});
  const query=await json(await api.post(root+'/queries',{data:{subject:'Synthetic review',query_text:'Confirm synthetic evidence',
    assigned_role:'SM'}}),201);
  expect((await clearance()).status()).toBe(409);
  await json(await request.post(root+'/queries/'+query.id+'/respond',{data:{response_text:'Synthetic evidence confirmed'}}));
  expect((await clearance()).status()).toBe(409);
  await json(await api.post(root+'/queries/'+query.id+'/clear'));
  expect(await json(await clearance())).toMatchObject({stage:'Credit',step:'CAM (Credit Appraisal Memo)'});
  expect(await json(await api.get(root))).toMatchObject({stage:'Credit',sub_stage:'CAM (Credit Appraisal Memo)'});
  const routed=await state();
  expect(routed.screening).toMatchObject({credit_handoff:'CAM_REFERRAL',bureau:{policy_decision:'REFER'}});
  expect(routed.completed_steps).toContain('Query Clearance');
  expect((await clearance()).status()).toBe(409);
});

// Exercise the seeded CM approval practice application only in the disposable DB.
// Use the normal policy checker and role-specific endpoints, never a provider.
test('isolated MySQL final Credit approval issues one LAN and routes conditions to Sanction owner',async({page,request})=>{
  test.skip(process.env.LOS_E2E!=='1','Requires isolated MySQL');
  const login=async(api,identifier)=>{
    const response=await api.post('/api/login',{data:{identifier,password:process.env.DEMO_EMPLOYEE_PASSWORD}});
    expect(response.status(),await response.text()).toBe(200);
    return response.json();
  };
  const json=async(response,status=200)=>{
    expect(response.status(),await response.text()).toBe(status);
    return response.json();
  };
  const api=page.request;
  await login(api,'CREDITMGR001');
  const root='/api/branches/1/cases/APP-CREDIT-APPROVAL-CM-001';
  const initial=await json(await api.get(root));
  expect(initial).toMatchObject({stage:'Credit',sub_stage:'Credit Approval',loan_number:null});
  const credit='/api/los/credit/cases/'+initial.id;
  const lan='/api/los/credit/loan-numbers/by-application/'+initial.id;
  const approval={decision:'APPROVE',comment:'Isolated synthetic final Credit acceptance',validity_days:30};
  expect((await api.get(lan)).status()).toBe(404);
  // SUPER01 also has a seeded CREDIT_MANAGER role in branch 1.
  // Use the actual CAM maker (analyst-only) for the negative role check.
  const maker=await login(request,'CREDITANALYST002');
  expect(maker.role_codes).not.toContain('CREDIT_MANAGER');
  expect((await request.get('/api/los/credit/approval-inbox')).status()).toBe(403);
  expect((await request.post(credit+'/final-approval',{data:approval})).status()).toBe(403);
  await login(request,'POLICYAPPROVER01');
  const catalog=await json(await request.get('/api/policies',{params:{product_code:'PERSONAL_EMPLOYEE'}}));
  const rows=catalog.items.filter(row=>row.policy_key==='credit_approval_authority_matrix');
  if(!rows.some(row=>row.status==='APPROVED')){
    const draft=rows.find(row=>row.status==='DRAFT_PENDING_APPROVAL');
    expect(draft).toBeTruthy();
    expect((await api.post(credit+'/final-approval',{data:approval})).status()).toBe(409);
    await json(await request.post('/api/policies/'+draft.id+'/approve',{data:{remarks:'Isolated seeded authority matrix test only'}}));
  }
  const accepted=await json(await api.post(credit+'/final-approval',{data:approval}));
  expect(accepted).toMatchObject({status:'APPROVED',stage:'Pre-Sanction',next_step:'Conditions Review',decision_locked:true});
  expect(accepted.loan_number).toMatch(/^AF\d{7}$/);
  const issued=await json(await api.get(lan));
  expect(issued).toMatchObject({loan_number:accepted.loan_number,status:'ACTIVE'});
  expect(await json(await api.post(credit+'/final-approval',{data:approval}))).toMatchObject({loan_number:issued.loan_number});
  expect((await json(await api.get(lan))).id).toBe(issued.id);
  const frozen=(await json(await api.get(credit))).final_approval;
  expect(frozen.payload).toMatchObject({approved_amount:'250000',approved_tenure_months:24,annual_rate_pct:'26',loan_number:issued.loan_number});

  await login(api,'PRESAN001');
  const condition={description:'Synthetic condition for isolated Sanction handoff',condition_type:'SANCTION',
    owner_role:'SANCTION',due_stage:'Sanction Decision'};
  const review={items:[condition],remarks:'Synthetic conditions review'};
  await login(request,'SM001');
  expect((await request.post(credit+'/conditions',{data:review})).status()).toBe(403);
  const q=await json(await api.post(root+'/queries',{data:{subject:'Synthetic conditions query',
    query_text:'Confirm the synthetic condition',assigned_role:'SM'}}),201);
  expect((await api.post(credit+'/conditions',{data:review})).status()).toBe(409);
  await json(await request.post(root+'/queries/'+q.id+'/respond',{data:{response_text:'Synthetic evidence confirmed'}}));
  expect((await api.post(credit+'/conditions',{data:review})).status()).toBe(409);
  await json(await api.post(root+'/queries/'+q.id+'/clear'));
  expect(await json(await api.post(credit+'/conditions',{data:review}))).toMatchObject({count:1,next_step:'Sanction Decision'});
  expect((await api.post(credit+'/conditions',{data:review})).status()).toBe(409);
  await login(request,'DEMO_WORKFLOW001');
  const sanction=await json(await request.get('/api/los/post-sanction/cases/'+initial.id));
  expect(sanction).toMatchObject({stage:'Sanction',sub_stage:'Sanction Decision',
    loan_number:issued.loan_number,approved_credit_terms:{amount:'250000',tenure_months:24,annual_interest_rate:'26'}});
  expect(sanction.assignee_user_id).toBe(sanction.actor_id);
  expect((await json(await request.get(root))).assignee_user_id).toBe(sanction.actor_id);
  // No legal documents, SignDesk calls or actual customer sanction are produced.
});
