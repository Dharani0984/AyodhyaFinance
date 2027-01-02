// @vitest-environment jsdom
import React from 'react';
import {render,screen,fireEvent,cleanup,within} from '@testing-library/react';
import {afterEach,it,expect,vi} from 'vitest';
import CaseStepTabs from './CaseStepTabs.jsx';
import CaseStageNavigation from './CaseStageNavigation.jsx';
afterEach(cleanup);

it('selects stages without a dropdown and refuses locked or unauthorized stages',()=>{
  const allowed=vi.fn(),forbidden=vi.fn(),future=vi.fn();
  render(<CaseStageNavigation horizontal items={[
    {id:'credit',label:'Credit',status:'completed',navigationDisabled:true,onToggle:forbidden},
    {id:'sanction',label:'Sanction',status:'current',onToggle:allowed},
    {id:'postops',label:'Post-Ops',status:'locked',onToggle:future}
  ]}/>);
  fireEvent.click(screen.getByRole('button',{name:/Credit/}));
  fireEvent.keyDown(screen.getByRole('button',{name:/Post-Ops/}),{key:'Enter'});
  fireEvent.click(screen.getByRole('button',{name:/Sanction/}));
  expect(forbidden).not.toHaveBeenCalled();
  expect(future).not.toHaveBeenCalled();
  expect(allowed).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole('group',{name:/steps/})).toBeNull();
  expect(screen.queryByRole('button',{name:'Expand stage panel'})).toBeNull();
});
it('renders inline steps and an independent Query action',()=>{
  const select=vi.fn(),query=vi.fn(),locked=vi.fn();
  render(<CaseStepTabs activeLabel="Sanction Decision" onQuery={query} steps={[
    {id:'one',label:'Sanction Decision',onSelect:select},
    {id:'two',label:'Customer Acceptance',locked:true,onSelect:locked}
  ]}/>);
  const nav=screen.getByRole('navigation',{name:'Workflow step tabs'});
  expect(within(nav).getByRole('button',{name:'Sanction Decision'}).getAttribute('aria-pressed')).toBe('true');
  fireEvent.click(within(nav).getByRole('button',{name:'Sanction Decision'}));
  fireEvent.click(within(nav).getByRole('button',{name:'Customer Acceptance'}));
  fireEvent.click(within(nav).getByRole('button',{name:'Query history'}));
  expect(select).toHaveBeenCalledTimes(1);
  expect(locked).not.toHaveBeenCalled();
  expect(query).toHaveBeenCalledTimes(1);
});
