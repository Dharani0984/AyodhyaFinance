import React from 'react';
import {fireEvent, render, screen, waitFor} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';
import VerificationChecklist from './VerificationChecklist';

const content=check=><p>{check.label} preview</p>;

describe('VerificationChecklist',()=>{
  it('shows tab status and advances after a successful save',async()=>{
    const onSave=vi.fn().mockResolvedValue({status:'VERIFIED'});
    render(<VerificationChecklist title="KYC Verification" checks={[{id:'pan',label:'PAN',status:'PENDING'},{id:'aadhaar',label:'Aadhaar',status:'PENDING'}]} renderContent={content} onSave={onSave}/>);
    expect(screen.getByRole('tab',{name:/PANCurrent/})).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Verified'}));
    fireEvent.click(screen.getByRole('button',{name:'Save and go to next check'}));
    await waitFor(()=>expect(onSave).toHaveBeenCalledWith(expect.objectContaining({id:'pan'}),'Verified',''));
    await waitFor(()=>expect(screen.getByRole('tab',{name:/AadhaarCurrent/}).getAttribute('aria-selected')).toBe('true'));
  });

  it('collapses when all checks complete and can reopen before step completion',()=>{
    render(<VerificationChecklist title="Documents" checks={[{id:'pan',label:'PAN',status:'VERIFIED'},{id:'photo',label:'Photograph',status:'ACCEPTED'}]} renderContent={content} onComplete={()=>{}}/>);
    expect(screen.getByText('Documents checks done (2 of 2) - Verified 2, Overrides 0')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'View details'}));
    expect(screen.getByRole('tab',{name:/PAN/})).toBeTruthy();
    expect(screen.getByRole('button',{name:'Complete step'})).toBeTruthy();
  });

  it('is read-only after completion',()=>{
    render(<VerificationChecklist title="Bank Verification" checks={[{id:'bank',label:'Bank account',status:'VERIFIED'}]} renderContent={content} readOnly onComplete={()=>{}}/>);
    expect(screen.getByText('This is a read-only verification history.')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Complete step'})).toBeNull();
  });

  it('blocks saving until consent is recorded',()=>{
    const onSave=vi.fn();
    render(<VerificationChecklist title="KYC Verification" checks={[{id:'pan',label:'PAN',status:'PENDING'}]} consent={{required:true,recorded:false,message:'Consent required',action:<button>Record consent</button>}} renderContent={content} onSave={onSave}/>);
    fireEvent.click(screen.getByRole('button',{name:'Record consent'}));
    expect(screen.getByRole('button',{name:'Save and go to next check'}).disabled).toBe(true);
    expect(onSave).not.toHaveBeenCalled();
  });
});
