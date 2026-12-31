// @vitest-environment jsdom
import React from 'react';
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,waitFor} from '@testing-library/react';
import OrgMasters from './OrgMasters.jsx';
afterEach(cleanup);

it('requests a centrally scoped role through independent approval, without editing employee access',async()=>{
  const roles=[{id:1,code:'CREDIT_MANAGER',display_name:'Credit Manager',status:'active',access_scope:'BRANCH',permissions:[]},
               {id:2,code:'SM',display_name:'Sales Manager',status:'active',access_scope:'BRANCH',permissions:[]}];
  const request=vi.fn(async path=>({items:path==='/org/roles'?roles:[],scope_change_allowed:true}));
  render(<OrgMasters request={request} initialTab="Roles & permissions"/>);
  const change=await screen.findByRole('button',{name:'Change scope'});
  expect(screen.getAllByRole('button',{name:'Change scope'})).toHaveLength(1);
  fireEvent.click(change);
  const submit=screen.getByRole('button',{name:'Request scope change'});
  expect(submit.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Access scope'),{target:{value:'ALL_BRANCHES'}});
  fireEvent.change(screen.getByLabelText('Reason'),{target:{value:'Central credit desk'}});
  expect(submit.disabled).toBe(false);
  fireEvent.click(submit);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/org/roles/1/access-scope',{access_scope:'ALL_BRANCHES',reason:'Central credit desk'},'PUT'));
  expect(await screen.findByText(/Existing access is unchanged until approval/)).toBeTruthy();
});
