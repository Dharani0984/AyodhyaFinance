import {test,expect} from '@playwright/test';

test('organisation branch staff, approved transfer and allocation filters use real MySQL', async ({page,request,browser})=>{
  test.skip(process.env.LOS_E2E!=='1','Requires isolated MySQL');
  test.setTimeout(120000);
  const password=process.env.DEMO_EMPLOYEE_PASSWORD;
  const login=async(api,identifier)=>api.post('/api/login',{data:{identifier,password}});
  const admin=await login(request,'SUPER01');
  expect(admin.ok()).toBeTruthy();
  const branches=(await admin.json()).branch_options;
  const hyd=branches.find(b=>b.name==='Hyderabad');
  const source=branches.find(b=>b.id!==hyd.id);
  const other=branches.find(b=>b.id!==hyd.id&&b.id!==source.id);
  expect(hyd&&source&&other).toBeTruthy();
  const roles=(await (await request.get('/api/org/roles')).json()).items;
  const bm=roles.find(r=>r.code==='BM');
  const create=async(code,role,branch,mobile)=>{
    const payload={emp_code:code,name:code+' Test',mobile,email:code.toLowerCase()+'@seed.invalid',role,branch_id:branch,status:'active',joining_date:'2020-01-01',password};
    const response=await request.post('/api/org/employees',{data:payload});
    expect(response.status(),await response.text()).toBe(201);
    const data=await response.json();
    expect(data.password_hash).toBeUndefined();
    return {payload,id:data.id};
  };
  const checker=await create('ORGTESTCHECKER','ADMIN',source.id,'9090000571');
  const employee=await create('ORGTESTBM','BM',source.id,'9090000572');
  const checkerContext=await browser.newContext();
  const check=checkerContext.request;
  try{
    expect((await login(check,checker.payload.emp_code)).ok()).toBeTruthy();
    const grant=await request.post('/api/branches/'+other.id+'/employee-access',{data:{employee_id:employee.id,role_id:bm.id,grant:true}});
    expect(grant.ok(),await grant.text()).toBeTruthy();
    const grantId=(await grant.json()).id;
    const decide=(api,id)=>api.post('/api/audit/pending-changes/'+id+'/decision',{data:{approved:true,reason:'Test approved'}});
    expect((await decide(request,grantId)).status()).toBe(409);
    expect((await decide(check,grantId)).ok()).toBeTruthy();
    // Editing a persisted allocation member carries SQL DATE/DATETIME fields
    // in the old snapshot; it must queue rather than fail JSON serialization.
    const mastersUrl='/api/org/allocation-masters';
    const masters=async()=>{const response=await request.get(mastersUrl);expect(response.ok(),await response.text()).toBeTruthy();return response.json();};
    const member=(await masters()).members.find(x=>x.employee_code==='PREOPS002');
    expect(member).toBeTruthy();
    const memberPayload=Object.fromEntries(['id','team_id','user_id','level','scope_type','scope_id','capacity_cap','availability','effective_from','effective_to','leave_from','leave_to','status'].map(k=>[k,member[k]]));
    const memberEdit=await request.post(mastersUrl+'/team_member',{data:{...memberPayload,capacity_cap:member.capacity_cap+1}});
    expect(memberEdit.ok(),await memberEdit.text()).toBeTruthy();
    const memberChange=await memberEdit.json();
    expect(memberChange.old_value.effective_from).toBe(member.effective_from);
    expect((await masters()).members.find(x=>x.id===member.id).capacity_cap).toBe(member.capacity_cap);
    expect((await decide(request,memberChange.id)).status()).toBe(409);
    const memberApproved=await decide(check,memberChange.id);
    expect(memberApproved.ok(),await memberApproved.text()).toBeTruthy();
    expect((await masters()).members.find(x=>x.id===member.id).capacity_cap).toBe(member.capacity_cap+1);

    // Branch-aware team routing and multi-branch membership approval.
    const preops=roles.find(r=>r.code==='PREOPS');
    const multi=await create('ORGTESTMULTI','PREOPS',source.id,'9090000573');
    for(const branch of [hyd,other]){
      const grant=await request.post('/api/branches/'+branch.id+'/employee-access',{data:{employee_id:multi.id,role_id:preops.id,grant:true}});
      expect(grant.ok(),await grant.text()).toBeTruthy();
      expect((await decide(check,(await grant.json()).id)).ok()).toBeTruthy();
    }
    const approveMaster=async(resource,data)=>{
      const response=await request.post(mastersUrl+'/'+resource,{data});
      expect(response.ok(),await response.text()).toBeTruthy();
      const pending=await response.json();
      expect((await decide(request,pending.id)).status()).toBe(409);
      const approved=await decide(check,pending.id);
      expect(approved.ok(),await approved.text()).toBeTruthy();
      return pending;
    };
    const effective=member.effective_from;
    await approveMaster('team',{team_code:'MULTI_SCOPE_TEST',name:'Cross branch practice team',scope_type:'GLOBAL',effective_from:effective,status:'ACTIVE'});
    const sharedTeam=(await masters()).teams.find(t=>t.team_code==='MULTI_SCOPE_TEST');
    expect(sharedTeam).toBeTruthy();
    const bulkMember={team_id:sharedTeam.id,user_id:multi.id,level:'Pre-Ops A',capacity_cap:20,availability:'ACTIVE',scope_type:'BRANCH',branch_ids:[hyd.id,other.id],effective_from:effective,status:'ACTIVE'};
    const pendingMulti=await request.post(mastersUrl+'/team_member',{data:bulkMember});
    expect(pendingMulti.ok(),await pendingMulti.text()).toBeTruthy();
    const multiId=(await pendingMulti.json()).id;
    expect((await masters()).members.filter(m=>m.team_id===sharedTeam.id)).toHaveLength(0);
    expect((await decide(request,multiId)).status()).toBe(409);
    const multiApproval=await decide(check,multiId);
    expect(multiApproval.ok(),await multiApproval.text()).toBeTruthy();
    expect((await masters()).members.filter(m=>m.team_id===sharedTeam.id).map(m=>m.scope_id).sort()).toEqual([hyd.id,other.id].sort());
    await approveMaster('stage_map',{stage_code:'Pre-Ops',team_id:sharedTeam.id,weight:1,tat_hours:24,auto_assign:true,conflict_rules:{eligible_levels:['Pre-Ops A']},effective_from:effective,status:'ACTIVE'});
    for(const branch of [hyd,other]){
      const response=await request.get('/api/los/allocation/queue?branch_id='+branch.id);
      expect(response.ok(),await response.text()).toBeTruthy();
      const queue=await response.json();
      expect(queue.teams.some(t=>t.id===sharedTeam.id)).toBeTruthy();
      expect(queue.workload.filter(m=>m.user_id===multi.id)).toHaveLength(1);
      expect(queue.workload.every(m=>queue.teams.some(t=>t.id===m.team_id))).toBeTruthy();
    }
    const noCoverage=await request.get('/api/los/allocation/queue?branch_id='+source.id);
    expect(noCoverage.ok(),await noCoverage.text()).toBeTruthy();
    expect((await noCoverage.json()).workload.some(m=>m.user_id===multi.id)).toBeFalsy();
    // Duplicate approved branch coverage cannot be inserted.
    const repeated=await request.post(mastersUrl+'/team_member',{data:bulkMember});
    expect(repeated.ok()).toBeTruthy();
    expect((await decide(check,(await repeated.json()).id)).status()).toBe(409);
    expect((await masters()).members.filter(m=>m.team_id===sharedTeam.id)).toHaveLength(2);

    const updated=await request.put('/api/org/employees/'+employee.id,{data:{...employee.payload,name:'Transfer Practice BM',password:null}});
    expect(updated.ok(),await updated.text()).toBeTruthy();
    // Direct profile updates cannot change branch roles.
    expect((await request.put('/api/org/employees/'+employee.id,{data:{...employee.payload,branch_id:hyd.id,password:null}})).status()).toBe(409);
    await page.goto('/');
    await page.getByLabel('Mobile number, email or employee code').fill('SUPER01');
    await page.getByLabel('Password',{exact:true}).fill(password);
    await page.getByRole('button',{name:'Sign in'}).click();
    await expect(page.getByRole('navigation',{name:'Main navigation'})).toBeVisible();
    // Directory and transfer routes operate on real identity data.
    const response=await page.request.get('/api/org/employees?branch_id='+source.id);
    expect(response.ok(),await response.text()).toBeTruthy();
    expect((await response.json()).items.find(x=>x.id===employee.id).access_reason).toBeNull();
    await page.getByRole('button',{name:'Masters',exact:true}).click();
    await page.getByRole('button',{name:'Employees',exact:true}).first().click();
    await expect(page.getByRole('heading',{name:'Organization masters'})).toBeVisible();
    await page.getByLabel('Filter staff by branch').selectOption(String(source.id));
    await page.getByPlaceholder('Name, employee code or role').fill('ORGTESTBM');
    await expect(page.getByRole('row').filter({hasText:'Transfer Practice BM'})).toHaveCount(1);
    await page.getByLabel('Employee branch').selectOption(String(hyd.id));
    await expect(page.getByLabel('Reporting manager')).toContainText('DEMO_BM_HYD');
    await page.getByRole('button',{name:'Teams',exact:true}).last().click();
    await expect(page.getByLabel('Branch',{exact:true}).last()).toContainText('Hyderabad');
    await page.getByRole('button',{name:'Settings',exact:true}).first().click();
    await page.getByRole('button',{name:'Employee access',exact:true}).click();
    await page.getByLabel('Staff branch').selectOption(String(source.id));
    const row=page.getByRole('row').filter({hasText:'Transfer Practice BM'});
    await expect(row).toBeVisible();
    await row.getByRole('button',{name:'Transfer',exact:true}).click();
    await page.getByLabel('Destination branch').selectOption(String(hyd.id));
    await page.getByLabel('Transfer reason').fill('Move to Hyderabad');
    const pending=page.waitForResponse(r=>r.url().endsWith('/employee-transfer')&&r.request().method()==='POST');
    await page.getByRole('button',{name:'Submit transfer for approval'}).click();
    const transfer=await pending;
    expect(transfer.ok(),await transfer.text()).toBeTruthy();
    const transferId=(await transfer.json()).id;
    const before=(await (await request.get('/api/branches/'+source.id+'/employee-access')).json()).assignments;
    expect(before.some(a=>a.user_id===employee.id)).toBeTruthy();
    expect((await decide(request,transferId)).status()).toBe(409);
    const approved=await decide(check,transferId);
    expect(approved.ok(),await approved.text()).toBeTruthy();
    const after=await login(check,employee.payload.emp_code);
    expect(after.ok()).toBeTruthy();
    const current=await after.json();
    expect(current.branches.sort()).toEqual([hyd.id,other.id].sort());
    expect(current.branch_options.some(b=>b.name==='Hyderabad')).toBeTruthy();
    // No cross-branch privilege leak after transfer.
    expect((await check.get('/api/branches/'+source.id+'/cases')).status()).toBe(403);
    await page.getByRole('button',{name:'Allocation',exact:true}).click();
    await expect(page.getByRole('combobox',{name:'Branch',exact:true}).last()).toContainText('Hyderabad');
    await page.getByRole('tab',{name:'All',exact:true}).click();
    await expect(page.getByRole('tab',{name:'Overdue',exact:true})).toBeVisible();
    await page.screenshot({path:test.info().outputPath('allocation.png')});
  }finally{await checkerContext.close();}
});
