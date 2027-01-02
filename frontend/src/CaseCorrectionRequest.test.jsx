// @vitest-environment jsdom
import React from 'react';
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import CaseCorrectionRequest from './CaseCorrectionRequest.jsx';
import {CaseQueryActions} from './CaseStepTabs.jsx';

afterEach(cleanup);

it('lets the assigned officer request a bank correction directly without opening another stage',async()=>{
  const onSubmit=vi.fn().mockResolvedValue({stage:'Pre-Ops',step:'Document Scrutiny'});
  const onSuccess=vi.fn();
  render(<CaseCorrectionRequest canRequest onSubmit={onSubmit} onSuccess={onSuccess} onClose={vi.fn()}/>);
  const submit=screen.getByRole('button',{name:'Submit correction request'});
  expect(submit.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Application data section'),{target:{value:'bank_accounts'}});
  fireEvent.change(screen.getByLabelText('Reason for requesting change'),{target:{value:' Add missing bank account '}});
  expect(submit.disabled).toBe(false);
  fireEvent.click(submit);
  await waitFor(()=>expect(onSuccess).toHaveBeenCalledWith({stage:'Pre-Ops',step:'Document Scrutiny'}));
  expect(onSubmit).toHaveBeenCalledWith({section_code:'bank_accounts',reason:'Add missing bank account'});
});

it('shows the assigned officer to other users without permitting a request',()=>{
  const onSubmit=vi.fn();
  render(<CaseCorrectionRequest canRequest={false} assignee="Sanction Officer" onSubmit={onSubmit} onSuccess={vi.fn()} onClose={vi.fn()}/>);
  expect(screen.getByText('Sanction Officer')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Submit correction request'})).toBeNull();
  expect(screen.queryByLabelText('Application data section')).toBeNull();
  expect(onSubmit).not.toHaveBeenCalled();
});

it('retains the correction draft and shows a server rejection in the popup',async()=>{
  const onSuccess=vi.fn();
  render(<CaseCorrectionRequest canRequest onSubmit={vi.fn().mockRejectedValue(new Error('The case moved to another stage. Refresh before saving.'))} onSuccess={onSuccess} onClose={vi.fn()}/>);
  fireEvent.change(screen.getByLabelText('Application data section'),{target:{value:'bank_accounts'}});
  fireEvent.change(screen.getByLabelText('Reason for requesting change'),{target:{value:'Add missing bank account'}});
  fireEvent.click(screen.getByRole('button',{name:'Submit correction request'}));
  expect(await screen.findByRole('alert')).toHaveProperty('textContent','The case moved to another stage. Refresh before saving.');
  expect(screen.getByLabelText('Application data section').value).toBe('bank_accounts');
  expect(onSuccess).not.toHaveBeenCalled();
});

it('renders the direct correction trigger independently of workflow tabs',()=>{
  render(<CaseQueryActions requestChange={<button>Request change</button>}/>);
  expect(screen.getByRole('button',{name:'Request change'})).toBeTruthy();
});

it('preselects the section-specific correction including document evidence',()=>{
  render(<CaseCorrectionRequest canRequest initialSection="customer_documents" onSubmit={vi.fn()} onSuccess={vi.fn()} onClose={vi.fn()}/>);
  expect(screen.getByLabelText('Application data section').value).toBe('customer_documents');
});

it('starts direct editing with the selected section and reason instead of submitting an immediate stage move',async()=>{
  const draft=vi.fn().mockImplementation(payload=>Promise.resolve(payload));
  const onSuccess=vi.fn();
  render(<CaseCorrectionRequest direct canRequest initialSection="bank_accounts" onSubmit={draft} onSuccess={onSuccess} onClose={vi.fn()}/>);
  fireEvent.change(screen.getByLabelText('Reason for requesting change'),{target:{value:'Add missing bank account'}});
  fireEvent.change(screen.getByLabelText('Customer OTP'),{target:{value:'123456'}});
  fireEvent.click(screen.getByRole('button',{name:'Verify OTP & continue'}));
  await waitFor(()=>expect(onSuccess).toHaveBeenCalledWith({section_code:'bank_accounts',reason:'Add missing bank account',customer_otp:'123456'}));
  expect(screen.getByText(/Nothing changes until you save/)).toBeTruthy();
});
