// @vitest-environment jsdom
import React from 'react';
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,waitFor,within} from '@testing-library/react';
import OrgMasters from './OrgMasters.jsx';
afterEach(cleanup);

it('requests a centrally scoped role through independent approval, without editing employee access',async()=>{
  const roles=[{id:1,code:'CREDIT_MANAGER',display_name:'Credit Manager',status:'active',access_scope:'BRANCH',permissions:[]},
               {id:2,code:'SM',display_name:'Sales Manager',status:'active',access_scope:'BRANCH',permissions:[]}];
  const request=vi.fn(async (path,data)=>path.includes('/access-scope')&&!path.startsWith('/audit/')?
    {id:9,old_value:{access_scope:'BRANCH'},new_value:{access_scope:data.access_scope},reason:data.reason,status:'PENDING'}:
    {items:path==='/org/roles'?roles:[],scope_change_allowed:true});
  render(<OrgMasters request={request} initialTab="Roles & permissions"/>);
  const change=await screen.findByRole('button',{name:'Change scope'});
  expect(screen.getAllByRole('button',{name:'Change scope'})).toHaveLength(1);
  fireEvent.click(change);
  const submit=screen.getByRole('button',{name:'Request scope change'});
  expect(submit.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('New access scope'),{target:{value:'ALL_BRANCHES'}});
  fireEvent.change(screen.getByLabelText('Reason for change'),{target:{value:'Central credit desk'}});
  await waitFor(()=>expect(submit.disabled).toBe(false));
  fireEvent.click(submit);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/org/roles/1/access-scope',{access_scope:'ALL_BRANCHES',reason:'Central credit desk'},'PUT'));
  expect(await screen.findByText(/Existing access is unchanged until approval/)).toBeTruthy();
});

it('shows the actual current scope and existing pending request, including a blank display-name fallback',async()=>{
  const roles=[{id:1,code:'CREDIT_MANAGER',display_name:'',status:'active',access_scope:'ALL_BRANCHES',permissions:[]}];
  const existing={id:15,old_value:{access_scope:'ALL_BRANCHES'},new_value:{access_scope:'REGION'},reason:'Regional desk only',status:'PENDING'};
  const request=vi.fn(async path=>({items:path==='/org/roles'?roles:path.startsWith('/audit/pending-changes')?[existing]:[],scope_change_allowed:true}));
  render(<OrgMasters request={request} initialTab="Roles & permissions"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Change scope'}));
  const editor=screen.getByRole('region',{name:'Role access scope'});
  expect(within(editor).getByRole('heading',{name:'Access scope · CREDIT_MANAGER'})).toBeTruthy();
  expect(within(editor).getByText('Current approved scope')).toBeTruthy();
  expect(await within(editor).findByText('Requested scope')).toBeTruthy();
  expect(within(editor).getByText('Assigned regions')).toBeTruthy();
  expect(within(editor).getByText('Regional desk only')).toBeTruthy();
  expect(within(editor).getAllByText('All active branches')).toHaveLength(2);
  expect(within(editor).queryByRole('button',{name:'Request scope change'})).toBeNull();
});

it('retains the current approved selection when opening a previously configured role',async()=>{
  const roles=[{id:2,code:'PREOPS',display_name:'Pre-Ops',status:'active',access_scope:'REGION',permissions:[]}];
  const request=vi.fn(async path=>({items:path==='/org/roles'?roles:[],scope_change_allowed:true}));
  render(<OrgMasters request={request} initialTab="Roles & permissions"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Change scope'}));
  await waitFor(()=>expect(screen.getByLabelText('New access scope').value).toBe('REGION'));
  expect(screen.getByRole('button',{name:'Request scope change'}).disabled).toBe(true);
});

it('refreshes approved scope and clears a completed pending request',async()=>{
  let approved='BRANCH';
  let pending=[{id:21,old_value:{access_scope:'BRANCH'},new_value:{access_scope:'ALL_BRANCHES'},reason:'Central operations',status:'PENDING'}];
  const request=vi.fn(async path=>({items:path==='/org/roles'?
    [{id:1,code:'CREDIT_MANAGER',display_name:'Credit Manager',status:'active',access_scope:approved,permissions:[]}]:
    path.startsWith('/audit/pending-changes')?pending:[],scope_change_allowed:true}));
  render(<OrgMasters request={request} initialTab="Roles & permissions"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Change scope'}));
  expect(await screen.findByText('Central operations')).toBeTruthy();
  approved='ALL_BRANCHES';pending=[];
  fireEvent.click(screen.getByRole('button',{name:'Refresh status'}));
  await waitFor(()=>expect(screen.getByLabelText('New access scope').value).toBe('ALL_BRANCHES'));
  expect(screen.queryByText('Central operations')).toBeNull();
  expect(screen.getByRole('button',{name:'Request scope change'}).disabled).toBe(true);
});
