// @vitest-environment jsdom
import React from 'react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import PreOpsWorkspace from './PreOpsWorkspace.jsx';

const step='Document Scrutiny';
const detail={id:15,stage:'Pre-Ops',sub_stage:step,status:'Submitted',assignee_user_id:5,
  assignee_name:'Assigned officer',configuration:{required_documents:['PAN']},document_checklist:[{document_code:'PAN',mandatory:true}]};
const base='/branches/1';
const number='SYNTHETIC';
const session={employee_id:5,role_codes:['PREOPS']};
const props={base,number,branch:1,detail,step,session,onUpdated:vi.fn()};
const doc={id:3,stage:'Application',category:'PAN',review_status:'VERIFIED',file_name:'synthetic.pdf',mime_type:'application/pdf'};
const state={completed_steps:[step],step_state:{[step]:'Completed'},kyc_consent:{},kyc_results:{},screening:{}};
const createRequest=({ready=true,queries=[],storedState=state,error=null,document=doc,complete}={})=>vi.fn(async(url,payload)=>{
  if(url.endsWith('/complete'))return complete?complete():{stage:'Pre-Ops',step:'KYC Verification'};
  if(url.includes('/readiness?')) {
    if(error)throw Error(error);
    return {ready,items:[{rule_code:'required',label:'Mandatory document evidence',done:ready}],required:1,complete:ready?1:0};
  }
  if(url.endsWith('/preops/state'))return storedState;
  if(url.endsWith('/documents'))return [document];
  if(url.endsWith('/queries'))return queries;
  if(url.includes('template-fields'))return {fields:[]};
  if(url.includes('reason-codes'))return [];
  return {};
});
afterEach(cleanup);
describe('returned Pre-Ops step',()=>{
  it('keeps completed verification read-only but lets the assigned officer continue once',async()=>{
    let resolve;
    const complete=()=>new Promise(r=>{resolve=r;});
    const request=createRequest({complete});
    const onUpdated=vi.fn();
    render(<PreOpsWorkspace {...props} request={request} onUpdated={onUpdated}/>);
    const button=await screen.findByRole('button',{name:'Continue to KYC Verification'});
    expect(button.disabled).toBe(false);
    expect(screen.getByRole('button',{name:'Save and go to next check'}).disabled).toBe(true);
    fireEvent.click(button);
    fireEvent.click(button);
    expect(request.mock.calls.filter(([url])=>url.endsWith('/document-scrutiny/complete'))).toHaveLength(1);
    await act(async()=>resolve({stage:'Pre-Ops',step:'KYC Verification'}));
    await waitFor(()=>expect(onUpdated).toHaveBeenCalledTimes(1));
  });
  it('allows rechecking actual missing evidence despite a stored completion',async()=>{
    const request=createRequest({ready:false,document:{...doc,review_status:'PENDING'}});
    render(<PreOpsWorkspace {...props} request={request}/>);
    const choice=await screen.findByRole('button',{name:'Accept',exact:true});
    await waitFor(()=>expect(choice.disabled).toBe(false));
    expect(screen.queryByRole('button',{name:'Continue to KYC Verification'})).toBeNull();
    fireEvent.click(choice);
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next check'}));
    await waitFor(()=>expect(request.mock.calls.some(([url,data,method])=>url.endsWith('/documents/3')&&method==='PATCH'&&data.review_status==='VERIFIED')).toBe(true));
  });
  it('does not advance while an outstanding query blocks movement',async()=>{
    const request=createRequest({queries:[{id:10,status:'OPEN'}]});
    render(<PreOpsWorkspace {...props} request={request}/>);
    const button=await screen.findByRole('button',{name:'Continue to KYC Verification'});
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(request.mock.calls.some(([url])=>url.endsWith('/complete'))).toBe(false);
  });
  it.each([
    [{...detail,stage_move_open:true},session],
    [detail,{...session,employee_id:6}],
    [detail,{...session,role_codes:['CREDIT']}],
  ])('keeps normal movement blocked for an open Stage Move or an unauthorized officer',async(record,user)=>{
    render(<PreOpsWorkspace {...props} detail={record} session={user} request={createRequest()}/>);
    await waitFor(()=>expect(screen.getByText('Mandatory document evidence')).toBeTruthy());
    expect(screen.queryByRole('button',{name:'Continue to KYC Verification'})).toBeNull();
    expect(screen.getByRole('button',{name:'Save and go to next check'}).disabled).toBe(true);
  });
  it('only permits consent after the actual current step reaches KYC',async()=>{
    const request=createRequest({ready:false,storedState:{...state,completed_steps:[step,'KYC Verification'],step_state:{'KYC Verification':'Completed'}}});
    const view=render(<PreOpsWorkspace {...props} step="KYC Verification" request={request}/>);
    const consent=await screen.findByLabelText('Customer consent captured');
    await waitFor(()=>expect(screen.getAllByText(/This case is currently at Pre-Ops · Document Scrutiny/).length).toBeGreaterThan(0));
    expect(consent.disabled).toBe(true);
    view.rerender(<PreOpsWorkspace {...props} detail={{...detail,sub_stage:'KYC Verification'}} step="KYC Verification" request={request}/>);
    await waitFor(()=>expect(consent.disabled).toBe(false));
    fireEvent.click(consent);
    fireEvent.click(screen.getByRole('button',{name:'Record consent'}));
    await waitFor(()=>expect(request.mock.calls.some(([url,data])=>url.endsWith('/kyc/consent')&&data?.consented===true)).toBe(true));
  });
  it('does not enable the forward action when readiness is unavailable',async()=>{
    render(<PreOpsWorkspace {...props} request={createRequest({error:'Readiness unavailable for test'})}/>);
    await waitFor(()=>expect(screen.getAllByText(/Readiness unavailable for test/).length).toBeGreaterThan(0));
    expect(screen.queryByRole('button',{name:'Continue to KYC Verification'})).toBeNull();
  });
});
