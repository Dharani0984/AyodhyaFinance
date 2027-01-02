import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import ApplicationCaseQueries from './ApplicationCaseQueries';

it('responds inline through the assigned role and refreshes after approval',async()=>{
  const base='/branches/1/cases/CASE-9/queries';
  let row={id:8,subject:'Check evidence',query_text:'Please confirm',assigned_role:'SM',status:'OPEN',permissions:{respond:true}};
  const request=vi.fn(async (path,body)=>{
    if(path===base)return [row];
    if(path===base+'/8/respond'){
      row={...row,status:'RESPONDED',response_text:body.response_text,permissions:{clear:true}};
      return {status:'RESPONDED'};
    }
    if(path===base+'/8/clear'){
      row={...row,status:'CLEARED',permissions:{}};
      return {status:'CLEARED'};
    }
    throw new Error('Wrong request');
  });
  render(<ApplicationCaseQueries request={request} branch={1} number="CASE-9"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Respond'}));
  fireEvent.change(screen.getByLabelText('Response'),{target:{value:'Evidence confirmed'}});
  fireEvent.click(screen.getByRole('button',{name:'Save response'}));
  expect(await screen.findByText('Evidence confirmed',{exact:false})).toBeTruthy();
  fireEvent.click(await screen.findByRole('button',{name:'Clear'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith(base+'/8/clear',{},'POST'));
  expect(await screen.findByText(/SM · CLEARED/)).toBeTruthy();
});

it('keeps the existing locked intake query actions read-only inside the popup',async()=>{
  const request=vi.fn().mockResolvedValue([{id:8,subject:'Check evidence',assigned_role:'SM',status:'RESPONDED',permissions:{respond:true,clear:true,reopen:true}}]);
  render(<ApplicationCaseQueries embedded readOnly request={request} branch={1} number="CASE-LOCKED"/>);
  expect((await screen.findByText('Check evidence'))).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Raise query'})).toBeNull();
  for(const action of ['Respond','Clear','Reopen'])expect(screen.getByRole('button',{name:action,exact:true}).disabled).toBe(true);
});

it('opens the direct intake raise form with no list fetch, keeping read-only access intact',async()=>{
  const request=vi.fn().mockResolvedValue({id:4});
  const onChanged=vi.fn();
  const {rerender}=render(<ApplicationCaseQueries raiseOnly readOnly request={request} branch={1} number="CASE-9" onChanged={onChanged}/>);
  expect(screen.getByRole('button',{name:'Raise query'}).disabled).toBe(true);
  rerender(<ApplicationCaseQueries raiseOnly request={request} branch={1} number="CASE-9" onChanged={onChanged}/>);
  fireEvent.click(screen.getByRole('button',{name:'Raise query'}));
  expect(screen.queryByRole('heading',{name:'Internal queries'})).toBeNull();
  fireEvent.change(screen.getByLabelText('Subject'),{target:{value:'Confirm address'}});
  fireEvent.change(screen.getByLabelText('Query'),{target:{value:'Please verify the address'}});
  fireEvent.change(screen.getByLabelText('Due date'),{target:{value:'2030-01-02T10:30'}});
  fireEvent.submit(screen.getByLabelText('Subject').form);
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(request).toHaveBeenCalledTimes(1);
  expect(request).toHaveBeenCalledWith('/branches/1/cases/CASE-9/queries',expect.objectContaining({subject:'Confirm address',assigned_role:'SM',query_text:'Please verify the address',linked_document_id:null}),'POST');
  expect(onChanged).toHaveBeenCalledTimes(1);
});
