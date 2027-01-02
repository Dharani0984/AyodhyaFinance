// @vitest-environment jsdom
import React from 'react';
import {afterEach,describe,expect,it} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import FloatingStepStatus from './FloatingStepStatus.jsx';

afterEach(cleanup);

describe('FloatingStepStatus',()=>{
  it('uses the actual status for tone and exposes the details on click only',()=>{
    const {rerender}=render(<FloatingStepStatus step="Customer Acceptance" status="In Progress" tat="Due tomorrow"><p>Responsible role: SANCTION</p></FloatingStepStatus>);
    const button=screen.getByRole('button',{name:'Step details'});
    expect(button.classList.contains('tone-pending')).toBe(true);
    expect(document.getElementById(button.getAttribute('aria-describedby')).textContent).toContain('In Progress');
    expect(screen.queryByRole('dialog')).toBeNull();
    fireEvent.click(button);
    expect(screen.getByRole('dialog',{name:'Customer Acceptance · Details'})).toBeTruthy();
    expect(screen.getByText('Responsible role: SANCTION')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Close details'}));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(button);
    rerender(<FloatingStepStatus step="Customer Acceptance" status="Completed"/>);
    expect(button.classList.contains('tone-complete')).toBe(true);
    rerender(<FloatingStepStatus step="Customer Acceptance" status="Completed" critical tat="TAT breached"/>);
    expect(button.classList.contains('tone-critical')).toBe(true);
    rerender(<FloatingStepStatus step="Customer Acceptance" status="Not reached"/>);
    expect(button.classList.contains('tone-neutral')).toBe(true);
  });
});

it('keeps read-only reasons in the compact indicator and its accessible details dialog',()=>{
  const reason='Only the assigned workflow owner can act.';
  render(<FloatingStepStatus step="Customer Acceptance" status="In Progress" readOnlyReason={reason}/>);
  const trigger=screen.getByRole('button',{name:'Step details'});
  expect(document.getElementById(trigger.getAttribute('aria-describedby')).textContent).toContain(reason);
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByText('Read-only view').closest('.floating-step-preview')).toBeTruthy();
  fireEvent.click(trigger);
  const dialog=screen.getByRole('dialog',{name:'Customer Acceptance · Details'});
  expect(dialog.textContent).toContain(reason);
  fireEvent.click(screen.getByRole('button',{name:'Close details'}));
  expect(screen.queryByRole('dialog')).toBeNull();
});
