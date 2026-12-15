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
    render(<VerificationChecklist title="KYC Verification" checks={[{id:'pan',label:'PAN',status:'PENDING'}]} consent={{required:true,recorded:false,message:'Consent required',action:<button disabled>Record consent</button>}} renderContent={content} onSave={onSave}/>);
    fireEvent.click(screen.getByRole('button',{name:'Record consent'}));
    expect(screen.getByRole('button',{name:'Save and go to next check'}).disabled).toBe(true);
    expect(screen.getByText('Record consent first. KYC verification fields and actions remain disabled until then.')).toBeTruthy();
    expect(onSave).not.toHaveBeenCalled();
  });

  it('lets the user request missing readiness reasons without submitting an incomplete step',()=>{
    const onComplete=vi.fn();
    render(<VerificationChecklist title="KYC Verification" checks={[{id:'pan',label:'PAN',status:'PENDING'}]} readiness={{ready:false,items:[{rule_code:'PREOPS_KYC_PAN',label:'PAN',done:false}]}} renderContent={content} onComplete={onComplete} completionReady={false} completionReason="PAN verification is pending."/>);
    fireEvent.click(screen.getByRole('button',{name:'Show missing requirements'}));
    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(screen.getAllByText('PAN verification is pending.').length).toBeGreaterThan(0);
  });

  it('explains why a completed step and its actions are read-only',()=>{
    render(<VerificationChecklist title="KYC Verification" checks={[{id:'pan',label:'PAN',status:'PENDING'}]} consent={{required:true,recorded:false,message:'Verification is blocked until consent is recorded.',action:<button disabled>Record consent</button>}} readOnly readOnlyReason="Pre-Ops is already completed for this case. Ask a manager to return it to this step." renderContent={content}/>);
    expect(screen.getByRole('status').textContent).toContain('Pre-Ops is already completed');
    expect(screen.getByRole('button',{name:'Record consent'}).disabled).toBe(true);
    expect(screen.getByRole('button',{name:'Save and go to next check'}).disabled).toBe(true);
  });

  it('shows who recorded consent',()=>{
    render(<VerificationChecklist title="KYC Verification" checks={[{id:'pan',label:'PAN',status:'PENDING'}]} consent={{required:true,recorded:true,date:'15 Dec 2026, 10:30 am',by:'PreOps User'}} renderContent={content}/>);
    expect(screen.getByText('Consent taken on 15 Dec 2026, 10:30 am by PreOps User')).toBeTruthy();
  });
});
