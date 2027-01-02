// @vitest-environment jsdom
import React,{createRef} from 'react';
import {render,screen,fireEvent,cleanup,within,waitFor,act} from '@testing-library/react';
import {afterEach,it,expect,vi} from 'vitest';
import StageMovePanel from './StageMovePanel.jsx';

const data={
  stage:'Pre-Ops',step:'Document Scrutiny',status:'Submitted',pending_action:'Complete KYC',
  eligible_roles:['PREOPS'],assignee_name:'Test officer',next_stage:'Credit',
  pending_items:[{label:'Complete financial details',tab:'Financial',eligible_role:'PREOPS'}],
  permissions:{raise:true},history:[],events:[],moves:[],
  tat:{total_seconds:3660,stage_totals:{'Pre-Ops':3660},visits:[{stage:'Pre-Ops',entered_at:'2026-12-11T10:00:00Z',seconds:3660,open:true}]}
};
const path='/branches/1/cases/TEST';
function setup(request=vi.fn(async url=>url.endsWith('/stage-move')?data:{items:[]})){
  const ref=createRef(),onNavigate=vi.fn();
  render(<StageMovePanel ref={ref} path={path} record={{id:1,stage:'Pre-Ops'}} request={request} onUpdated={vi.fn()} onNavigate={onNavigate}/>);
  return {ref,onNavigate,request};
}
const launcher=tab=>within(screen.getByRole('group',{name:'Stage and TAT'})).getByRole('button',{name:tab,exact:true});
const drawer=()=>screen.getByRole('dialog',{name:'Stage & TAT'});
afterEach(()=>{cleanup();vi.restoreAllMocks();});

it('keeps the panel out of the application layout until opened',async()=>{
  setup();
  expect(screen.queryByRole('dialog')).toBeNull();
  launcher('Stage').focus();
  fireEvent.click(launcher('Stage'));
  await within(drawer()).findByText('Complete KYC');
  expect(drawer().classList.contains('stage-move-drawer')).toBe(true);
  expect(launcher('Stage').getAttribute('aria-expanded')).toBe('true');
  fireEvent.click(within(drawer()).getByRole('button',{name:'Close Stage and TAT'}));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(document.activeElement).toBe(launcher('Stage'));
});

it('opens TAT directly and switches back to the Stage tab in the same drawer',async()=>{
  setup();
  fireEvent.click(launcher('TAT'));
  await within(drawer()).findByText('Total elapsed:');
  expect(within(drawer()).getAllByText('0d 1h 1m 0s').length).toBeGreaterThan(0);
  fireEvent.click(within(drawer()).getByRole('button',{name:'Stage',exact:true}));
  expect(within(drawer()).getByText('Complete KYC')).toBeTruthy();
  expect(screen.getAllByRole('dialog')).toHaveLength(1);
  fireEvent(drawer(),new Event('cancel',{cancelable:true}));
  expect(screen.queryByRole('dialog')).toBeNull();
});

it('opens from existing query actions and closes when a pending item is selected',async()=>{
  const {ref,onNavigate}=setup();
  act(()=>ref.current.open('Stage'));
  await within(drawer()).findByText('Mandatory pending items (1)');
  const details=within(drawer()).getByText('Mandatory pending items (1)').parentElement;
  expect(details.open).toBe(false);
  details.open=true;
  fireEvent.click(within(drawer()).getByRole('button',{name:'Complete financial details'}));
  expect(onNavigate).toHaveBeenCalledWith(data.pending_items[0]);
  expect(screen.queryByRole('dialog')).toBeNull();
});

it('shows API failures instead of an endless loading message and retries',async()=>{
  let fail=true;
  setup(vi.fn(async url=>{
    if(url.endsWith('/stage-move')){
      if(fail)throw new Error('Service unavailable');
      return data;
    }
    return {items:[]};
  }));
  fireEvent.click(launcher('Stage'));
  await within(drawer()).findByRole('alert');
  expect(within(drawer()).queryByText('Loading workflow position…')).toBeNull();
  fail=false;
  fireEvent.click(within(drawer()).getByRole('button',{name:'Refresh'}));
  await within(drawer()).findByText('Complete KYC');
  await waitFor(()=>expect(within(drawer()).queryByRole('alert')).toBeNull());
});
