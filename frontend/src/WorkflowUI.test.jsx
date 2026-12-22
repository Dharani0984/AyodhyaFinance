import React from 'react';
import {act,fireEvent,render,screen} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import {FeedbackProvider,useToast,ExplainedAction,LoadState,ConfirmAction,FieldError} from './WorkflowUI';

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
