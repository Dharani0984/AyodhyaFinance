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
  for(const action of ['Raise query','Respond','Clear','Reopen'])expect(screen.getByRole('button',{name:action,exact:true}).disabled).toBe(true);
});
