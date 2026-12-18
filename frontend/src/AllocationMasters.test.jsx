import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import AllocationMasters from './AllocationMasters.jsx';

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
