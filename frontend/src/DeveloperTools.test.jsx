// @vitest-environment jsdom
import React from 'react';
import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import DeveloperTools from './DeveloperTools.jsx';

afterEach(cleanup);

describe('DeveloperTools',()=>{
  it('shows Testing only and allows a SUPER_ADMIN to select a MOCK outcome',async()=>{
    const request=vi.fn().mockResolvedValueOnce({available:true,providers:{pan:{configuration:{mode:'MOCK'},outcome:'success',outcomes:['success','mismatch']}}})
      .mockResolvedValueOnce({provider:'pan',outcome:'mismatch'})
      .mockResolvedValueOnce({available:true,providers:{pan:{configuration:{mode:'MOCK'},outcome:'mismatch',outcomes:['success','mismatch']}}});
    render(<DeveloperTools request={request} session={{role_codes:['SUPER_ADMIN']}}/>);
    expect(await screen.findByText('Testing only',{exact:true})).toBeTruthy();
    fireEvent.change(screen.getByLabelText('pan · MOCK'),{target:{value:'mismatch'}});
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/integration/mock-control/pan',{outcome:'mismatch'},'PUT'));
  });

  it('renders no screen when production reports controls unavailable',async()=>{
    const request=vi.fn().mockResolvedValue({available:false,providers:{}});
    const {container}=render(<DeveloperTools request={request} session={{role_codes:['SUPER_ADMIN']}}/>);
    await waitFor(()=>expect(request).toHaveBeenCalled());
    expect(container.textContent).toBe('');
  });

  it('does not fetch or render for non-SUPER_ADMIN roles',()=>{
    const request=vi.fn(); const {container}=render(<DeveloperTools request={request} session={{role_codes:['ADMIN']}}/>);
    expect(request).not.toHaveBeenCalled(); expect(container.textContent).toBe('');
  });
});
