// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import AccordionSidebar from './AccordionSidebar';

afterEach(cleanup);

const menu=[
  {id:'first',label:'First',icon:'dashboard',children:[{id:'one',label:'One'},{id:'two',label:'Two'}]},
  {id:'second',label:'Second',icon:'products',children:[{id:'three',label:'Three'}]},
];

describe('AccordionSidebar',()=>{
  it('keeps only one parent open at a time and permits collapse',()=>{
    render(<AccordionSidebar items={menu}/>);
    fireEvent.click(screen.getByRole('button',{name:'First'}));
    expect(screen.getByRole('button',{name:'One'})).not.toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Second'}));
    expect(screen.queryByRole('button',{name:'One'})).toBeNull();
    expect(screen.getByRole('button',{name:'Three'})).not.toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Second'}));
    expect(screen.queryByRole('button',{name:'Three'})).toBeNull();
  });

  it('auto-expands the active route parent',()=>{
    render(<AccordionSidebar items={menu} activeId="two"/>);
    expect(screen.getByRole('button',{name:'First'}).getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByRole('button',{name:'Two'}).getAttribute('aria-current')).toBe('page');
  });

  it('opens rail flyout and closes it on Escape or outside click',()=>{
    render(<AccordionSidebar items={menu} collapsed/>);
    fireEvent.click(screen.getByRole('button',{name:'First'}));
    const flyout=screen.getByRole('group',{name:'First options'});
    expect(flyout).not.toBeNull();
    expect(flyout.querySelector('svg')).not.toBeNull();
    expect(flyout.parentElement.classList.contains('accordion-sidebar-scroll')).toBe(false);
    fireEvent.keyDown(document,{key:'Escape'});
    expect(screen.queryByRole('group',{name:'First options'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Second'}));
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole('group',{name:'Second options'})).toBeNull();
  });

  it('supports keyboard expand and parent navigation',()=>{
    render(<AccordionSidebar items={menu}/>);
    const first=screen.getByRole('button',{name:'First'});
    fireEvent.keyDown(first,{key:'ArrowRight'});
    expect(first.getAttribute('aria-expanded')).toBe('true');
    fireEvent.keyDown(first,{key:'ArrowDown'});
    expect(document.activeElement).toBe(screen.getByRole('button',{name:'One'}));
    fireEvent.keyDown(screen.getByRole('button',{name:'One'}),{key:'ArrowLeft'});
    expect(document.activeElement).toBe(first);
    expect(first.getAttribute('aria-expanded')).toBe('false');
  });

  it('hides permission restricted items and disables locked steps',()=>{
    const items=[{id:'secure',label:'Secure',permission:'masters.read',children:[{id:'locked',label:'Future step',locked:true}]}];
    const {rerender}=render(<AccordionSidebar items={items} permissions={[]}/>);
    expect(screen.queryByRole('button',{name:'Secure'})).toBeNull();
    rerender(<AccordionSidebar items={items} permissions={['masters.read']} defaultOpenId="secure"/>);
    const lockedStep=screen.getByRole('button',{name:/^Future step\./});
    expect(lockedStep.disabled).toBe(true);
    expect(lockedStep.getAttribute('aria-disabled')).toBe('true');
    expect(lockedStep.textContent).toContain('Complete the required earlier steps before opening this step.');
  });
});


it('highlights only the viewed step when the workflow current step differs',()=>{
  const items=[{id:'postops',label:'Post-Ops',children:[{id:'generation',label:'Generation',active:true,status:'In Progress'},{id:'verification',label:'Verification',status:'Pending'}]}];
  render(<AccordionSidebar items={items} activeId="verification"/>);
  expect(screen.getByRole('button',{name:'Generation'}).getAttribute('aria-current')).toBeNull();
  expect(screen.getByRole('button',{name:'Verification'}).getAttribute('aria-current')).toBe('page');
});

it('keeps the mobile navigation open when selection is cancelled by a draft guard',()=>{
  const onSelect=vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);
  const onNavigate=vi.fn(),onCloseMobile=vi.fn();
  render(<AccordionSidebar items={[{id:'dashboard',label:'Dashboard',onSelect}]} mobileOpen onNavigate={onNavigate} onCloseMobile={onCloseMobile}/>);
  const button=screen.getByRole('button',{name:'Dashboard'});
  fireEvent.click(button);
  expect(onNavigate).not.toHaveBeenCalled();expect(onCloseMobile).not.toHaveBeenCalled();
  fireEvent.click(button);
  expect(onNavigate).toHaveBeenCalledOnce();expect(onCloseMobile).toHaveBeenCalledOnce();
});

it('skips disabled navigation items when moving in either direction',()=>{
  const items=[{id:'a',label:'A',children:[{id:'locked',label:'Locked',locked:true},{id:'available',label:'Available'}]},
    {id:'disabled',label:'Disabled',disabled:true,onSelect:vi.fn()},{id:'b',label:'B',onSelect:vi.fn()}];
  render(<AccordionSidebar items={items} defaultOpenId="a"/>);
  const parent=screen.getByRole('button',{name:'A'}),available=screen.getByRole('button',{name:'Available'}),last=screen.getByRole('button',{name:'B'});
  parent.focus();
  fireEvent.keyDown(parent,{key:'ArrowDown'});
  expect(document.activeElement).toBe(available);
  fireEvent.keyDown(available,{key:'ArrowDown'});
  expect(document.activeElement).toBe(last);
  fireEvent.keyDown(last,{key:'ArrowUp'});
  expect(document.activeElement).toBe(available);
});

it('allows arrow navigation inside the collapsed flyout and restores focus on close',()=>{
  render(<AccordionSidebar items={menu} collapsed/>);
  const parent=screen.getByRole('button',{name:'First'});
  parent.focus();fireEvent.keyDown(parent,{key:'ArrowRight'});
  const first=screen.getByRole('button',{name:'One'}),second=screen.getByRole('button',{name:'Two'});
  expect(document.activeElement).toBe(first);
  fireEvent.keyDown(first,{key:'ArrowDown'});
  expect(document.activeElement).toBe(second);
  fireEvent.keyDown(second,{key:'ArrowLeft'});
  expect(screen.queryByRole('group',{name:'First options'})).toBeNull();
  expect(document.activeElement).toBe(parent);
  fireEvent.keyDown(parent,{key:'ArrowRight'});
  fireEvent.keyDown(screen.getByRole('button',{name:'One'}),{key:'Escape'});
  expect(screen.queryByRole('group',{name:'First options'})).toBeNull();
  expect(document.activeElement).toBe(parent);
});

it('does not restore a stale flyout when the mobile drawer or expanded layout replaces the rail',()=>{
  const {rerender}=render(<AccordionSidebar items={menu} collapsed/>);
  fireEvent.click(screen.getByRole('button',{name:'First'}));
  expect(screen.getByRole('group',{name:'First options'})).not.toBeNull();
  rerender(<AccordionSidebar items={menu} collapsed={false}/>);
  rerender(<AccordionSidebar items={menu} collapsed/>);
  expect(screen.queryByRole('group',{name:'First options'})).toBeNull();
});
