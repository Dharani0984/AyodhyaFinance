import React from 'react';
import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {request,subscribeApiFeedback} from './apiClient';
import {FeedbackProvider} from './WorkflowUI';

const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json','X-Request-ID':'test-ref'}});
afterEach(()=>vi.unstubAllGlobals());
describe('central API feedback',()=>{
  it.each([
    ['/cases/1','PUT',{},'Save'],['/cases/1/documents','POST',new FormData(),'Upload'],
    ['/cases/1/generate','POST',{},'Document generation'],['/cases/1/esign','POST',{},'Signing'],
    ['/cases/1/assign','POST',{},'Assignment'],['/cases/1/approve','POST',{},'Approval'],
    ['/cases/1/reject','POST',{},'Rejection'],['/cases/1/send-back','POST',{},'Send back'],
    ['/cases/1/queries/2/respond','POST',{},'Query update'],
    ['/cases/1','GET',undefined,'Data refresh'],
  ])('announces %s result centrally',async(path,method,body,label)=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({status:'OK'})));
    const listener=vi.fn(),unsubscribe=subscribeApiFeedback(listener);
    try{
      await request(path,body,method);
      expect(listener).toHaveBeenCalledWith(expect.objectContaining({text:label+' completed.',type:method==='GET'?'info':'success'}));
    }finally{unsubscribe();}
  });
  it('emits safe reference and blocking modal on service failure',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({detail:{message:'secret password=abc',technical_details:{exception_summary:'OperationalError',traceback:'secret'}}},500)));
    render(<FeedbackProvider><button onClick={()=>request('/cases/1/generate',{}).catch(()=>{})}>Generate</button></FeedbackProvider>);
    fireEvent.click(screen.getByText('Generate'));
    const dialog=await screen.findByRole('alertdialog');
    expect(dialog.textContent).toContain('test-ref');
    expect(dialog.textContent).not.toContain('secret');
    fireEvent.click(screen.getByText('Close alert'));
    expect(screen.queryByRole('alertdialog')).toBeNull();
    expect(screen.getByRole('alert').textContent).toContain('test-ref');
    fireEvent.click(screen.getByLabelText('Dismiss message'));
    expect(screen.queryByRole('alert')).toBeNull();
  });
  it('keeps field-level error alongside named input and clears on editing',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(json({detail:[{loc:['body','employer_name'],msg:'Employer name is required'}]},422)));
    render(<FeedbackProvider><form><input aria-label="Employer" name="employer_name"/><button type="button" onClick={()=>request('/cases/1',{}).catch(()=>{})}>Save</button></form></FeedbackProvider>);
    const button=screen.getByText('Save');button.focus();fireEvent.click(button);
    await waitFor(()=>expect(screen.getByText('Employer name is required')).toBeTruthy());
    expect(screen.getByLabelText('Employer').getAttribute('aria-invalid')).toBe('true');
    expect(screen.queryByRole('alertdialog')).toBeNull();
    fireEvent.input(screen.getByLabelText('Employer'),{target:{value:'Test'}});
    expect(screen.queryByText('Employer name is required')).toBeNull();
  });
  it('reports a pending approval as pending and a failed business outcome as blocking',async()=>{
    const listener=vi.fn(),unsubscribe=subscribeApiFeedback(listener);
    try{
      vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(json({status:'PENDING_APPROVAL'})).mockResolvedValueOnce(json({status:'FAILED'})));
      await request('/cases/1/approve',{});
      expect(listener).toHaveBeenCalledWith(expect.objectContaining({type:'info',text:'Request submitted for approval.'}));
      const outcome=await request('/cases/1/enach/retry',{});
      expect(outcome.status).toBe('FAILED');
      expect(listener).toHaveBeenCalledWith(expect.objectContaining({type:'error',blocking:true,referenceId:'test-ref'}));
    }finally{unsubscribe();}
  });
  it('handles network and binary download results through the same client',async()=>{
    const listener=vi.fn(),unsubscribe=subscribeApiFeedback(listener);
    try{
      vi.stubGlobal('fetch',vi.fn().mockRejectedValueOnce(new Error('private')).mockResolvedValueOnce(new Response('pdf',{status:200})));
      await expect(request('/generate',{})).rejects.toThrow('Unable to reach the service');
      expect(listener).toHaveBeenCalledWith(expect.objectContaining({blocking:true,type:'error'}));
      await act(async()=>{
        const downloaded=await request('/download',undefined,'GET',{binary:true});
        expect(downloaded.size).toBe(3);
        expect(downloaded.type).toBe('text/plain;charset=utf-8');
        expect(await downloaded.text()).toBe('pdf');
      });
      expect(listener).toHaveBeenCalledWith(expect.objectContaining({text:'Download completed.',type:'success'}));
    }finally{unsubscribe();}
  });
});
