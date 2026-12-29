import React,{useState} from 'react';
import {fireEvent,render,screen} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {DraftNavigationProvider,useRegisterDraftGuard,useWorkspaceNavigation} from './DraftNavigation';

it('checks all active writers before asking for discard and unregisters on unmount',()=>{
  const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  const discard=vi.fn(),navigate=vi.fn(),blocked=vi.fn();
  function Writer({busy=false}){useRegisterDraftGuard({open:true,dirty:!busy,busy,discard});return null;}
  function Harness(){
    const [busy,setBusy]=useState(true),[open,setOpen]=useState(true);
    const allow=useWorkspaceNavigation();
    return <>{open&&<Writer/>}{busy&&<Writer busy/>}<button onClick={()=>{if(allow(blocked))navigate();}}>Navigate</button><button onClick={()=>setBusy(false)}>Finish save</button><button onClick={()=>setOpen(false)}>Unmount editor</button></>;
  }
  try{
    render(<DraftNavigationProvider><Harness/></DraftNavigationProvider>);
    const click=()=>fireEvent.click(screen.getByRole('button',{name:'Navigate'}));
    click();expect(blocked).toHaveBeenCalledOnce();expect(confirm).not.toHaveBeenCalled();expect(navigate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button',{name:'Finish save'}));
    click();expect(confirm).toHaveBeenCalledOnce();expect(discard).not.toHaveBeenCalled();expect(navigate).not.toHaveBeenCalled();
    click();expect(discard).toHaveBeenCalledOnce();expect(navigate).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole('button',{name:'Unmount editor'}));
    click();expect(confirm).toHaveBeenCalledTimes(2);expect(navigate).toHaveBeenCalledTimes(2);
  }finally{confirm.mockRestore();}
});
