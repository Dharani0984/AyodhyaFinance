// @vitest-environment jsdom
import React from 'react';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import DocumentFieldCapture from './DocumentFieldCapture.jsx';

afterEach(cleanup);

describe('DocumentFieldCapture',()=>{
  it('loads server values and saves against the loaded version',async()=>{
    const request=vi.fn((path,payload,method)=>method==='PUT'
      ?Promise.resolve({application_id:7,source:'credit',version:3,values:payload.values,updated_at:'2026-12-14T12:00:00'})
      :Promise.resolve({source:'credit',version:2,values:{'credit.review_reference':'CR-OLD'},fields:[
        {key:'credit.review_reference',label:'Review Reference',required:true},
      ]}));
    render(<DocumentFieldCapture request={request} applicationId={7} source="credit"/>);
    const field=await screen.findByLabelText('Review Reference');
    expect(field.value).toBe('CR-OLD');
    fireEvent.change(field,{target:{value:'CR-NEW'}});
    fireEvent.click(screen.getByRole('button',{name:'Save document details'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith(
      '/documents/applications/7/template-fields?source=credit',
      {values:{'credit.review_reference':'CR-NEW'},expected_version:2},'PUT'));
    expect(await screen.findByRole('status')).toBeTruthy();
  });

  it('keeps the value fields read-only when the workflow is no longer active',async()=>{
    const request=vi.fn().mockResolvedValue({version:1,values:{'preops.visit_date':'2026-12-14'},fields:[
      {key:'preops.visit_date',label:'Visit Date',required:true},
    ]});
    render(<DocumentFieldCapture request={request} applicationId={7} source="preops" active={false}/>);
    expect((await screen.findByLabelText('Visit Date')).disabled).toBe(true);
    expect(screen.getByRole('button',{name:'Save document details'}).disabled).toBe(true);
  });
});

it('opens Credit fields in a closable dialog while retaining read-only permissions',async()=>{
  const request=vi.fn().mockResolvedValue({version:1,values:{'credit.validity':'30'},fields:[{key:'credit.validity',label:'Sanction Validity Days',required:true}]});
  render(<DocumentFieldCapture request={request} applicationId={7} source="credit" active={false} popup/>);
  const trigger=await screen.findByRole('button',{name:'Additional document details'});
  expect(screen.queryByLabelText('Sanction Validity Days')).toBeNull();
  fireEvent.click(trigger);
  expect(screen.getByRole('dialog',{name:'Additional document details'})).toBeTruthy();
  expect(screen.getByLabelText('Sanction Validity Days').value).toBe('30');
  expect(screen.getByRole('button',{name:'Save document details'}).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Close details'}));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(request).toHaveBeenCalledTimes(1);
});
