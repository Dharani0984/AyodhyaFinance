// @vitest-environment jsdom
import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import ScreeningMaster from './ScreeningMaster';
import {DraftNavigationProvider,useWorkspaceNavigation} from './DraftNavigation';

function Shell({children,onLeave,blocked}){
  const allow=useWorkspaceNavigation();
  return <><button onClick={()=>{if(allow(blocked))onLeave();}}>Leave workspace</button>{children}</>;
}
const session={role_codes:['ADMIN']};
const fixtureValue='FIXTURE0000';

it('protects typed screening values and does not send a mutation when discarding',async()=>{
  const request=vi.fn().mockResolvedValue({items:[]}),onLeave=vi.fn();
  const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  try{
    render(<DraftNavigationProvider><Shell onLeave={onLeave}><ScreeningMaster request={request} session={session}/></Shell></DraftNavigationProvider>);
    await screen.findByText(/No active entries/);
    fireEvent.change(screen.getByLabelText('Value'),{target:{value:fixtureValue}});
    fireEvent.change(screen.getByLabelText('Reason',{exact:true}),{target:{value:'Fixture reason'}});
    fireEvent.click(screen.getByRole('button',{name:'Leave workspace'}));
    expect(screen.getByLabelText('Value').value).toBe(fixtureValue);expect(onLeave).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button',{name:'Leave workspace'}));
    expect(screen.getByLabelText('Value').value).toBe('');expect(onLeave).toHaveBeenCalledOnce();
    expect(request.mock.calls.every(([,payload,method])=>payload===undefined&&method===undefined)).toBe(true);
  }finally{confirm.mockRestore();}
});

it('blocks departure while adding and keeps a failed draft without changing the payload',async()=>{
  let fail;
  const request=vi.fn((path,payload)=>payload?new Promise((_,reject)=>{fail=reject;}):Promise.resolve({items:[]}));
  const blocked=vi.fn(),onLeave=vi.fn(),confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  try{
    render(<DraftNavigationProvider><Shell onLeave={onLeave} blocked={blocked}><ScreeningMaster request={request} session={session}/></Shell></DraftNavigationProvider>);
    await screen.findByText(/No active entries/);
    fireEvent.change(screen.getByLabelText('Value'),{target:{value:fixtureValue}});
    fireEvent.change(screen.getByLabelText('Reason',{exact:true}),{target:{value:'Fixture reason'}});
    fireEvent.click(screen.getByRole('button',{name:'Add entry'}));
    expect(request).toHaveBeenCalledWith('/integration/negative-list',{match_type:'PAN',value:fixtureValue,reason:'Fixture reason'});
    expect(screen.getByLabelText('Value').disabled).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:'Leave workspace'}));
    expect(blocked).toHaveBeenCalledOnce();expect(confirm).not.toHaveBeenCalled();expect(onLeave).not.toHaveBeenCalled();
    fail(new Error('Fixture save failed'));
    await screen.findByText('Fixture save failed');
    expect(screen.getByLabelText('Value').value).toBe(fixtureValue);
    expect(screen.getByLabelText('Value').disabled).toBe(false);
  }finally{confirm.mockRestore();}
});

it('clears acknowledged input but leaves read-only users without write controls',async()=>{
  const request=vi.fn().mockResolvedValue({items:[]});
  const {rerender}=render(<ScreeningMaster request={request} session={session}/>);
  await screen.findByText(/No active entries/);
  fireEvent.change(screen.getByLabelText('Value'),{target:{value:fixtureValue}});
  fireEvent.change(screen.getByLabelText('Reason',{exact:true}),{target:{value:'Fixture reason'}});
  fireEvent.click(screen.getByRole('button',{name:'Add entry'}));
  await waitFor(()=>expect(screen.getByLabelText('Value').value).toBe(''));
  rerender(<ScreeningMaster request={request} session={{role_codes:['CREDIT']}}/>);
  expect(screen.queryByRole('button',{name:'Add entry'})).toBeNull();
});
