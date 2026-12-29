import React from 'react';
import {act,fireEvent,render,screen} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import {FeedbackProvider,useToast,ExplainedAction,GuardedAction,LoadState,ConfirmAction,FieldError,CurrentWorkflowPosition} from './WorkflowUI';

function Trigger(){
  const toast=useToast();
  return <button onClick={()=>['error','success','warning','info'].forEach(type=>toast(type,type==='error'?'{"detail":"private"}':type+' message'))}>Send</button>;
}

describe('Workflow feedback',()=>{
  it('stacks announcements, hides JSON and dismisses independently',()=>{
    vi.useFakeTimers();
    try{
      render(<FeedbackProvider><Trigger/></FeedbackProvider>);
      fireEvent.click(screen.getByText('Send'));
      expect(screen.getAllByLabelText('Dismiss message')).toHaveLength(4);
      expect(screen.queryByText(/private/)).toBeNull();
      fireEvent.click(screen.getAllByLabelText('Dismiss message')[1]);
      expect(screen.queryByText('success message')).toBeNull();
      act(()=>vi.advanceTimersByTime(5001));
      expect(screen.getAllByLabelText('Dismiss message')).toHaveLength(1);
      act(()=>vi.advanceTimersByTime(3000));
      expect(screen.getByRole('alert')).toBeTruthy();
      fireEvent.click(screen.getByLabelText('Dismiss message'));
      expect(screen.queryByRole('alert')).toBeNull();
    }finally{vi.useRealTimers();}
  });
  it('associates the disabled control with its inline explanation',()=>{
    render(<><ExplainedAction reason="Record consent first">Verify</ExplainedAction><FieldError message="Enter a reason"/></>);
    const button=screen.getByText('Verify');
    expect(button.disabled).toBe(true);
    expect(document.getElementById(button.getAttribute('aria-describedby')).textContent).toBe('Record consent first');
    expect(screen.getByRole('alert').textContent).toBe('Enter a reason');
  });
  it('offers retry for both an empty response and a failed request',()=>{
    const retry=vi.fn();
    const {rerender}=render(<LoadState pending/>);
    expect(screen.getByRole('status').getAttribute('aria-busy')).toBe('true');
    for(const props of [{empty:'No cases'},{error:'Could not load cases'}]){
      rerender(<LoadState {...props} onRetry={retry}/>);
      fireEvent.click(screen.getByText('Retry'));
    }
    expect(retry).toHaveBeenCalledTimes(2);
  });
  it('requires explicit confirmation before removal',()=>{
    const confirm=vi.fn(),cancel=vi.fn();
    const {unmount}=render(<ConfirmAction title="Remove?" onCancel={cancel} onConfirm={confirm} action="Remove">Check the party</ConfirmAction>);
    fireEvent.click(screen.getByText('Cancel'));
    expect(cancel).toHaveBeenCalledOnce();
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText('Remove'));
    expect(confirm).toHaveBeenCalledOnce();
    unmount();
  });
});

describe('Current workflow position',()=>{
  it('shows the current step without implying a new action or duplicate viewed step',()=>{
    const {rerender}=render(<CurrentWorkflowPosition stage="Credit" step="Credit Approval" viewedStage="Credit" viewedStep="Credit Approval"/>);
    const region=screen.getByRole('region',{name:'Current workflow position'});
    expect(region.textContent).toContain('Credit · Credit Approval');
    expect(screen.queryByText('Viewing')).toBeNull();
    rerender(<CurrentWorkflowPosition stage="Credit" step="Credit Approval" viewedStage="Pre-Ops" viewedStep="Document Scrutiny"/>);
    expect(region.textContent).toContain('Credit · Credit Approval');
    expect(region.textContent).toContain('Pre-Ops · Document Scrutiny');
    expect(screen.getByText('Viewing')).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
  });
  it('does not invent a stage or step while data is absent',()=>{
    render(<CurrentWorkflowPosition/>);
    expect(screen.queryByRole('region',{name:'Current workflow position'})).toBeNull();
  });
});

it('keeps the original action gate and removes its description when enabled',()=>{
  const action=vi.fn();
  const {rerender}=render(<GuardedAction disabled reason="QC checklist is incomplete." onClick={action}>Submit QC</GuardedAction>);
  const button=screen.getByRole('button',{name:'Submit QC'});
  expect(button.disabled).toBe(true);
  expect(document.getElementById(button.getAttribute('aria-describedby')).textContent).toBe('QC checklist is incomplete.');
  fireEvent.click(button);
  expect(action).not.toHaveBeenCalled();
  rerender(<GuardedAction disabled={false} reason="QC checklist is incomplete." onClick={action}>Submit QC</GuardedAction>);
  expect(button.disabled).toBe(false);
  expect(screen.queryByText('QC checklist is incomplete.')).toBeNull();
  fireEvent.click(button);
  expect(action).toHaveBeenCalledOnce();
});
