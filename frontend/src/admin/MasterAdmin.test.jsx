import React from 'react';
import {fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';
import MasterAdmin from './MasterAdmin';

describe('direct reference master editing', () => {
  it('loads all records, uses relevant filters, and opens record-specific history', async () => {
    const banks=Array.from({length:201},(_,index)=>({id:index+1,name:`Bank ${index+1}`,ifsc_prefix:'ABCD',status:'ACTIVE'}));
    const request=vi.fn(async(path,payload,method)=>{
      if(path.startsWith('/masters/banks?'))return {items:path.includes('page=2')?banks.slice(200):banks.slice(0,200),total:201};
      if(path.startsWith('/masters/audit-events?'))return {items:[{id:1,action:'UPDATE',actor_id:8,occurred_at:'2026-12-22',payload:{old_value:{name:'Previous name'},new_value:{name:'Bank 201'}}}],total:1};
      if(path==='/masters/banks/201'&&method==='PUT')return {...banks[200],...payload};
      return {items:[],total:0};
    });
    render(<MasterAdmin screen="banks" request={request} session={{access_admin:true}}/>);
    await waitFor(()=>expect(request.mock.calls.some(([path])=>path.startsWith('/masters/banks?')&&path.includes('page=2'))).toBe(true));
    fireEvent.change(screen.getByRole('searchbox'),{target:{value:'Bank 201'}});
    await screen.findByText('Bank 201');
    fireEvent.click(screen.getByRole('button',{name:'Open',exact:true}));
    const dialog=screen.getByRole('dialog');
    expect(within(dialog).queryByLabelText('Effective from')).toBeNull();
    expect(within(dialog).queryByText(/Version/)).toBeNull();
    expect(request.mock.calls.some(([path])=>path.startsWith('/masters/audit-events'))).toBe(false);
    fireEvent.click(within(dialog).getByRole('button',{name:'History'}));
    expect(await within(dialog).findByText(/Previous name/)).toBeTruthy();
    expect(request.mock.calls.some(([path])=>path.includes('entity=banks')&&path.includes('entity_id=201'))).toBe(true);
    fireEvent.change(within(dialog).getByLabelText('Bank name'),{target:{value:'New bank name'}});
    fireEvent.click(within(dialog).getByRole('button',{name:'Save changes'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/masters/banks/201',expect.objectContaining({name:'New bank name'}),'PUT'));
    const payload=request.mock.calls.find(([path])=>path==='/masters/banks/201')[1];
    expect(payload).not.toHaveProperty('effective_from');
    expect(payload).not.toHaveProperty('effective_to');
  });
});

it('notification administrator saves current content and opens retained history without approval controls',async()=>{
  const row={id:8,template_code:'CASE_READY',channel:'SMS',event_name:'case.ready',language:'English',variables:['customer_name'],body:'Hello {customer_name}',status:'ACTIVE',approval_status:'APPROVED',metadata_json:{category:'case'}};
  const request=vi.fn(async(path,payload,method)=>{
    if(path.startsWith('/notification/templates?'))return {items:[row],total:1};
    if(path==='/notification/templates/history/CASE_READY')return {items:[row,{...row,id:7,body:'Old wording'}]};
    if(path==='/notification/templates/8?direct=true'&&method==='PUT')return {...row,...payload,id:9};
    return {items:[]};
  });
  render(<MasterAdmin screen="notification_templates" request={request} session={{role_codes:['SUPER_ADMIN'],access_admin:true}}/>);
  await screen.findByText('CASE_READY');
  fireEvent.click(screen.getByRole('button',{name:'Open',exact:true}));
  const dialog=screen.getByRole('dialog');
  expect(within(dialog).queryByLabelText('Effective from')).toBeNull();
  expect(within(dialog).getByLabelText('Variables · comma separated').value).toBe('customer_name');
  fireEvent.click(within(dialog).getByRole('button',{name:'History'}));
  expect(await within(dialog).findAllByText(/Old wording/)).not.toHaveLength(0);
  fireEvent.change(within(dialog).getByLabelText('Change reason'),{target:{value:'Update wording'}});
  fireEvent.click(within(dialog).getByRole('button',{name:'Save changes'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/notification/templates/8?direct=true',
    expect.objectContaining({variables:['customer_name'],metadata:{category:'case'},change_reason:'Update wording'}),'PUT'));
});
