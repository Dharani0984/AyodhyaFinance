// @vitest-environment jsdom
import React from 'react';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import CaseStageNavigation, {activeLabelContrast, stageNavigationDefaultCollapsed} from './CaseStageNavigation.jsx';

afterEach(()=>{cleanup();localStorage.clear();});
beforeEach(()=>{window.innerWidth=1920;});
const items=[
  {id:'stage-application',label:'Application',status:'completed',children:[{id:'one',label:'Lead Registration',status:'Completed'},{id:'two',label:'Application Entry',status:'Completed'}]},
  {id:'stage-credit',label:'Credit',status:'current',children:[{id:'three',label:'Credit Appraisal',status:'In Progress',active:true},{id:'query-credit',label:'Query',status:'Query Raised'}]},
  {id:'stage-disbursal',label:'Disbursal',status:'locked',children:[{id:'four',label:'Disbursal entry',status:'Pending',locked:true}]},
];

describe('CaseStageNavigation',()=>{
  it('renders expanded accordion mode and readable active step',()=>{
    render(<CaseStageNavigation items={items} employeeKey="TEST"/>);
    expect(screen.getByRole('button',{name:'Credit Appraisal'}).className).toContain('active');
    expect(document.querySelector('.accordion-item.stage-locked')).toBeTruthy();
  });

  it('shows status tooltips for completed, current, and locked nodes',()=>{
    render(<CaseStageNavigation items={items} employeeKey="TEST"/>);
    fireEvent.click(screen.getByRole('button',{name:'Collapse stage panel'}));
    const current=screen.getByRole('button',{name:/Credit\. In progress.*Step 1 of 1 \(Credit Appraisal\)/});
    expect(current.getAttribute('aria-current')).toBe('step');
    expect(current.getAttribute('aria-describedby')).toBeTruthy();
    expect(screen.getByRole('button',{name:'Application. Completed'})).toBeTruthy();
    expect(screen.getByRole('button',{name:'Disbursal. Locked'})).toBeTruthy();
    fireEvent.mouseOver(current);
    expect(document.getElementById(current.getAttribute('aria-describedby')).textContent).toContain('Credit · In progress · Query raised · Step 1 of 1 (Credit Appraisal)');
  });

  it('opens a stage flyout and closes it with Escape and outside click',()=>{
    render(<CaseStageNavigation items={items} employeeKey="TEST"/>);
    fireEvent.click(screen.getByRole('button',{name:'Collapse stage panel'}));
    fireEvent.click(screen.getByRole('button',{name:/Disbursal\. Locked/}));
    expect(screen.getByRole('group',{name:'Disbursal steps'})).toBeTruthy();
    fireEvent.keyDown(document,{key:'Escape'});
    expect(screen.queryByRole('group',{name:'Disbursal steps'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:/Credit\. In progress/}));
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole('group',{name:'Credit steps'})).toBeNull();
  });

  it('explains why a locked workflow step cannot be opened',()=>{
    render(<CaseStageNavigation items={items} employeeKey="TEST"/>);
    fireEvent.click(screen.getByRole('button',{name:'Collapse stage panel'}));
    fireEvent.click(screen.getByRole('button',{name:/Disbursal\. Locked/}));
    const lockedStep=screen.getByRole('button',{name:/Disbursal entry\. Complete the required earlier steps/});
    expect(lockedStep.disabled).toBe(true);
    expect(screen.getByText('Complete the required earlier steps before opening this step.')).toBeTruthy();
  });

  it('persists the selected mode per employee',()=>{
    const {unmount}=render(<CaseStageNavigation items={items} employeeKey="TEST"/>);
    fireEvent.click(screen.getByRole('button',{name:'Collapse stage panel'}));
    expect(localStorage.getItem('ayodhya-case-stage-panel:TEST')).toBe('true');
    unmount();
    render(<CaseStageNavigation items={items} employeeKey="TEST"/>);
    expect(screen.getByRole('button',{name:'Expand stage panel'})).toBeTruthy();
  });

  it('lets an authorized manager choose an earlier stage and requires a reason',async()=>{
    const onReturn=vi.fn().mockResolvedValue(undefined);
    render(<CaseStageNavigation items={items} employeeKey="TEST" canReturn onReturn={onReturn}/>);
    fireEvent.click(screen.getByRole('button',{name:'Return to an earlier step'}));
    fireEvent.change(screen.getByLabelText('Return case to'),{target:{value:JSON.stringify(['Application','Application Entry'])}});
    fireEvent.change(screen.getByLabelText('Reason for return'),{target:{value:'Complete missing Pre-Ops KYC checks'}});
    fireEvent.click(screen.getByRole('button',{name:'Return case'}));
    await waitFor(()=>expect(onReturn).toHaveBeenCalledWith('Complete missing Pre-Ops KYC checks',{
      target_stage:'Application',target_sub_stage:'Application Entry'}));
  });

  it('guides locked-credit returns to a correction request without retrying or bypassing the guard',async()=>{
    const onReturn=vi.fn().mockRejectedValue(new Error('Use Request change on the relevant application data tab so existing approvals and signatures are safely retired.'));
    const onOpenCorrection=vi.fn();
    render(<CaseStageNavigation items={items} employeeKey="TEST" canReturn onReturn={onReturn} onOpenCorrection={onOpenCorrection}/>);
    fireEvent.click(screen.getByRole('button',{name:'Return to an earlier step'}));
    fireEvent.change(screen.getByLabelText('Return case to'),{target:{value:JSON.stringify(['Application','Application Entry'])}});
    fireEvent.change(screen.getByLabelText('Reason for return'),{target:{value:'Add bank account'}});
    fireEvent.click(screen.getByRole('button',{name:'Return case'}));
    const open=await screen.findByRole('button',{name:'Open correction request'});
    expect(screen.getByText(/Only the current assigned officer can submit/)).toBeTruthy();
    fireEvent.click(open);
    expect(onOpenCorrection).toHaveBeenCalledTimes(1);
    expect(onReturn).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('keeps narrow stage history accessible and restores the saved desktop mode',()=>{
    window.innerWidth=390;
    localStorage.setItem('ayodhya-case-stage-panel:TEST','false');
    const onSelect=vi.fn();
    render(<CaseStageNavigation items={[...items,{id:'application-history',label:'Application history',onSelect}]} employeeKey="TEST"/>);
    const current=screen.getByRole('button',{name:/Credit\. In progress/});
    fireEvent.click(current);
    const step=within(screen.getByRole('group',{name:'Credit steps'})).getByRole('button',{name:/Credit Appraisal/});
    step.focus();
    fireEvent.keyDown(step,{key:'Escape'});
    expect(document.activeElement).toBe(current);
    expect(screen.queryByRole('group',{name:'Credit steps'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Application history'}));
    expect(onSelect).toHaveBeenCalledOnce();
    fireEvent.click(current);
    window.innerWidth=1920;
    fireEvent(window,new Event('resize'));
    expect(screen.queryByRole('group',{name:'Credit steps'})).toBeNull();
    expect(screen.getByRole('button',{name:'Collapse stage panel'})).toBeTruthy();
    expect(localStorage.getItem('ayodhya-case-stage-panel:TEST')).toBe('false');
  });

  it('defaults to tracker at 1440px and accordion above it; active blue text has 4.5:1 contrast',()=>{
    expect(stageNavigationDefaultCollapsed(1366)).toBe(true);
    expect(stageNavigationDefaultCollapsed(1440)).toBe(true);
    expect(stageNavigationDefaultCollapsed(1920)).toBe(false);
    expect(activeLabelContrast()).toBeGreaterThanOrEqual(4.5);
  });
});


it('places case actions after history and return within the horizontal utility row',()=>{
  render(<CaseStageNavigation horizontal items={[...items,{id:'application-history',label:'Application history',onSelect:vi.fn()}]} position={<span>Current workflow step</span>} canReturn onReturn={vi.fn()} actions={<button>Raise query</button>}/>);
  const rail=document.querySelector('.case-stage-utilities');
  expect(rail.contains(screen.getByRole('button',{name:'Application history'}))).toBe(true);
  expect(rail.contains(screen.getByRole('button',{name:'Return to an earlier step'}))).toBe(true);
  expect(rail.lastElementChild.textContent).toBe('Raise query');
});
