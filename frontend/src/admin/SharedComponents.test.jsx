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
  });
});

it('filters current references by type without exposing a draft filter',()=>{
  render(<DataTable currentOnly rows={[{id:1,name:'Bank One',kind:'BANK'},{id:2,name:'Partner Two',kind:'PARTNER'}]} columns={[{key:'name',label:'Name'}]} facets={[{key:'kind',label:'Type'}]}/>);
  expect(screen.queryByRole('option',{name:'Draft / pending approval'})).toBeNull();
  fireEvent.change(screen.getByLabelText('Filter by Type'),{target:{value:'PARTNER'}});
  expect(screen.queryByText('Bank One')).toBeNull();
  expect(screen.getByText('Partner Two')).toBeTruthy();
});
