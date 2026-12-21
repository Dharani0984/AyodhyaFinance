import React from 'react';
import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import CaseDocumentPolicy from './CaseDocumentPolicy';

it('shows only current stage obligations and requests new evidence through a query',async()=>{
  const request=vi.fn(async()=>({version:1,message:'Approved',rules:[
    {name:'KFS',generation_stage:'SANCTION',verification_stage:'SANCTION',requirement:'MANDATORY',condition:'ALWAYS',signing_method:'DIGITAL'},
    {name:'Agreement',generation_stage:'POST_OPS',verification_stage:'POST_OPS',requirement:'MANDATORY',condition:'ALWAYS',signing_method:'BOTH'}]}));
  const onRequest=vi.fn(async()=>{});
  render(<CaseDocumentPolicy request={request} applicationId={13} stage="Post-Ops" partyOptions={[{value:"BORROWER",label:"Borrower"},{value:"party:co1",label:"Co-applicant · Test"}]} onRequest={onRequest}/>);
  await screen.findByText(/Agreement ·/);
  expect(screen.queryByText(/KFS ·/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Request or add document'}));
  fireEvent.change(screen.getByLabelText('Document needed'),{target:{value:'Bank statement'}});
  fireEvent.change(screen.getByLabelText('Party'),{target:{value:'party:co1'}});
  fireEvent.change(screen.getByLabelText('Due date'),{target:{value:'2027-01-02T10:00'}});
  fireEvent.change(screen.getByLabelText('Reason'),{target:{value:'Need updated statement'}});
  fireEvent.click(screen.getByRole('button',{name:'Raise document query'}));
  await waitFor(()=>expect(onRequest).toHaveBeenCalledWith(expect.objectContaining({linked_field:'document-party-ref:party:co1',query_text:'Need updated statement',subject:'Document request: Bank statement'})));
});
