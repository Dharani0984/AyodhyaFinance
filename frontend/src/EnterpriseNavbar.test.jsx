// @vitest-environment jsdom
import React from 'react';
import {render,screen,fireEvent,cleanup} from '@testing-library/react';
import {afterEach,it,expect,vi} from 'vitest';
import EnterpriseNavbar from './EnterpriseNavbar.jsx';
afterEach(cleanup);
it('renders role-filtered module shortcuts without fictional modules',()=>{
  const navigate=vi.fn();
  render(<EnterpriseNavbar items={[{id:'dashboard'},{id:'applications'}]} page="case" onNavigate={navigate}/>);
  expect(screen.getByRole('button',{name:'LOS'}).getAttribute('aria-current')).toBe('page');
  expect(screen.queryByRole('button',{name:'Reports'})).toBeNull();
  expect(screen.queryByRole('button',{name:'LMS'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Overview'}));
  expect(navigate).toHaveBeenCalledWith('dashboard');
});
