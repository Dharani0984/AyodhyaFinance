import {test,expect} from '@playwright/test';

async function openAdmin(page,branches=[1]){
  await page.route('**/api/**',async route=>{
    const url=new URL(route.request().url());const path=url.pathname;
    let data={items:[],total:0,page:1,page_size:200};
    if(path.endsWith('/masters/products'))data={items:[{id:1,product_code:'PERSONAL_EMPLOYEE',sub_product_code:'STANDARD',product_name:'Personal / Employee Loan',version:1,is_active:true}]};
    if(path.endsWith('/masters/products/1/mappings'))data={charges:[],documents:[]};
    if(path.endsWith('/workflow-configurations'))data={items:[],suggested_rules:[{name:'KFS',template_id:1,generation_stage:'SANCTION',verification_stage:'SANCTION',requirement:'MANDATORY',condition:'ALWAYS',signing_method:'DIGITAL',signers:['borrower','co_borrower'],estamp:false,per_guarantor:false,order:10},{name:'Consolidated loan document',template_id:null,generation_stage:'POST_OPS',verification_stage:'POST_OPS',requirement:'MANDATORY',condition:'ALWAYS',signing_method:'BOTH',signers:['borrower','co_borrower','guarantor','company'],estamp:true,per_guarantor:false,order:30}]};
    if(path.endsWith('/documents/templates'))data={items:[{id:1,title:'KFS',doc_code:'ABFPL/PL/LD-02',language:'EN',version:1,approval_status:'APPROVED',html_body:'<p>Fixture</p>'}]};
    if(path.endsWith('/workflow-master'))data={configuration:{stages:[]},menu_catalog:[],revision:1,can_edit:true};
    if(path.endsWith('/project-checklist'))data={items:[],can_edit:true};
    if(path.endsWith('/source-users'))data={items:[]};
    if(path.endsWith('/login')||path.endsWith('/session'))data={employee_id:1,employee_code:'ADMIN01',full_name:'Admin User',role_codes:['SUPER_ADMIN'],permissions:['*'],branches,branch_options:branches.map(id=>({id,name:'Branch '+id})),access_admin:true,policy_admin:true,can_check_approvals:true,can_edit_policy:true,can_approve_policy:true};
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

test('one Documents master editor fits three desktop widths',async({page})=>{
  await openAdmin(page);
  await page.getByRole('button',{name:'Masters'}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Documents',exact:true}).last().click();
  for(const name of ['Customer document checklist','PDF document configuration','PDF templates'])
    await expect(page.getByRole('button',{name,exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'New document'}).click();
  const editor=page.getByRole('dialog',{name:'Document details'});
  await editor.getByRole('combobox',{name:'Type',exact:true}).selectOption('POST_SANCTION');
  await expect(editor.getByRole('combobox',{name:'Category',exact:true})).toHaveValue('Agreement');
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const box=await editor.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
});

test('single Documents master exposes generated rules and template library at three desktop widths',async({page})=>{
  await openAdmin(page);
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Documents',exact:true}).last().click();
  await page.getByRole('button',{name:'Generated PDF rules'}).click();
  await expect(page.getByRole('heading',{name:'Product document configuration'})).toBeVisible();
  await expect(page.getByRole('region',{name:'Sanction document configuration',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Open template library'}).click();
  await expect(page.getByRole('button',{name:'New template'})).toBeVisible();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    for(const pane of ['Generated PDF rules','Template library','Upload requirements']){
      await page.getByRole('button',{name:pane,exact:true}).click();
      await expect(page.getByRole('button',{name:pane,exact:true})).toHaveAttribute('aria-pressed','true');
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
    }
  }
});

test('isolated MySQL Documents master loads real catalogue',async({page})=>{
  test.skip(process.env.LOS_E2E!=='1','Requires isolated MySQL');
  const login=await page.request.post('/api/login',{data:{identifier:'SUPER01',password:process.env.DEMO_EMPLOYEE_PASSWORD}});
  expect(login.status()).toBe(200);
  await page.addInitScript(data=>localStorage.setItem('employee',JSON.stringify(data)),await login.json());
  await page.goto('/');
  await page.getByRole('button',{name:'Masters'}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Documents',exact:true}).last().click();
  await expect(page.getByRole('button',{name:'New document'})).toBeVisible();
  const api=await page.request.get('/api/masters/documents');
  expect(api.status()).toBe(200);
  expect((await api.json()).items.length).toBeGreaterThan(0);
  await page.getByRole('button',{name:'Generated PDF rules'}).click();
  await expect(page.getByRole('heading',{name:'Product document configuration'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Refresh template choices'})).toBeEnabled();
  await page.getByRole('button',{name:'Open template library'}).click();
  await expect(page.getByRole('button',{name:'New template'})).toBeVisible();
});

test('reference master history and product names fit three desktop widths',async({page})=>{
  await openAdmin(page);
  await page.route('**/api/masters/banks?*',route=>route.fulfill({json:{items:[{id:1,name:'Fixture bank',ifsc_prefix:'ABCD',status:'ACTIVE'}],total:1}}));
  await page.route('**/api/masters/audit-events?*',route=>route.fulfill({json:{items:[{id:1,action:'UPDATE',actor_id:1,occurred_at:'2026-12-22',payload:{old_value:{name:'Old bank'},new_value:{name:'Fixture bank'}}}],total:1}}));
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Banks',exact:true}).click();
  await page.getByRole('button',{name:'Open',exact:true}).click();
  const drawer=page.getByRole('dialog');
  await expect(drawer.getByLabel('Effective from',{exact:true})).toHaveCount(0);
  await drawer.getByRole('button',{name:'History',exact:true}).click();
  await expect(drawer.getByText(/Old bank/)).toBeVisible();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const box=await drawer.boundingBox({timeout:5000});
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  await drawer.getByRole('button',{name:'Close drawer'}).click({timeout:5000});
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await expect(page.getByRole('searchbox',{name:'Search products'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Personal / Employee Loan',exact:true})).toBeVisible();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
});

test('administrator current product tabs stay inside three desktop viewports',async({page})=>{
  await openAdmin(page);
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Personal / Employee Loan',exact:true}).click();
  const editor=page.getByRole('dialog',{name:'Product details'});
  await expect(editor).toBeVisible();
  await expect(editor.getByLabel('Effective from')).toHaveCount(0);
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    for(const pane of ['Terms','Charges','Documents']){
      await editor.getByRole('button',{name:pane,exact:true}).click();
      const box=await editor.boundingBox();
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x+box.width).toBeLessThanOrEqual(width);
      const overflow=await editor.evaluate(node=>({width:node.clientWidth,scroll:node.scrollWidth,children:[...node.querySelectorAll("*")].filter(el=>el.getBoundingClientRect().width&&el.getBoundingClientRect().right>node.getBoundingClientRect().right).map(el=>[el.tagName,el.className,el.getBoundingClientRect().right]).slice(0,15)}));
      expect(overflow.scroll,JSON.stringify({pane,width,...overflow})).toBeLessThanOrEqual(overflow.width+1);
    }
  }
});

test('current notification and PDF template editors fit three desktop widths',async({page})=>{
  await openAdmin(page);
  await page.route('**/api/notification/templates?*',route=>route.fulfill({json:{items:[{id:1,template_code:'CASE_READY',channel:'SMS',event_name:'case.ready',language:'English',variables:['customer_name'],body:'Hello {customer_name}',status:'ACTIVE',approval_status:'APPROVED'}],total:1}}));
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Notification Templates',exact:true}).click();
  await page.getByRole('button',{name:'Open',exact:true}).click();
  const editor=page.getByRole('dialog');
  await expect(editor.getByLabel('Effective from',{exact:true})).toHaveCount(0);
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const box=await editor.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
  await editor.getByRole('button',{name:'Close drawer'}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Documents',exact:true}).last().click();
  await page.getByRole('button',{name:'New document'}).click();
  const documentEditor=page.getByRole('dialog');
  await expect(documentEditor.getByRole('button',{name:'Save changes',exact:true})).toBeVisible();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const box=await documentEditor.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    expect(await documentEditor.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBeTruthy();
  }
});

test('stamping rule editor fits the three desktop widths',async({page})=>{
  await openAdmin(page);
  await page.route('**/api/documents/stamp-duty-rules',route=>route.fulfill({json:{items:[{id:1,state_code:'ZZ',document_type:'KFS',rule_json:{calculation:'FLAT',amount:'10'},status:'ACTIVE'}]}}));
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Stamping rules',exact:true}).click();
  await page.getByRole('button',{name:'Open',exact:true}).click();
  const editor=page.getByRole('dialog',{name:'Edit stamping rule'});
  await expect(editor.getByRole('button',{name:'Save current rule'})).toBeDisabled();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const box=await editor.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    expect(await editor.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBeTruthy();
  }
});

test('admin team rename and current checklist mapping fit desktop widths',async({page})=>{
  await openAdmin(page);
  await page.route('**/api/org/allocation-masters',route=>route.fulfill({json:{can_edit_team_name:true,teams:[{id:5,team_code:'CREDIT',name:'Credit team',scope_type:'GLOBAL',status:'ACTIVE'}],members:[],stage_maps:[],employees:[],branches:[]}}));
  await page.route('**/api/masters/products',route=>route.fulfill({json:{items:[{id:1,product_code:'PERSONAL_EMPLOYEE',sub_product_code:'STANDARD',product_name:'Personal / Employee Loan',version:1,is_effective:true,is_active:true,approval_status:'APPROVED'}]}}));
  await page.route('**/api/masters/documents',route=>route.fulfill({json:{items:[{id:1,name:'Aadhaar',document_type:'AADHAAR',version:1,status:'APPROVED',mandatory:true,allowed_formats:['pdf'],max_size_mb:10}]}}));
  await page.route('**/api/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD',route=>route.fulfill({json:{product_version_id:1,product_version:1,required_codes:['aadhaar'],active_items:[{document_version_id:1,mandatory:true,needs_review:false}],history:[]}}));
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Teams',exact:true}).click();
  await page.getByRole('button',{name:'Edit name',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'Edit team name'});
  await expect(dialog.getByRole('button',{name:'Save team name'})).toBeDisabled();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    const box=await dialog.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width);
    expect(await dialog.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBeTruthy();
  }
  await dialog.getByRole('button',{name:'Close drawer'}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Documents',exact:true}).last().click();
  await expect(page.getByRole('button',{name:'New document'})).toBeVisible();
  for(const width of [1366,1536,1920]){
    await page.setViewportSize({width,height:900});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth)).toBeTruthy();
  }
});

test('master drawer keeps keyboard focus and confirms discarding edits',async({page})=>{
  await openAdmin(page);
  await page.route('**/api/notification/templates?*',route=>route.fulfill({json:{items:[{id:1,template_code:'CASE_READY',channel:'SMS',event_name:'case.ready',language:'English',variables:['customer_name'],body:'Hello {customer_name}',status:'ACTIVE',approval_status:'APPROVED'}],total:1}}));
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Notification Templates',exact:true}).click();
  const opener=page.getByRole('button',{name:'Open',exact:true});
  await opener.click();
  const drawer=page.getByRole('dialog'),close=drawer.getByRole('button',{name:'Close drawer'});
  await expect(close).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(drawer.getByRole('button',{name:'Save changes'})).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(close).toBeFocused();
  await drawer.getByLabel('Change reason').fill('Unsaved fixture edit');
  page.once('dialog',dialog=>dialog.dismiss());
  await page.keyboard.press('Escape');
  await expect(drawer).toBeVisible();
  page.once('dialog',dialog=>dialog.accept());
  await drawer.getByRole('button',{name:'Close',exact:true}).click();
  await expect(drawer).toHaveCount(0);
  await expect(opener).toBeFocused();
});

test('bespoke document editor retains focus across a blocking error and fits a narrow viewport',async({page})=>{
  await openAdmin(page);
  await page.route(/\/api\/masters\/documents(?:\?.*)?$/,async route=>{
    if(route.request().method()==='POST')return route.fulfill({status:500,headers:{'X-Request-ID':'fixture-doc-error'},json:{detail:'Fixture save error'}});
    return route.fulfill({json:{items:[]}});
  });
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Products',exact:true}).click();
  await page.getByRole('button',{name:'Documents',exact:true}).last().click();
  const opener=page.getByRole('button',{name:'New document'});
  await opener.click();
  const editor=page.getByRole('dialog',{name:'Document details'});
  const close=editor.getByRole('button',{name:'Close',exact:true});
  await expect(close).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  const save=editor.getByRole('button',{name:'Save changes'});
  await expect(save).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(close).toBeFocused();
  await editor.getByRole('checkbox',{name:'Applicant',exact:true}).uncheck();
  await expect(save).toBeDisabled();
  await expect(save).toHaveAccessibleDescription('Select at least one applicable party.');
  await editor.getByRole('checkbox',{name:'Applicant',exact:true}).check();
  await editor.getByLabel('Document name').fill('Fixture document');
  await save.click();
  const error=page.getByRole('alertdialog');
  await expect(error).toContainText('fixture-doc-error');
  await page.keyboard.press('Escape');
  await expect(error).toHaveCount(0);
  await expect(editor).toBeVisible();
  await expect(editor.getByLabel('Document name')).toHaveValue('Fixture document');
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080],[390,844]]){
    await page.setViewportSize({width,height});
    const box=await editor.boundingBox();
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.x+box.width).toBeLessThanOrEqual(width+1);
    expect(box.y+box.height).toBeLessThanOrEqual(height+1);
    expect(await editor.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBeTruthy();
  }
  // Error feedback stays available until dismissed; inspect the underlying editor
  // after explicitly clearing the overlaid notices.
  const notices=page.locator('.feedback-item').getByRole('button',{name:'Dismiss message'});
  while(await notices.count())await notices.first().click();
  await expect(close).toBeVisible();
  await page.screenshot({path:test.info().outputPath('document-editor-narrow.png')});
  await page.setViewportSize({width:1366,height:768});
  page.once('dialog',dialog=>dialog.dismiss());
  await page.keyboard.press('Escape');
  await expect(editor).toBeVisible();
  await expect(editor.getByLabel('Document name')).toHaveValue('Fixture document');
  page.once('dialog',dialog=>dialog.accept());
  await page.keyboard.press('Escape');
  await expect(editor).toHaveCount(0);
  await expect(opener).toBeFocused();
});

test('loan format and workflow drafts are protected during shell navigation',async({page})=>{
  await openAdmin(page);
  const fixture={configuration:{products:{PERSONAL_EMPLOYEE:{credit_workspace:{loan_number_format:'AF{YY}{SEQ:05d}',enabled:true}}},stages:[{code:'Pre-Ops',label:'Pre-Ops',sort_order:1,menus:[],sub_stages:['KYC Verification'],entry_substage:'KYC Verification'}]},menu_catalog:[],revision:1,can_edit:true};
  let releaseWrite,writeStarted=false;
  const writeGate=new Promise(resolve=>{releaseWrite=resolve;});
  await page.route('**/api/workflow-master',async route=>{
    if(route.request().method()==='PUT'){
      writeStarted=true;
      await writeGate;
      return route.fulfill({json:{pending:{id:2,revision:2,maker_id:1}}});
    }
    return route.fulfill({json:fixture});
  });
  // Reload the fixture session so the shared workflow master reads the same data.
  await page.reload();
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Loan number formats',exact:true}).click();
  const format=page.getByLabel(/Default format/);
  await expect(format).toHaveValue('AF{YY}{SEQ:05d}');
  await format.fill('FIXTURE{YY}{SEQ:05d}');
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
  }
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(format).toHaveValue('FIXTURE{YY}{SEQ:05d}');
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByLabel('Search workspace').fill('fixture');
  await page.getByLabel('Search workspace').press('Enter');
  await expect(format).toHaveValue('FIXTURE{YY}{SEQ:05d}');
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(format).toHaveCount(0);
  await page.getByRole('button',{name:'Settings',exact:true}).first().click();
  await page.getByRole('button',{name:'Workflow master',exact:true}).click();
  const enabled=page.getByRole('checkbox',{name:'Credit workspace enabled for this product'});
  await expect(enabled).toBeChecked();
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
    if(width===1366)await page.screenshot({path:test.info().outputPath('workflow-master-1366.png')});
  }
  await enabled.uncheck();
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(enabled).not.toBeChecked();
  await enabled.check();
  // Reverting to loaded values makes navigation clean, without any dialog.
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(enabled).toHaveCount(0);
  await page.getByRole('button',{name:'Settings',exact:true}).first().click();
  await page.getByRole('button',{name:'Workflow master',exact:true}).click();
  await enabled.uncheck();
  await page.getByRole('button',{name:'Save workflow master'}).click();
  await expect.poll(()=>writeStarted).toBe(true);
  try{
    await page.getByRole('button',{name:'Dashboard',exact:true}).click();
    await expect(page.getByText('Wait for the current save or review action to finish before leaving.')).toBeVisible();
    await expect(page.getByRole('heading',{name:'Workflow master',exact:true})).toBeVisible();
  }finally{releaseWrite();}
  await expect(page.getByText('Pending approval · not active')).toBeVisible();
  // The acknowledged submission is clean even though the active revision is unchanged.
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(enabled).toHaveCount(0);
});

test('employee access and negative list retain drafts on cancelled navigation',async({page})=>{
  await openAdmin(page);
  const branchOptions=[{id:1,name:'Fixture source',branch_code:'F1'},{id:2,name:'Fixture destination',branch_code:'F2'}];
  const session={employee_id:1,employee_code:'ADMIN01',full_name:'Admin User',role_codes:['SUPER_ADMIN'],permissions:['*'],branches:[1,2],branch_options:branchOptions,access_admin:true,policy_admin:true,can_check_approvals:true,can_edit_policy:true,can_approve_policy:true};
  await page.route('**/api/session',route=>route.fulfill({json:session}));
  const staff={employees:[{id:10,full_name:'Fixture BM',employee_code:'BM-FIX',status:'active'}],roles:[{id:1,code:'BM'}],assignments:[{user_id:10,role_id:1}],audit:[]};
  const mutations=[];
  await page.route(/\/api\/branches\/\d+\/employee-(access|transfer)$/,route=>{
    if(route.request().method()!=='GET')mutations.push(route.request().method());
    return route.fulfill({json:staff});
  });
  let releaseWrite,writeStarted=false;
  const writeGate=new Promise(resolve=>{releaseWrite=resolve;});
  await page.route('**/api/integration/negative-list',async route=>{
    if(route.request().method()==='POST'){
      mutations.push('POST');writeStarted=true;await writeGate;
      return route.fulfill({json:{id:1}});
    }
    return route.fulfill({json:{items:[]}});
  });
  await page.reload();
  await page.getByRole('button',{name:'Settings',exact:true}).first().click();
  await page.getByRole('button',{name:'Employee access',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Branch staff & access'})).toBeVisible();
  await page.getByRole('button',{name:'Transfer',exact:true}).click();
  await page.getByLabel('Destination branch').selectOption('2');
  await page.getByLabel('Transfer reason').fill('Fixture transfer draft');
  await page.getByRole('combobox',{name:'Employee',exact:true}).selectOption('10');
  await page.getByRole('combobox',{name:'Role',exact:true}).selectOption('1');
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
    if(width===1366)await page.screenshot({path:test.info().outputPath('employee-access-1366.png')});
  }
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByLabel('Staff branch').selectOption('2');
  await expect(page.getByLabel('Staff branch')).toHaveValue('1');
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(page.getByLabel('Transfer reason')).toHaveValue('Fixture transfer draft');
  await expect(page.getByRole('combobox',{name:'Employee',exact:true})).toHaveValue('10');
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(page.getByLabel('Transfer reason')).toHaveCount(0);
  expect(mutations).toEqual([]);
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Negative list',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Negative list',exact:true})).toBeVisible();
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080],[390,844]]){
    await page.setViewportSize({width,height});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
    if(width===1366)await page.screenshot({path:test.info().outputPath('screening-master-1366.png')});
  }
  await page.setViewportSize({width:1366,height:768});
  await page.getByLabel('Value',{exact:true}).fill('FIXTURE0000');
  await page.getByLabel('Reason',{exact:true}).fill('Fixture screening draft');
  page.once('dialog',dialog=>dialog.dismiss());
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(page.getByLabel('Value',{exact:true})).toHaveValue('FIXTURE0000');
  await page.getByRole('button',{name:'Add entry'}).click();
  await expect.poll(()=>writeStarted).toBe(true);
  try{
    await page.getByRole('button',{name:'Dashboard',exact:true}).click();
    await expect(page.getByText('Wait for the current save or review action to finish before leaving.')).toBeVisible();
    await expect(page.getByLabel('Value',{exact:true})).toBeDisabled();
  }finally{releaseWrite();}
  await expect(page.getByLabel('Value',{exact:true})).toHaveValue('');
  await expect(page.getByRole('button',{name:'Add entry'})).toBeEnabled();
  await page.getByRole('button',{name:'Dashboard',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Negative list',exact:true})).toHaveCount(0);
  expect(mutations).toEqual(['POST']);
});

test('long Masters menu works by pointer and rail keyboard at three desktop sizes',async({page})=>{
  await openAdmin(page);
  const nav=page.getByRole('navigation',{name:'Main navigation'});
  const masters=nav.getByRole('button',{name:'Masters',exact:true});
  const negative=nav.getByRole('button',{name:'Negative list',exact:true});
  const dashboard=nav.getByRole('button',{name:'Dashboard',exact:true});
  for(const [width,height] of [[1366,768],[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    await dashboard.click();
    await masters.click();
    await negative.scrollIntoViewIfNeeded();
    await expect(negative).toBeInViewport();
    await negative.click();
    await expect(page.getByRole('heading',{name:'Negative list',exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
    await nav.getByRole('button',{name:'Collapse navigation'}).click();
    await masters.press('ArrowRight');
    const flyout=nav.getByRole('group',{name:'Masters options'});
    await expect(flyout).toBeVisible();
    const bounds=await flyout.boundingBox();
    expect(bounds.y).toBeGreaterThanOrEqual(0);
    expect(bounds.y+bounds.height).toBeLessThanOrEqual(height+1);
    const first=flyout.getByRole('button',{name:'Branches',exact:true});
    await expect(first).toBeFocused();
    await first.press('ArrowDown');
    const second=flyout.getByRole('button',{name:'Employees',exact:true});
    await expect(second).toBeFocused();
    await second.press('ArrowLeft');
    await expect(flyout).toHaveCount(0);
    await expect(masters).toBeFocused();
    await masters.press('ArrowRight');
    await expect(first).toBeFocused();
    if(width===1366)await page.screenshot({path:test.info().outputPath('masters-rail-1366.png')});
    await first.press('Escape');
    await expect(flyout).toHaveCount(0);
    await expect(masters).toBeFocused();
    await dashboard.click();
    await masters.click();
    const railNegative=flyout.getByRole('button',{name:'Negative list',exact:true});
    await railNegative.scrollIntoViewIfNeeded();
    await expect(railNegative).toBeInViewport();
    await railNegative.click();
    await expect(page.getByRole('heading',{name:'Negative list',exact:true})).toBeVisible();
    await nav.getByRole('button',{name:'Expand navigation'}).click();
  }
});

test('mobile navigation is modal, preserves drafts and restores desktop rail on resize',async({page})=>{
  await openAdmin(page);
  const main=page.locator('main.workspace');
  const desktopNav=page.getByRole('navigation',{name:'Main navigation'});
  await desktopNav.getByRole('button',{name:'Collapse navigation'}).click();
  for(const [width,height] of [[390,844],[680,900]]){
    await page.setViewportSize({width,height});
    const opener=page.getByRole('button',{name:'Open navigation'});
    await expect(opener).toBeVisible();
    await expect(desktopNav).toHaveCount(0);
    const workspace=await main.boundingBox();
    expect(workspace.x).toBeLessThanOrEqual(1);
    expect(workspace.width).toBeGreaterThanOrEqual(width-2);
    await opener.click();
    const dialog=page.getByRole('dialog',{name:'Navigation'});
    const nav=dialog.getByRole('navigation',{name:'Main navigation'});
    const close=nav.getByRole('button',{name:'Close navigation'});
    await expect(dialog).toBeVisible();
    await expect.poll(async()=>Math.abs((await dialog.boundingBox()).x)).toBeLessThanOrEqual(1);
    await expect(close).toBeFocused();
    await expect(main).toHaveAttribute('inert','');
    await expect(page.locator('header.app-ribbon')).toHaveAttribute('inert','');
    await close.press('Shift+Tab');
    expect(await dialog.evaluate(el=>el.contains(document.activeElement))).toBeTruthy();
    await page.keyboard.press('Tab');
    await expect(close).toBeFocused();
    await nav.getByRole('button',{name:'Masters',exact:true}).click();
    await expect(nav.getByRole('button',{name:'Masters',exact:true}).locator('.accordion-main-label')).toBeVisible();
    const negative=nav.getByRole('button',{name:'Negative list',exact:true});
    await negative.scrollIntoViewIfNeeded();
    await expect(negative).toBeInViewport();
    const bounds=await dialog.boundingBox();
    expect(bounds.y+bounds.height).toBeLessThanOrEqual(height+1);
    await negative.click({timeout:5000});
    await expect(dialog).toHaveCount(0);
    await expect(opener).toBeFocused();
    await expect(page.getByRole('heading',{name:'Negative list',exact:true})).toBeVisible();
    await page.getByLabel('Reason',{exact:true}).fill('Synthetic mobile draft');
    await opener.click();
    // Cancelling a navigation confirmation keeps the modal and form.
    page.once('dialog',d=>d.dismiss());
    await nav.getByRole('button',{name:'Dashboard',exact:true}).click();
    await expect(dialog).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(opener).toBeFocused();
    await expect(page.getByLabel('Reason',{exact:true})).toHaveValue('Synthetic mobile draft');
    await opener.click();
    page.once('dialog',d=>d.accept());
    await nav.getByRole('button',{name:'Dashboard',exact:true}).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByLabel('Reason',{exact:true})).toHaveCount(0);
    await opener.click();
    await expect.poll(async()=>Math.abs((await dialog.boundingBox()).x)).toBeLessThanOrEqual(1);
    if(width===390)await page.screenshot({path:test.info().outputPath('mobile-navigation-390.png')});
    await page.locator('.drawer-backdrop').click({position:{x:width-8,y:50}});
    await expect(dialog).toHaveCount(0);
    await expect(opener).toBeFocused();
  }
  await page.getByRole('button',{name:'Open navigation'}).click();
  await page.setViewportSize({width:1366,height:768});
  await expect(page.getByRole('dialog',{name:'Navigation'})).toHaveCount(0);
  await expect(desktopNav.getByRole('button',{name:'Expand navigation'})).toBeVisible();
  await expect(main).not.toHaveAttribute('inert','');
  for(const [width,height] of [[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    await expect(desktopNav.getByRole('button',{name:'Expand navigation'})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1)).toBeTruthy();
  }
  await page.setViewportSize({width:390,height:844});
  await expect(page.getByRole('button',{name:'Open navigation'})).toBeVisible();
  await expect(desktopNav).toHaveCount(0);
});

test('mobile workspace tools preserve drafts and support scoped search and branch changes',async({page})=>{
  const writes=[];
  page.on('request',request=>{if(request.url().includes('/api/')&&['POST','PUT','PATCH','DELETE'].includes(request.method()))writes.push(request.url());});
  await openAdmin(page,[1,2]);
  await page.getByRole('button',{name:'Masters',exact:true}).click();
  await page.getByRole('button',{name:'Negative list',exact:true}).click();
  await page.getByLabel('Reason',{exact:true}).fill('Synthetic tools draft');
  for(const [width,height] of [[390,844],[680,900]]){
    await page.setViewportSize({width,height});
    const opener=page.getByRole('button',{name:'Open workspace tools'});
    await expect(opener).toBeVisible();
    await opener.click();
    const modal=page.getByRole('dialog',{name:'Workspace tools'});
    const input=modal.getByLabel('Search workspace');
    await expect(input).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(modal.getByRole('button',{name:'Close',exact:true})).toBeFocused();
    await page.keyboard.press('Shift+Tab');
    await expect(modal.getByLabel('Branch',{exact:true})).toBeFocused();
    await expect(page.locator('main.workspace')).toHaveAttribute('inert','');
    const bounds=await modal.boundingBox();
    expect(bounds.x).toBeGreaterThanOrEqual(0);
    expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);
    expect(bounds.y+bounds.height).toBeLessThanOrEqual(height);
    await input.fill('Synthetic application');
    page.once('dialog',d=>d.dismiss());
    await input.press('Enter');
    await expect(modal).toBeVisible();
    await expect(input).toHaveValue('Synthetic application');
    const branch=modal.getByLabel('Branch',{exact:true});
    page.once('dialog',d=>d.dismiss());
    await branch.selectOption('2');
    await expect(branch).toHaveValue('1');
    await expect(modal).toBeVisible();
    if(width===390)await page.screenshot({path:test.info().outputPath('mobile-workspace-tools.png')});
    await page.keyboard.press('Escape');
    await expect(opener).toBeFocused();
    await expect(page.locator('.profile-menu summary')).toHaveAccessibleName('Employee profile: Admin User');
    await expect(page.getByLabel('Reason',{exact:true})).toHaveValue('Synthetic tools draft');
  }
  const opener=page.getByRole('button',{name:'Open workspace tools'});
  await opener.click();
  const modal=page.getByRole('dialog',{name:'Workspace tools'});
  page.once('dialog',d=>d.accept());
  await modal.getByRole('button',{name:'Search',exact:true}).click();
  await expect(modal).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Application register',level:1})).toBeVisible();
  await expect(page.getByLabel('Search applications',{exact:true})).toHaveValue('Synthetic application');
  await opener.click();
  await modal.getByLabel('Branch',{exact:true}).selectOption('2');
  await expect(modal).toHaveCount(0);
  await expect.poll(()=>new URL(page.url()).searchParams.get('branch')).toBe('2');
  await opener.click();
  await page.setViewportSize({width:1366,height:768});
  await expect(modal).toHaveCount(0);
  await expect(page.getByLabel('Search workspace',{exact:true})).toBeFocused();
  await expect(page.locator('header.app-ribbon').getByLabel('Branch',{exact:true})).toHaveValue('2');
  for(const [width,height] of [[1536,864],[1920,1080]]){
    await page.setViewportSize({width,height});
    await expect(page.getByLabel('Search workspace',{exact:true})).toBeVisible();
    await expect(opener).toHaveCount(0);
  }
  expect(writes).toEqual([]);
});

test('employee directory is list-first and create/edit use compact accessible dialogs',async({page})=>{
  const staff=[{id:11,emp_code:'DEMO-BM',name:'Demo Manager',email:'manager@example.test',mobile:'9000000000',role:'BM',branch_id:1,branch_name:'Demo Branch',status:'active',joining_date:'2025-01-01'}];
  const branches=[{id:1,name:'Demo Branch',branch_code:'DEMO',is_effective:true}];
  const roles=[{id:1,code:'SM',display_name:'Sales Manager',status:'active'},{id:2,code:'BM',display_name:'Branch Manager',status:'active'}];
  let saved=[];
  await openAdmin(page);
  await page.route('**/api/org/branches?*',route=>route.fulfill({json:{items:branches}}));
  await page.route('**/api/org/roles',route=>route.fulfill({json:{items:roles}}));
  await page.route('**/api/org/employees',async route=>{
    if(route.request().method()==='POST'){
      const body=route.request().postDataJSON();saved.push(body);staff.push({...body,id:12,branch_name:'Demo Branch'});return route.fulfill({json:{id:12}});
    }
    return route.fulfill({json:{items:staff}});
  });
  await page.route('**/api/org/employees/12',async route=>{const body=route.request().postDataJSON();saved.push(body);Object.assign(staff[1],body);await route.fulfill({json:{id:12}});});
  await page.getByRole('button',{name:'Masters'}).click();
  await page.getByRole('button',{name:'Employees',exact:true}).first().click();
  const create=page.getByRole('button',{name:'Create employee',exact:true});
  await expect(page.getByText('1 staff assignments')).toBeVisible();
  await expect(page.getByLabel('Initial password',{exact:false})).toHaveCount(0);
  await expect(page.getByRole('table')).toBeVisible();
  for(const [width,height] of [[1366,768],[1920,1080],[1015,650],[390,844]]){
    await page.setViewportSize({width,height});
    await expect.poll(()=>page.getByRole('table').evaluate(el=>{const r=el.getBoundingClientRect();return r.top<innerHeight*0.7&&document.documentElement.scrollWidth<=innerWidth+1;})).toBe(true);
    await create.click();
    const dialog=page.getByRole('dialog',{name:'Create employee'});
    await expect(dialog.getByLabel('Employee code')).toBeFocused();
    await expect(dialog.getByLabel('Email',{exact:true})).toHaveValue('');
    await expect(dialog.getByLabel('Initial password',{exact:false})).toHaveAttribute('autocomplete','new-password');
    expect(await dialog.evaluate(el=>{const r=el.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight&&el.scrollWidth<=el.clientWidth+1;})).toBe(true);
    await page.screenshot({path:test.info().outputPath('employee-create-'+width+'.png')});
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(create).toBeFocused();
  }
  await page.setViewportSize({width:1366,height:768});
  await create.click();
  const dialog=page.getByRole('dialog',{name:'Create employee'});
  await dialog.getByLabel('Employee code').fill('demo-sm');
  await dialog.getByLabel('Full name').fill('Demo Employee');
  await dialog.getByLabel('Mobile').fill('9000000001');
  await dialog.getByLabel('Email',{exact:true}).fill('employee@example.test');
  await dialog.getByLabel('Employee branch').selectOption('1');
  await dialog.getByLabel('Reporting manager').selectOption('DEMO-BM');
  await dialog.getByLabel('Joining date').fill('2025-01-01');
  await dialog.getByLabel('Initial password',{exact:false}).fill('Synthetic-test-12!');
  await dialog.getByRole('button',{name:'Save employee'}).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText('2 staff assignments')).toBeVisible();
  expect(saved[0]).toMatchObject({emp_code:'DEMO-SM',branch_id:1,reporting_to:'DEMO-BM',role:'SM'});
  await page.getByRole('row').filter({hasText:'Demo Employee'}).getByRole('button',{name:'Edit',exact:true}).click();
  const edit=page.getByRole('dialog',{name:'Edit employee'});
  await expect(edit.getByLabel('Full name')).toHaveValue('Demo Employee');
  await expect(edit.getByRole('combobox',{name:'Role',exact:true})).toBeDisabled();
  await expect(edit.getByRole('combobox',{name:'Employee branch'})).toBeDisabled();
  await expect(edit.getByLabel('New password',{exact:false})).toHaveValue('');
  await edit.getByLabel('Full name').fill('Updated Demo Employee');
  await edit.getByRole('button',{name:'Save employee'}).click();
  await expect(edit).toHaveCount(0);
  await expect(page.getByText('Updated Demo Employee')).toBeVisible();
  expect(saved[1]).toMatchObject({id:12,name:'Updated Demo Employee',password:null});
});
