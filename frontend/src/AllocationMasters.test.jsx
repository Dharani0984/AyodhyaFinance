import React from 'react';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,expect,it,vi} from 'vitest';
import AllocationMasters from './AllocationMasters.jsx';
afterEach(cleanup);

it('submits multiple branches across regions as one approval request', async()=>{
 const data={teams:[{id:5,team_code:'PREOPS',name:'Pre-Ops',scope_type:'GLOBAL',status:'ACTIVE'}],members:[],stage_maps:[],
   employees:[{id:8,full_name:'Pre-Ops Employee',employee_code:'OPS8'}],branches:[
     {id:1,name:'Hyderabad',branch_code:'HYD',region:'Telangana',is_effective:true},
     {id:2,name:'Nellore',branch_code:'NEL',region:'Andhra Pradesh',is_effective:true},
     {id:3,name:'Inactive',branch_code:'OLD',region:'Andhra Pradesh',is_effective:false}]};
 const request=vi.fn((path)=>Promise.resolve(path.endsWith('/team_member')?{id:12}:data));
 render(<AllocationMasters request={request}/>);
 fireEvent.click(await screen.findByRole('button',{name:'Team members'}));
 fireEvent.change(screen.getByLabelText('Team',{exact:true}),{target:{value:'5'}});
 fireEvent.change(screen.getByLabelText('Employee',{exact:true}),{target:{value:'8'}});
 fireEvent.change(screen.getByLabelText('Level',{exact:true}),{target:{value:'Pre-Ops A'}});
 fireEvent.click(screen.getByRole('checkbox',{name:/Hyderabad/}));
 fireEvent.click(screen.getByRole('checkbox',{name:/Nellore/}));
 expect(screen.queryByRole('checkbox',{name:/Inactive/})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Submit for approval'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/org/allocation-masters/team_member',expect.objectContaining({team_id:5,user_id:8,branch_ids:[1,2]}),'POST'));
 expect((await screen.findByRole('status')).textContent).toContain('request 12');
});

it('shows approved branch access separately from membership and submits an explicit role extension', async()=>{
 const data={can_grant_branch_role:true,teams:[{id:5,team_code:'CREDIT_HYD',name:'Hyderabad Credit',scope_type:'BRANCH',scope_id:5,status:'ACTIVE'}],
   members:[{id:19,team_id:5,user_id:8,level:'Analyst',scope_type:'BRANCH',scope_id:5,capacity_cap:20,availability:'ACTIVE',status:'ACTIVE',effective_from:'2026-01-01',full_name:'Dheeraj',employee_code:'CR8',branch_roles:[]}],stage_maps:[],
   employees:[{id:8,full_name:'Dheeraj',employee_code:'CR8',branch_roles:[{branch_id:2,role_id:9,role_code:'CREDIT_ANALYST'}]}],
   branches:[{id:5,name:'Hyderabad',branch_code:'HYD',is_effective:true},{id:2,name:'Rajamandri',branch_code:'RJM',is_effective:true}]};
 const request=vi.fn(path=>Promise.resolve(path.endsWith('/team_member')?{id:20}:data));
 render(<AllocationMasters request={request}/>);
 fireEvent.click(await screen.findByRole('button',{name:'Team members'}));
 expect(screen.getByText('No branch role')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Change'}));
 expect(screen.getByText(/Hyderabad: no approved branch role/)).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Branch role access with this approval'),{target:{value:'9'}});
 fireEvent.click(screen.getByRole('button',{name:'Submit for approval'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/org/allocation-masters/team_member',expect.objectContaining({id:19,scope_id:5,grant_branch_role_id:9}),'POST'));
});

it('directly saves the team display name without changing routing and opens audit history',async()=>{
 const data={can_edit_team_name:true,teams:[{id:5,team_code:'CREDIT',name:'Credit team',scope_type:'GLOBAL',status:'ACTIVE'}],members:[],stage_maps:[],employees:[],branches:[]};
 const request=vi.fn(async(path,payload,method)=>{
   if(method==='PUT'){data.teams[0]={...data.teams[0],name:payload.name};return {id:5,name:payload.name};}
   if(path.endsWith('/history'))return {items:[{id:1,actor_name:'Admin',reason:'Display correction',old_value:{name:'Credit team'},new_value:{name:'Credit operations'}}]};
   return data;
 });
 render(<AllocationMasters request={request}/>);
 fireEvent.click(await screen.findByRole('button',{name:'Edit name'}));
 expect(screen.getByRole('button',{name:'Save team name'}).disabled).toBe(true);
 fireEvent.change(screen.getByLabelText('Team display name'),{target:{value:'Credit operations'}});
 fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Display correction'}});
 fireEvent.click(screen.getByRole('button',{name:'Save team name'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/org/allocation-masters/team/5/name',{name:'Credit operations',expected_name:'Credit team',change_reason:'Display correction'},'PUT'));
 await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
 fireEvent.click(screen.getByRole('button',{name:'View history'}));
 expect(await screen.findByRole('dialog',{name:'Team name history'})).toBeTruthy();
 expect(screen.getByRole('button',{name:'Change access / routing'})).toBeTruthy();
});
