// @vitest-environment jsdom
import React from 'react';
import {render,screen,cleanup} from '@testing-library/react';
import {afterEach,it,expect} from 'vitest';
import ReadinessPanel from './ReadinessPanel.jsx';
afterEach(cleanup);
it('shows server-derived completion and missing rules',()=>{
  render(<ReadinessPanel result={{ready:false,items:[{rule_code:'one',label:'Verified',done:true},{rule_code:'two',label:'Documents',done:false}]}}/>);
  expect(screen.getByRole('progressbar').value).toBe(1);
  expect(screen.getByRole('progressbar').max).toBe(2);
  expect(screen.getByText('50%')).toBeTruthy();
  expect(screen.getByText('Pending')).toBeTruthy();
});
it('does not display a fake percentage when rules are unavailable',()=>{
  render(<ReadinessPanel/>);
  expect(screen.queryByRole('progressbar')).toBeNull();
  expect(screen.getByRole('status').textContent).toContain('Readiness unavailable');
});
