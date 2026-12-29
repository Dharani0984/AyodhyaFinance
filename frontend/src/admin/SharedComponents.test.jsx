import React from 'react';
import {describe,expect,it,vi} from 'vitest';
import {fireEvent,render,screen} from '@testing-library/react';
import {ConfirmDialog,DataTable,DiffViewer,FileUploader,FormDrawer,StatusChip} from './SharedComponents';

describe('shared admin components',()=>{
  it('renders review and approval states with clear labels',()=>{
    render(<><StatusChip value="DRAFT_PENDING_APPROVAL"/><StatusChip value="ACTIVE" needsReview/></>);
    expect(screen.getByText('Pending approval')).toBeTruthy();
    expect(screen.getByText('Needs review')).toBeTruthy();
  });
  it('searches, sorts and paginates a data table',()=>{
    const rows=Array.from({length:13},(_,index)=>({id:index+1,name:`Branch ${String(index+1).padStart(2,'0')}`}));
    render(<DataTable rows={rows} columns={[{key:'name',label:'Branch'}]} search="" onSearch={()=>{}} pageSize={12}/>);
    expect(screen.getByText('Branch 01')).toBeTruthy();
    expect(screen.queryByText('Branch 13')).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:/Next/}));
    expect(screen.getByText('Branch 13')).toBeTruthy();
  });
  it('requires a reason before confirming a deactivation',()=>{
    const onConfirm=vi.fn();
    render(<ConfirmDialog open title="Deactivate branch" message="This soft deletes the branch." reason="" requiresReason onReasonChange={()=>{}} onCancel={()=>{}} onConfirm={onConfirm}/>);
    expect(screen.getByRole('button',{name:'Confirm'}).disabled).toBe(true);
  });
  it('shows before and after values and a file selection control',()=>{
    render(<><DiffViewer oldValue={{name:'Old'}} newValue={{name:'New'}}/><FileUploader onChange={()=>{}}/></>);
    expect(screen.getByText(/Old/)).toBeTruthy();
    expect(screen.getByText(/New/)).toBeTruthy();
    expect(screen.getByLabelText('Choose Excel file')).toBeTruthy();
  });
  it('warns before closing a dirty drawer',()=>{
    vi.spyOn(window,'confirm').mockReturnValue(false);
    const onClose=vi.fn();
    render(<FormDrawer open title="Edit branch" dirty onClose={onClose}><p>Fields</p></FormDrawer>);
    fireEvent.click(screen.getByRole('button',{name:'Close drawer'}));
    expect(window.confirm).toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
    vi.restoreAllMocks();
  });
});

it('filters current references by type without exposing a draft filter',()=>{
  render(<DataTable currentOnly rows={[{id:1,name:'Bank One',kind:'BANK'},{id:2,name:'Partner Two',kind:'PARTNER'}]} columns={[{key:'name',label:'Name'}]} facets={[{key:'kind',label:'Type'}]}/>);
  expect(screen.queryByRole('option',{name:'Draft / pending approval'})).toBeNull();
  fireEvent.change(screen.getByLabelText('Filter by Type'),{target:{value:'PARTNER'}});
  expect(screen.queryByText('Bank One')).toBeNull();
  expect(screen.getByText('Partner Two')).toBeTruthy();
});

it('traps keyboard focus, guards footer and Escape, and restores the opener',()=>{
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  function Harness(){
    const [open,setOpen]=React.useState(false);
    return <><button onClick={()=>setOpen(true)}>Open editor</button><FormDrawer open={open} dirty title="Edit branch" onClose={()=>setOpen(false)} footer={close=><button onClick={close}>Cancel changes</button>}><input aria-label="Name"/></FormDrawer></>;
  }
  try{
    render(<Harness/>);
    const opener=screen.getByRole('button',{name:'Open editor'});
    opener.focus();
    fireEvent.click(opener);
    const header=screen.getByRole('button',{name:'Close drawer'}),footer=screen.getByRole('button',{name:'Cancel changes'});
    expect(document.activeElement).toBe(header);
    fireEvent.keyDown(header,{key:'Tab',shiftKey:true});
    expect(document.activeElement).toBe(footer);
    fireEvent.keyDown(footer,{key:'Tab'});
    expect(document.activeElement).toBe(header);
    fireEvent.click(footer);
    fireEvent.keyDown(header,{key:'Escape'});
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('dialog')).toBeTruthy();
    confirm.mockReturnValue(true);
    fireEvent.keyDown(header,{key:'Escape'});
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(opener);
  }finally{confirm.mockRestore();}
});

it('lets native blocking dialogs own focus and Escape over a master editor',()=>{
  const close=vi.fn();
  function Harness(){
    const [alert,setAlert]=React.useState(false);
    return <><FormDrawer open title="Master editor" onClose={close}><button onClick={()=>setAlert(true)}>Show alert</button></FormDrawer>
      {alert&&<dialog open aria-label="Blocking alert"><button onClick={()=>setAlert(false)}>Dismiss alert</button></dialog>}</>;
  }
  render(<Harness/>);
  const show=screen.getByRole('button',{name:'Show alert'});
  fireEvent.click(show);
  const dismiss=screen.getByRole('button',{name:'Dismiss alert'});
  dismiss.focus();
  expect(document.activeElement).toBe(dismiss);
  fireEvent.keyDown(dismiss,{key:'Escape'});
  expect(close).not.toHaveBeenCalled();
  fireEvent.click(dismiss);
  show.focus();
  fireEvent.keyDown(show,{key:'Escape'});
  expect(close).toHaveBeenCalledOnce();
});

it('blocks closing and browser unload while saving, without a discard prompt',()=>{
  const close=vi.fn(),confirm=vi.spyOn(window,'confirm').mockReturnValue(true);
  try{
    const {rerender}=render(<FormDrawer open busy dirty title="Master editor" onClose={close}><input aria-label="Name"/></FormDrawer>);
    expect(screen.getByRole('button',{name:'Close drawer'}).disabled).toBe(true);
    fireEvent.keyDown(document.activeElement,{key:'Escape'});
    fireEvent.mouseDown(screen.getByRole('dialog').parentElement);
    const event=new Event('beforeunload',{cancelable:true});
    window.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    expect(close).not.toHaveBeenCalled();
    expect(confirm).not.toHaveBeenCalled();
    rerender(<FormDrawer open title="Master editor" onClose={close}><input aria-label="Name"/></FormDrawer>);
    const cleanEvent=new Event('beforeunload',{cancelable:true});
    window.dispatchEvent(cleanEvent);
    expect(cleanEvent.defaultPrevented).toBe(false);
    fireEvent.click(screen.getByRole('button',{name:'Close drawer'}));
    expect(close).toHaveBeenCalledOnce();
    expect(confirm).not.toHaveBeenCalled();
  }finally{confirm.mockRestore();}
});
