import React from 'react';
import {render, screen, fireEvent, waitFor} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';
import {workspaceModule, scopedSession} from './moduleWorkspace';
import LmsWorkspace from './LmsWorkspace';

const session={employee_id:11, employee_code:'TEST-LMS',full_name:'Test Employee',
  modules:['LMS'],module_access:{LMS:{role_codes:['LMS_COLLECTION_EXECUTIVE'],branch_ids:[2]}},
  branches:[1,2],branch_options:[{id:1,name:'LOS branch'},{id:2,name:'LMS branch'}]};

describe('LMS module workspace',()=>{
  it('selects LMS-only automatically, and scopes a mixed workspace',()=>{
    expect(workspaceModule(session,null)).toBe('LMS');
    expect(workspaceModule({...session,modules:['LOS']},'lms')).toBe('LOS');
    expect(workspaceModule({...session,modules:[]},'lms')).toBe(null);
    expect(workspaceModule({employee_id:1},null)).toBe('LOS');
    expect(scopedSession(session,'LMS').branches).toEqual([2]);
    expect(scopedSession(session,'LMS').role_codes).toEqual(['LMS_COLLECTION_EXECUTIVE']);
  });
  it('shows only LMS navigation and authorized branches, with no fabricated financial balance',async()=>{
    const request=vi.fn().mockResolvedValue({branches:[{id:2,name:'LMS branch'}],role_codes:['LMS_COLLECTION_EXECUTIVE']});
    render(<LmsWorkspace session={session} request={request} onSignOut={()=>{}}/>);
    expect(await screen.findByText('Workspace access')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Switch to LOS'})).toBeNull();
    expect(screen.queryByText('LOS branch')).toBeNull();
    expect(screen.getByText(/Loan boarding is not available yet/)).toBeTruthy();
    fireEvent.change(screen.getByRole('combobox',{name:'LMS branch'}),{target:{value:'2'}});
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/lms/workspace?branch_id=2'));
    fireEvent.click(screen.getByRole('button',{name:'Loan accounts'}));
    expect(await screen.findByRole('heading',{name:'Loan account list'})).toBeTruthy();
  });
  it('shows retry on access failure and only offers authorized module switching',async()=>{
    const request=vi.fn().mockRejectedValueOnce(new Error('LMS module access is not assigned.'))
      .mockResolvedValue({branches:[],role_codes:[]});
    const onSwitchLos=vi.fn();
    render(<LmsWorkspace session={{...session,modules:['LOS','LMS']}} request={request} onSwitchLos={onSwitchLos}/>);
    expect((await screen.findByRole('alert')).textContent).toContain('LMS module access is not assigned.');
    fireEvent.click(screen.getByRole('button',{name:'Retry'}));
    expect(await screen.findByText('Workspace access')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Switch to LOS'}));
    expect(onSwitchLos).toHaveBeenCalledOnce();
  });
});
