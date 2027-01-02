// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import PostSanctionWorkspace from './PostSanctionWorkspace';

afterEach(cleanup);
const description=control=>control.getAttribute('aria-describedby')?.split(/\s+/).map(id=>document.getElementById(id)?.textContent).join(' ');
const terms={amount:'450000',tenure_months:24,annual_interest_rate:'24'};
const decision={id:19,approval_type:'SANCTION',status:'PENDING',maker_id:11,proposed:terms};
const base={application_id:13,application_number:'HYDERABAD-PL-1',branch_id:5,actor_id:11,roles:['SANCTION'],
  stage:'Sanction',sub_stage:'Sanction Decision',status:'Pending Review',approved_credit_terms:terms,
  state:{step_state:{}},approvals:[],flow:{stages:[{label:'Sanction',steps:[
    {label:'Sanction Decision',owner_role:'SANCTION'}, {label:'Sanction Order + KFS',owner_role:'SANCTION'},
    {label:'Customer Acceptance',owner_role:'SANCTION'}]}]}};
function workspace(record,step='Sanction Decision',onNavigateStep=vi.fn()){
  const request=vi.fn(async(path,payload)=>{
    if(payload)return {status:'APPROVED'};
    if(path.includes('consolidated-readiness'))return {ready:true,execution_enabled:true,message:'Ready to issue'};
    if(path.endsWith('/options'))return {sanction_reasons:[{code:'INVALID',label:'Invalid'}]};
    return record;
  });
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step={step} session={{role_codes:['SANCTION']}} onNavigateStep={onNavigateStep}/>);
  return request;
}
describe('Sanction workflow',()=>{
  it('shows immutable Credit approved terms and submits only remarks',async()=>{
    const request=workspace(base);
    await screen.findByText('Final Credit-approved terms');
    expect(screen.getByLabelText('Approved amount').readOnly).toBe(true);
    expect(screen.getByLabelText('Tenure (months)').value).toBe('24');
    const button=screen.getByRole('button',{name:'Submit sanction for checker'});
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Terms reviewed'}});
    fireEvent.click(button);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction',{remarks:'Terms reviewed'},'POST'));
  });
  it('shows pending checker to maker and prevents self-approval',async()=>{
    workspace({...base,approvals:[decision]});
    await screen.findByText(/A different authorized Sanction checker must approve/);
    expect(screen.queryByRole('button',{name:'Approve sanction'})).toBeNull();
    expect(screen.queryByRole('button',{name:'Submit sanction for checker'})).toBeNull();
  });
  it('allows a separate branch-authorized checker to approve the pending request',async()=>{
    const request=workspace({...base,actor_id:12,approvals:[decision]});
    await screen.findByText('Sanction checker review');
    fireEvent.change(screen.getByLabelText('Decision remarks'),{target:{value:'Verified terms'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve sanction'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/19/decision',{decision:'APPROVE',comment:'Verified terms'},'POST'));
  });
  it('does not allow a user without the branch role to approve',async()=>{
    workspace({...base,roles:['SUPER_ADMIN'],approvals:[decision],actor_id:12});
    await screen.findByText('Read-only view');
    expect(screen.queryByRole('button',{name:'Approve sanction'})).toBeNull();
  });
  const issuedDocs=[
    {id:51,category:'SANCTION_ORDER',file_name:'order-en.pdf',sha256:'order-en'},
    {id:52,category:'SANCTION_ORDER',file_name:'order-te.pdf',sha256:'order-te'},
    {id:53,category:'KFS',file_name:'kfs-en.pdf',sha256:'kfs-en'},
    {id:54,category:'KFS',file_name:'kfs-te.pdf',sha256:'kfs-te'}];
  const issued={...base,sub_stage:'Customer Acceptance',issued_sanction_documents:issuedDocs,
    state:{sanction:{...terms,valid_until:'2099-01-01'},documents:issuedDocs}};
  it('shows separate PDFs, preview and explicit review before acceptance',async()=>{
    const request=workspace(issued,'Sanction Order + KFS');
    await screen.findByRole('heading',{name:'Issued Sanction Order and KFS'});
    expect(screen.queryByRole('button',{name:'Submit sanction for checker'})).toBeNull();
    expect(screen.getAllByRole('link',{name:'Download'})[2].getAttribute('href')).toBe('/api/branches/5/cases/HYDERABAD-PL-1/documents/53/download');
    fireEvent.click(screen.getAllByRole('button',{name:'Preview PDF'})[2]);
    expect(screen.getByTitle('Preview kfs-en.pdf').getAttribute('src')).toContain('/53/download');
    const verify=screen.getByRole('button',{name:'Verify Sanction Order & KFS'});
    expect(verify.disabled).toBe(true);
    expect(screen.getByRole('button',{name:'Open Customer Acceptance'}).disabled).toBe(true);
    for(const checkbox of screen.getAllByRole('checkbox'))fireEvent.click(checkbox);
    fireEvent.change(screen.getByLabelText('Verification remarks'),{target:{value:'All four PDFs checked'}});
    fireEvent.click(verify);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/review',
      {documents:{51:'order-en',52:'order-te',53:'kfs-en',54:'kfs-te'},remarks:'All four PDFs checked'},'POST'));
  });
  it('uses branch-scoped Sanction acceptance access even for legacy OPS workflow ownership', async()=>{
    const flow={stages:[{label:'Sanction',steps:[
      {label:'Sanction Decision',owner_role:'SANCTION'},
      {label:'Sanction Order + KFS',owner_role:'SANCTION'},
      {label:'Customer Acceptance',owner_role:'OPS'}]}]};
    const access={'los.sanction.submit':true,'los.sanction.approve':true,
      'los.sanction.single_approval':true,'los.sanction.acceptance':true};
    const request=workspace({...issued,flow,sanction_access:access,sanction_documents_reviewed:true,
      sanction_execution_configuration:{environment:'UAT',mode:'SIGNDESK',start_ready:true,configured_execution_states:['TS']}},'Customer Acceptance');
    const start=await screen.findByRole('button',{name:'Start UAT e-Stamp and e-Sign'});
    expect(screen.queryByText('Read-only view')).toBeNull();
    fireEvent.change(screen.getByLabelText('Execution state (two-letter stamp code)'),{target:{value:'TS'}});
    expect(description(start)).toMatch(/Confirm the use of test customer data/);
    fireEvent.click(screen.getByRole('checkbox',{name:/I confirm the execution state/}));
    fireEvent.click(start);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/signdesk/start',
      {document_language:'English',execution_state:'TS',confirm_uat:true},'POST'));
  });
  it('keeps verification and acceptance locked when the branch grant is explicitly denied', async()=>{
    workspace({...issued,sanction_access:{'los.sanction.acceptance':false},sanction_documents_reviewed:true},'Sanction Order + KFS');
    expect((await screen.findByRole('button',{name:'Open Customer Acceptance'})).disabled).toBe(true);
    expect(screen.getByText('Read-only view')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Verify Sanction Order & KFS'})).toBeNull();
  });
  it('allows navigation after saved verification, without reapproving sanction',async()=>{
    const navigate=vi.fn();
    workspace({...issued,sanction_documents_reviewed:true},'Sanction Order + KFS',navigate);
    fireEvent.click(await screen.findByRole('button',{name:'Open Customer Acceptance'}));
    expect(navigate).toHaveBeenCalledWith('Customer Acceptance');
  });
  it('blocks customer acceptance until document review is saved',async()=>{
    workspace(issued,'Customer Acceptance');
    await screen.findByText('Document verification pending');
    expect(screen.getByRole('button',{name:'Record acceptance and lock KFS fees'}).disabled).toBe(true);
    expect(screen.queryByRole('heading',{name:'Issued Sanction Order and KFS'})).toBeNull();
  });
  it('blocks live e-sign when vendor contract is not configured',async()=>{
    workspace({...issued,sanction_documents_reviewed:true,sanction_execution_configuration:{environment:'UAT',mode:'SIGNDESK',ready:false,message:'Vendor contract required'}},'Customer Acceptance');
    await screen.findByText('Vendor contract required');
    expect(screen.getByRole('button',{name:'Record acceptance and lock KFS fees'}).disabled).toBe(true);
    expect(screen.getAllByRole('link',{name:'View reviewed PDF'})).toHaveLength(2);
  });
  it('shows incomplete configuration and a disabled UAT action rather than hiding it',async()=>{
    const request=workspace({...issued,sanction_documents_reviewed:true,sanction_execution_configuration:{
      environment:'UAT',mode:'SIGNDESK',ready:false,start_ready:false,configured_execution_states:[],
      configuration_checks:[
        {name:'SIGNDESK_UAT_ESIGN_REQUEST_URL',status:'INVALID',detail:'Expected documented UAT endpoint'},
        {name:'SIGNDESK_UAT_COMPANY_JSON',status:'MISSING',detail:'Approved first party address'},
        {name:'SIGNDESK_UAT_KFS_CATEGORIES_JSON',status:'MISSING',detail:'Approved vendor article codes'},
        {name:'SIGNDESK_UAT_SIGNATURE_POSITIONS_JSON',status:'MISSING',detail:'Last-page coordinates'}
      ]}},'Customer Acceptance');
    const start=await screen.findByRole('button',{name:'Start UAT e-Stamp and e-Sign'});
    expect(start.disabled).toBe(true);
    expect(description(start)).toMatch(/SignDesk UAT configuration is not ready/);
    expect(description(screen.getByLabelText('Execution state (two-letter stamp code)'))).toMatch(/SignDesk UAT configuration is not ready/);
    expect(screen.getByRole('list',{name:'SignDesk configuration checks'})).toBeTruthy();
    expect(screen.getByText('SIGNDESK_UAT_ESIGN_REQUEST_URL')).toBeTruthy();
    expect(screen.getByText('SIGNDESK_UAT_COMPANY_JSON')).toBeTruthy();
    expect(screen.getByLabelText('Execution state (two-letter stamp code)').disabled).toBe(true);
    fireEvent.click(start);
    expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
    fireEvent.click(screen.getByRole('button',{name:'Refresh configuration'}));
    await waitFor(()=>expect(request.mock.calls.filter(call=>call[0]==='/los/post-sanction/cases/13').length).toBeGreaterThan(1));
  });
  it('starts UAT only after state and confirmation, without recording acceptance',async()=>{
    const request=workspace({...issued,sanction_documents_reviewed:true,sanction_execution_configuration:{environment:'UAT',mode:'SIGNDESK',ready:false,start_ready:true,configured_execution_states:['TS'],message:'UAT configured'}},'Customer Acceptance');
    const start=await screen.findByRole('button',{name:'Start UAT e-Stamp and e-Sign'});
    expect(start.disabled).toBe(true);
    expect(description(start)).toMatch(/Select an approved execution state/);
    expect(screen.queryByRole('option',{name:'AP'})).toBeNull();
    fireEvent.change(screen.getByLabelText('Execution state (two-letter stamp code)'),{target:{value:'TS'}});
    fireEvent.click(screen.getByRole('checkbox',{name:/I confirm the execution state/}));
    expect(start.disabled).toBe(false);
    expect(description(start)).toBeUndefined();
    fireEvent.click(start);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/signdesk/start',{document_language:'English',execution_state:'TS',confirm_uat:true},'POST'));
    expect(screen.getByRole('button',{name:'Record acceptance and lock KFS fees'}).disabled).toBe(true);
  });
  it('keeps pending provider references visible even when credentials are unavailable',async()=>{
    workspace({...issued,sanction_documents_reviewed:true,
      sanction_execution_configuration:{environment:'UAT',mode:'DISABLED',ready:false,start_ready:false,message:'UAT not configured'},
      state:{...issued.state,sanction:{...issued.state.sanction,signdesk_execution:{status:'SIGN_RECONCILE',
        reference:'REF',stamp_reference:'REF-STAMP',sign_reference:'REF-SIGN',language:'English',execution_state:'TS',stamped_sha256:'hash'}}}},'Customer Acceptance');
    await screen.findByText('Sign reference: REF-SIGN');
    expect(screen.getByLabelText('Acceptance mode').disabled).toBe(true);
    expect(screen.getByRole('button',{name:'Start UAT e-Stamp and e-Sign'}).disabled).toBe(true);
    expect(screen.getByRole('button',{name:'Record acceptance and lock KFS fees'}).disabled).toBe(true);
    expect(screen.getByRole('link',{name:'Download UAT stamped KFS'})).toBeTruthy();
    expect(screen.getByText(/Do not submit a duplicate request/)).toBeTruthy();
  });
  it('requires explicit mock confirmation and executes only the selected language pair',async()=>{
    const request=workspace({...issued,sanction_documents_reviewed:true,sanction_execution_configuration:{environment:'LOCAL',mode:'MOCK',ready:true,message:'Test only'}},'Customer Acceptance');
    const action=await screen.findByRole('button',{name:'Simulate e-stamp and e-sign for both PDFs'});
    expect(action.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Customer document language'),{target:{value:'Telugu'}});
    expect(screen.getAllByRole('link',{name:'View reviewed PDF'}).map(link=>link.getAttribute('href'))).toEqual(['/api/branches/5/cases/HYDERABAD-PL-1/documents/52/download','/api/branches/5/cases/HYDERABAD-PL-1/documents/54/download']);
    fireEvent.click(screen.getByRole('checkbox',{name:/I understand this is a test simulation/}));
    expect(action.disabled).toBe(false);
    fireEvent.click(action);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/acceptance',expect.objectContaining({mode:'ESIGN',document_language:'Telugu',confirm_mock:true}),'POST'));
  });
  it('blocks submission if Credit approval is missing',async()=>{
    workspace({...base,approved_credit_terms:null,approved_credit_error:'Approved Credit Approval is required before sanction'});
    await screen.findByRole('alert');
    fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Reviewed'}});
    expect(screen.getByRole('button',{name:'Submit sanction for checker'}).disabled).toBe(true);
  });
});

describe('Single sanction approval',()=>{
  const access={'los.sanction.submit':true,'los.sanction.approve':true,'los.sanction.single_approval':true,'los.sanction.acceptance':true};
  it('can issue sanction in one action using an explicitly granted Single Approval role',async()=>{
    const request=workspace({...base,sanction_access:access});
    await screen.findByText('Single Approval');
    fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Reviewed approved terms'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve & issue sanction'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction',{remarks:'Reviewed approved terms',single_approval:true},'POST'));
  });
  it('can complete an already pending request after the Single Approval grant',async()=>{
    const request=workspace({...base,sanction_access:access,approvals:[decision]});
    await screen.findByText('Pending approval');
    fireEvent.change(screen.getByLabelText('Decision remarks'),{target:{value:'Reviewed approved terms'}});
    fireEvent.click(screen.getByRole('button',{name:'Approve sanction'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/19/decision',{decision:'APPROVE',comment:'Reviewed approved terms'},'POST'));
  });
  it('does not offer approval if role permission is revoked',async()=>{
    workspace({...base,sanction_access:{...access,'los.sanction.approve':false,'los.sanction.single_approval':false},approvals:[decision],actor_id:12});
    await screen.findByText(/does not have approval permission/);
    expect(screen.queryByRole('button',{name:'Approve sanction'})).toBeNull();
  });
});

it('shows only approved manifest and requires manual upload verification for each document', async()=>{
  const docs=[{id:71,category:'SANCTION_ORDER',title:'Sanction Letter',language:'English',sha256:'source1'},
    {id:72,category:'KFS',title:'Key Facts Statement (KFS)',language:'English',sha256:'source2'}];
  const copies={71:{id:81,sha256:'signed1'},72:{id:82,sha256:'signed2'}};
  const record={...base,sub_stage:'Customer Acceptance',issued_sanction_documents:docs,
    sanction_documents_reviewed:true,state:{sanction:{...terms,valid_until:'2099-01-01',
      document_mode:'APPROVED_TEMPLATES',document_language:'English',manual_signed_documents:copies}}};
  const request=workspace(record,'Customer Acceptance');
  await screen.findByLabelText('Acceptance mode');
  fireEvent.change(screen.getByLabelText('Acceptance mode'),{target:{value:'SIGNED_COPY'}});
  expect(screen.getByText('Key Facts Statement (KFS)')).toBeTruthy();
  expect(screen.getByRole('link',{name:'Download Sanction Order PDF'})).toBeTruthy();
  expect(screen.getByRole('link',{name:'Download KFS PDF'})).toBeTruthy();
  expect(screen.queryByLabelText('Verified document ID')).toBeNull();
  const button=screen.getByRole('button',{name:'Verify signed documents & move to Post-Ops'});
  expect(button.disabled).toBe(true);
  expect(document.getElementById(button.getAttribute('aria-describedby')).textContent).toMatch(/Confirm each uploaded signed PDF/);
  const checks=screen.getAllByLabelText(/I compared the original/);
  fireEvent.click(checks[0]);
  expect(button.disabled).toBe(true);
  fireEvent.click(checks[1]);
  expect(button.disabled).toBe(false);
  expect(button.hasAttribute('aria-describedby')).toBe(false);
  fireEvent.click(button);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/acceptance',
    expect.objectContaining({mode:'SIGNED_COPY',confirm_manual:true,document_language:'English',verified_signed_documents:{81:'signed1',82:'signed2'}}),'POST'));
});

it('automatically loads per-signer links for manual sharing without claiming completion',async()=>{
  const docs=[{id:71,category:'SANCTION_TEMPLATE',title:'MITC',language:'English',sha256:'source'}];
  const record={...base,sub_stage:'Customer Acceptance',issued_sanction_documents:docs,sanction_documents_reviewed:true,
    sanction_execution_configuration:{environment:'UAT',mode:'SIGNDESK',start_ready:true,requires_stamp:false},
    state:{sanction:{...terms,valid_until:'2099-01-01',document_mode:'APPROVED_TEMPLATES',document_language:'English',
      signdesk_execution:{status:'SIGNING_PENDING',docket_id:'test-docket',reference:'ref',language:'English'}}}};
  const links={status:'SIGNING_PENDING',signers:[
    {signer_ref_id:'DOC-71-BORROWER',reference_doc_id:'DOC-71',signer_id:'a',invitation_link:'https://example.invalid/a'},
    {signer_ref_id:'DOC-71-CO_BORROWER',reference_doc_id:'DOC-71',signer_id:'b',invitation_link:'https://example.invalid/b'},
    {signer_ref_id:'DOC-71-GUARANTOR',reference_doc_id:'DOC-71',signer_id:'c'}]};
  const request=vi.fn(async path=>path.endsWith('/invitations')?links:path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Customer Acceptance" session={{role_codes:['SANCTION']}}/>);
  const link=await screen.findByLabelText('Applicant signing link DOC-71');
  expect(link.value).toBe('https://example.invalid/a');
  expect(screen.getByLabelText('Co-applicant signing link DOC-71').value).toBe('https://example.invalid/b');
  expect(screen.getAllByRole('button',{name:'Copy signer link'})).toHaveLength(2);
  expect(screen.getByText(/No link returned by SignDesk/)).toBeTruthy();
  expect(screen.getByRole('button',{name:'Record acceptance and lock KFS fees'}).disabled).toBe(true);
  expect(screen.queryByLabelText(/Execution state/)).toBeNull();
});

it('allows a Post-Ops officer to continue with a manually signed agreement without live eSign',async()=>{
  const record={...base,stage:'Post-Ops',sub_stage:'eSign',roles:['POSTOPS'],flow:{stages:[{label:'Post-Ops',steps:[{label:'eSign',owner_role:'POSTOPS'}]}]},
    state:{agreement:{document:{id:80,sha256:'original',file_name:'agreement.pdf'}}},sanction_execution_configuration:{ready:false}};
  const request=vi.fn(async(path,payload)=>payload?{status:'SUCCESS'}:path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eSign" session={{role_codes:['POSTOPS']}}/>);
  const upload=await screen.findByLabelText('Signed agreement PDF');
  expect(description(screen.getByLabelText(/I reviewed the signed agreement/))).toMatch(/Select the signed agreement PDF/);
  const button=screen.getByRole('button',{name:'Verify signed agreement & continue to eNACH'});
  expect(button.disabled).toBe(true);
  const file=new File(['test'],'signed.pdf',{type:'application/pdf'});
  fireEvent.change(upload,{target:{files:[file]}});
  fireEvent.click(screen.getByLabelText(/I reviewed the signed agreement/));
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/agreement/signed-copy?source_sha256=original&confirm_manual=true',expect.any(FormData),'POST'));
});

it('allows authorized recovery of a missing original from an identical backup', async()=>{
  const docs=[{id:71,category:'SANCTION_ORDER',title:'Sanction Letter',language:'English',sha256:'order'},
    {id:72,category:'KFS',title:'KFS',language:'English',sha256:'kfs'}];
  const record={...base,sub_stage:'Customer Acceptance',issued_sanction_documents:docs,sanction_documents_reviewed:true,
    state:{sanction:{...terms,valid_until:'2099-01-01',document_mode:'APPROVED_TEMPLATES',document_language:'English'}}};
  const request=workspace(record,'Sanction Order + KFS');
  fireEvent.click((await screen.findAllByRole('button',{name:'Restore original from backup'}))[0]);
  const backup=new File(['%PDF-test'],'backup.pdf',{type:'application/pdf'});
  fireEvent.change(screen.getByLabelText('Original backup PDF'),{target:{files:[backup]}});
  const restore=screen.getByRole('button',{name:'Restore identical original'});
  expect(restore.disabled).toBe(true);
  expect(description(restore)).toMatch(/Enter a restoration reason/);
  fireEvent.change(screen.getByLabelText('Restoration reason'),{target:{value:'Restore original backup'}});
  fireEvent.click(restore);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/71/restore-original',expect.any(FormData),'POST'));
  const sent=request.mock.calls.find(call=>call[0].endsWith('/restore-original'))[1];
  expect(sent.get('file')).toBe(backup);
  expect(sent.get('reason')).toBe('Restore original backup');
});

it('imports two externally approved originals with a reference and explicit confirmation', async()=>{
  const record={...base,sub_stage:'Customer Acceptance',issued_sanction_documents:[{id:71,category:'SANCTION_ORDER',sha256:'order'},{id:72,category:'KFS',sha256:'kfs'}],sanction_documents_reviewed:false,
    state:{sanction:{...terms,valid_until:'2099-01-01',document_mode:'APPROVED_TEMPLATES'}}};
  const request=workspace(record,'Sanction Order + KFS');
  fireEvent.click(await screen.findByText('Upload externally approved original PDFs (manual signing)'));
  const order=new File(['%PDF-order'],'order.pdf',{type:'application/pdf'});
  const kfs=new File(['%PDF-kfs'],'kfs.pdf',{type:'application/pdf'});
  fireEvent.change(screen.getByLabelText('External Sanction Order PDF'),{target:{files:[order]}});
  fireEvent.change(screen.getByLabelText('External KFS PDF'),{target:{files:[kfs]}});
  fireEvent.change(screen.getByLabelText('Company approval reference'),{target:{value:'APPROVAL-123'}});
  fireEvent.change(screen.getByLabelText('Import reason'),{target:{value:'Missing originals'}});
  const button=screen.getByRole('button',{name:'Import original PDF pair'});
  expect(button.disabled).toBe(true);
  expect(description(button)).toMatch(/Confirm the company-approved unsigned documents/);
  fireEvent.click(screen.getByLabelText(/I confirm these are the company-approved unsigned documents/));
  expect(description(button)).toBeUndefined();
  fireEvent.click(button);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/import-originals',expect.any(FormData),'POST'));
  const sent=request.mock.calls.find(call=>call[0].endsWith('/import-originals'))[1];
  expect(sent.get('sanction_order')).toBe(order);
  expect(sent.get('kfs')).toBe(kfs);
  expect(sent.get('approval_reference')).toBe('APPROVAL-123');
  expect(sent.get('confirm_approved')).toBe('true');
});

describe('Post-Ops step-specific views',()=>{
  const steps=['Agreement Generation','Agreement Verification','eSign','eNACH Mandate','Pre-disbursement Clearance'];
  const originals=[
    {id:30,category:'SANCTION_ORDER',file_name:'order-v1-EN.pdf'},
    {id:31,category:'SANCTION_ORDER',file_name:'order-v2-TE.pdf'},
    {id:32,category:'KFS',file_name:'kfs-v1-EN.pdf'},
    {id:33,category:'KFS',file_name:'kfs-v2-TE.pdf'}];
  const record={...base,stage:'Post-Ops',sub_stage:'Agreement Generation',status:'In Progress',
    issued_sanction_documents:originals,flow:{stages:[{label:'Post-Ops',steps:steps.map(label=>({label,owner_role:'OPS'}))}]},
    state:{documents:originals,sanction:{customer_acceptance:{document_language:'English',signed_documents:[{id:40,source_document_id:30},{id:41,source_document_id:32}]}},step_state:{}}};
  it('shows only the accepted pair as active and distinct read-only content on every step',async()=>{
    const request=vi.fn(async(path)=>path.endsWith('/options')?{}:record);
    const props={request,applicationId:13,stage:'Post-Ops',session:{role_codes:['SANCTION']}};
    const {rerender}=render(<PostSanctionWorkspace {...props} step={steps[0]}/>);
    await screen.findByText('Read-only view');
    expect(screen.getAllByRole('link',{name:'Original PDF'})).toHaveLength(2);
    expect(screen.getAllByRole('link',{name:'Signed PDF'})).toHaveLength(2);
    expect(screen.getByText('Earlier / alternate-language sanction PDFs (2)')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Generate agreement PDF'})).toBeNull();
    const headings=['Agreement verification checklist','Agreement signing','eNACH mandate','Clearance readiness'];
    for(let i=1;i<steps.length;i++){
      rerender(<PostSanctionWorkspace {...props} step={steps[i]}/>);
      await screen.findByRole('heading',{name:headings[i-1]});
      expect(screen.queryByText('Accepted Sanction documents')).toBeNull();
      expect(screen.queryByRole('button',{name:'Register mandate'})).toBeNull();
    }
  });
  it('only enables current Post-Ops step for assigned owner and uses configured checks',async()=>{
    const detail={...record,roles:['OPS'],sub_stage:'Agreement Verification',settings:{agreement_verification_checks:['custom_review']},state:{...record.state,agreement:{document:{id:60}}}};
    const request=vi.fn(async(path,payload)=>payload?{status:'VERIFIED'}:path.endsWith('/options')?{}:detail);
    render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Agreement Verification" session={{role_codes:['OPS']}}/>);
    const checkbox=await screen.findByRole('checkbox',{name:'custom review'});
    const button=screen.getByRole('button',{name:'Verify agreement'});
    expect(button.disabled).toBe(true);
    fireEvent.click(checkbox);
    fireEvent.click(button);
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/agreement/verify',expect.objectContaining({checks:{custom_review:true}}),'POST'));
  });
});

it('blocks agreement generation before readiness and enables it only after refresh succeeds',async()=>{
  const record={...base,roles:['OPS'],stage:'Post-Ops',sub_stage:'Agreement Generation',
    flow:{stages:[{label:'Post-Ops',steps:[{label:'Agreement Generation',owner_role:'OPS'}]}]},
    state:{sanction:{customer_acceptance:{document_language:'English'}},step_state:{}}};
  let ready=false;
  const request=vi.fn(async(path,payload)=>payload?{status:'GENERATED'}:path.endsWith('/options')?{}:
    path.endsWith('/agreement/readiness')?ready?{ready:true,language:'English',templates:[{id:5,title:'Loan Agreement',version:1}]}:{ready:false,message:'No applicable approved PDF mapping'}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Agreement Generation" session={{role_codes:['OPS']}}/>);
  await screen.findByText('No applicable approved PDF mapping');
  const button=screen.getByRole('button',{name:'Generate agreement PDF'});
  expect(button.disabled).toBe(true);
  expect(description(button)).toMatch(/No applicable approved PDF mapping/);
  ready=true;
  fireEvent.click(screen.getByRole('button',{name:'Refresh readiness'}));
  await screen.findByText('Loan Agreement · v1');
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/agreement/generate',{},'POST'));
});

it('requires every configured KFS signer in local simulation and does not show KFS stamping',async()=>{
  const record={...base,stage:'Sanction',sub_stage:'Customer Acceptance',status:'In Progress',
    issued_sanction_documents:[{id:88,category:'KFS',title:'Key Facts Statement',language:'English',sha256:'hash',
      signing_method:'DIGITAL',estamp:false,signer_roles:['borrower','co_borrower']}],
    state:{sanction:{document_mode:'CONFIGURED_TEMPLATES',document_language:'English',valid_until:'2099-01-01'}},
    sanction_documents_reviewed:true,sanction_execution_configuration:{environment:'LOCAL',mode:'MOCK',ready:true,requires_stamp:false}};
  const request=workspace(record,'Customer Acceptance');
  const complete=await screen.findByRole('button',{name:'Complete test signatures and move to Post-Ops'});
  expect(complete.disabled).toBe(true);
  expect(screen.queryByText('E-stamp first, then e-sign')).toBeNull();
  fireEvent.click(screen.getByRole('checkbox',{name:/I understand this is a test simulation/}));
  fireEvent.click(screen.getByRole('checkbox',{name:/Simulate test signature: Key Facts Statement · borrower$/}));
  expect(complete.disabled).toBe(true);
  fireEvent.click(screen.getByRole('checkbox',{name:/Simulate test signature: Key Facts Statement · co borrower/}));
  expect(complete.disabled).toBe(false);
  fireEvent.click(complete);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/acceptance',
    expect.objectContaining({confirmed_mock_signers:['88:borrower','88:co_borrower']}),'POST'));
});

it('requires each configured signer and physical stamp before uploading a signed Post-Ops document',async()=>{
  const doc={id:80,sha256:'original',title:'Consolidated loan document',signers:['borrower','company'],estamp:true,signing_method:'BOTH'};
  const record={...base,stage:'Post-Ops',sub_stage:'eSign',roles:['POSTOPS'],flow:{stages:[{label:'Post-Ops',steps:[{label:'eSign',owner_role:'POSTOPS'}]}]},
    state:{agreement:{document:doc,configured_documents:[doc]}},sanction_execution_configuration:{ready:false}};
  const request=vi.fn(async(path,payload)=>payload?{status:'SUCCESS'}:path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eSign" session={{role_codes:['POSTOPS']}}/>);
  const upload=await screen.findByLabelText('Signed PDF');
  const button=screen.getByRole('button',{name:'Verify signed PDF'});
  expect(description(button)).toMatch(/Select the signed PDF/);
  fireEvent.change(upload,{target:{files:[new File(['test'],'signed.pdf',{type:'application/pdf'})]}});
  fireEvent.click(screen.getByLabelText('Verified signature: borrower'));
  fireEvent.click(screen.getByLabelText('Verified physical stamp evidence'));
  expect(button.disabled).toBe(true);
  expect(description(button)).toMatch(/Confirm every required signer/);
  fireEvent.click(screen.getByLabelText('Verified signature: company'));
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/agreement/documents/80/manual',expect.any(FormData),'POST'));
  const body=request.mock.calls.find(([path])=>path.endsWith('/80/manual'))[1];
  expect(body.getAll('confirmed_signers')).toEqual(['borrower','company']);
  expect(body.get('confirm_stamp')).toBe('true');
});

it('keeps a pending eNACH fallback read-only for its maker',async()=>{
  const record={...base,actor_id:8,stage:'Post-Ops',sub_stage:'eNACH Mandate',roles:['POSTOPS'],flow:{stages:[{label:'Post-Ops',steps:[{label:'eNACH Mandate',owner_role:'POSTOPS'}]}]},
    state:{agreement:{schedule:{emi:'879.16'}},enach:{status:'FAILED'},fallback_payment:{mode:'PDC',status:'PENDING',maker_id:8}},enach_configuration:{mock_ready:true}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eNACH Mandate" session={{role_codes:['POSTOPS']}}/>);
  fireEvent.change(await screen.findByLabelText('Decision remarks'),{target:{value:'Review evidence'}});
  expect(screen.getByRole('button',{name:'Approve fallback'}).disabled).toBe(true);
  expect(screen.getByRole('button',{name:'Reject fallback'}).disabled).toBe(true);
});

it('allows a different officer to reject but not approve an old unbound fallback',async()=>{
  const record={...base,actor_id:9,assignee_user_id:8,stage:'Post-Ops',sub_stage:'eNACH Mandate',roles:['POSTOPS'],flow:{stages:[{label:'Post-Ops',steps:[{label:'eNACH Mandate',owner_role:'POSTOPS'}]}]},
    state:{sanction:{workflow_owner_id:8},agreement:{schedule:{emi:'879.16'}},esign:{status:'SUCCESS'},enach:{status:'FAILED'},fallback_payment:{mode:'PDC',status:'PENDING',maker_id:8}},enach_configuration:{mock_ready:true}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eNACH Mandate" session={{role_codes:['POSTOPS']}}/>);
  fireEvent.change(await screen.findByLabelText('Decision remarks'),{target:{value:'Review evidence'}});
  const approve=screen.getByRole('button',{name:'Approve fallback'});
  expect(approve.disabled).toBe(true);
  expect(description(approve)).toMatch(/Reject the old unbound fallback/);
  expect(screen.getByRole('button',{name:'Reject fallback'}).disabled).toBe(false);
});

it('never offers another payout when the existing test payout is uncertain',async()=>{
  const record={...base,actor_id:8,assignee_user_id:8,stage:'Disbursal',sub_stage:'Payout (UTR)',roles:['POSTOPS'],
    flow:{stages:[{label:'Disbursal',steps:[{label:'Payout (UTR)',owner_role:'POSTOPS'}]}]},
    state:{sanction:{workflow_owner_id:8},payout:{status:'TIMEOUT'},disbursement_request:{amount:9900,payment_mode:'NEFT'}},
    payout_configuration:{mock_ready:true}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Disbursal" step="Payout (UTR)" session={{role_codes:['POSTOPS']}}/>);
  expect((await screen.findByRole('button',{name:'Execute test payout'})).disabled).toBe(true);
  expect(screen.getByText(/Reconciliation is required/)).toBeTruthy();
});


it('shows accepted sanction evidence and does not ask for agreement signatures before signing',async()=>{
  const record={...base,stage:'Post-Ops',sub_stage:'Agreement Verification',roles:['POSTOPS'],
    flow:{stages:[{label:'Post-Ops',steps:[{label:'Agreement Verification',owner_role:'POSTOPS'}]}]},
    settings:{agreement_verification_checks:['sanction_terms','signatures']},
    state:{agreement:{document:{id:55},configured_documents:[{id:55,title:'Agreement'}]}}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Agreement Verification" session={{role_codes:['POSTOPS']}}/>);
  await screen.findByRole('checkbox',{name:'Accepted Sanction evidence verified'});
  expect(screen.queryByText('Required signatures verified')).toBeNull();
  expect(screen.getByRole('checkbox',{name:'All parties match'})).toBeTruthy();
  expect(screen.getByRole('checkbox',{name:'Repayment schedule matches'})).toBeTruthy();
});

it('requires hash-bound uploader attestation before enabling manual Sanction upload',async()=>{
  const documents=[{id:51,category:'SANCTION_ORDER',file_name:'order.pdf',sha256:'order-hash',language:'English'},
    {id:52,category:'KFS',file_name:'kfs.pdf',sha256:'kfs-hash',language:'English'}];
  const record={...base,sub_stage:'Customer Acceptance',issued_sanction_documents:documents,
    sanction_documents_reviewed:true,state:{sanction:{...terms,valid_until:'2099-01-01',
      document_mode:'APPROVED_TEMPLATES',document_language:'English'},documents}};
  const request=vi.fn(async(path,payload)=>payload?{next_stage:'Post-Ops'}:path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Customer Acceptance" session={{role_codes:['SANCTION']}}/>);
  await screen.findByText('Record customer acceptance');
  const select=screen.getByLabelText('Acceptance mode');
  fireEvent.change(select,{target:{value:'SIGNED_COPY'}});
  const uploads=screen.getAllByLabelText('Upload signed PDF');
  expect(uploads[0].disabled).toBe(true);
  expect(document.getElementById(uploads[0].getAttribute('aria-describedby')).textContent).toMatch(/Confirm the signed copy/);
  expect(uploads[0].getAttribute('aria-describedby')).not.toBe(uploads[1].getAttribute('aria-describedby'));
  const verify=screen.getByRole('button',{name:'Verify signed documents & move to Post-Ops'});
  expect(verify.disabled).toBe(true);
  expect(document.getElementById(verify.getAttribute('aria-describedby')).textContent).toMatch(/Upload every required signed PDF/);
  fireEvent.click(screen.getAllByLabelText(/I have compared the signed PDF/)[0]);
  expect(uploads[0].disabled).toBe(false);
  expect(uploads[0].hasAttribute('aria-describedby')).toBe(false);
  expect(uploads[1].disabled).toBe(true);
  fireEvent.change(uploads[0],{target:{files:[new File(['pdf'],'signed.pdf',{type:'application/pdf'})]}});
  await waitFor(()=>expect(request).toHaveBeenCalledWith(expect.stringContaining('/51/signed-copy'),expect.any(FormData),'POST'));
  const form=request.mock.calls.find(([path])=>path.includes('/51/signed-copy'))[1];
  expect(form.get('confirm_upload')).toBe('true');
  expect(form.get('original_sha256')).toBe('order-hash');
});


it('renders a consolidated review PDF without issuing or advancing the case',async()=>{
  const record={...base,sub_stage:'Customer Acceptance',status:'In Progress',
    state:{sanction:{document_language:'English',valid_until:'2099-01-01'}},sanction_access:{'los.sanction.acceptance':true}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:
    path.includes('consolidated-readiness')?{ready:true,execution_enabled:false,message:'Sections ready for review',execution_blockers:['Confirm insured parties'],slots:[{name:'agreement',sections:[{template_id:1,name:'Agreement section'}],signers:[{key:'borrower',role:'Borrower',name:'Sample Applicant'},{key:'co_applicants:2',role:'Co-applicant',name:'Sample Co-applicant'}],stamp_rule:{state_code:'TS',required:true,amount:'50.00'}}]}:
    path.includes('consolidated-preview')?{review_only:true,pdf_base64:btoa('%PDF-test'),file_name:'REVIEW-ONLY-agreement-English.pdf',page_count:1,sha256:'abc'}:record);
  const create=vi.fn(()=> 'blob:review-only'),revoke=vi.fn();
  const oldCreate=URL.createObjectURL,oldRevoke=URL.revokeObjectURL;
  URL.createObjectURL=create;URL.revokeObjectURL=revoke;
  try{
    render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Sanction Order + KFS" session={{role_codes:['SANCTION']}}/>);
    fireEvent.click(await screen.findByRole('button',{name:'Check consolidated pack'}));
    expect(await screen.findByText('Confirm insured parties')).toBeTruthy();
    expect(description(screen.getByRole('button',{name:'Generate final documents'}))).toMatch(/Final issuance is blocked/);
    expect(screen.getByText('Borrower: Sample Applicant')).toBeTruthy();
    expect(screen.getByText('Co-applicant: Sample Co-applicant')).toBeTruthy();
    expect(screen.getByText('Approved stamp duty: ₹50.00 (TS)')).toBeTruthy();
    fireEvent.click(await screen.findByRole('button',{name:'Render agreement review PDF'}));
    expect(await screen.findByText('Review copy only · 1 pages')).toBeTruthy();
    expect(screen.getByRole('link',{name:'Download review PDF'}).getAttribute('download')).toBe('REVIEW-ONLY-agreement-English.pdf');
    expect(request.mock.calls.every(call=>call.length===1)).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:'Close review PDF'}));
    expect(revoke).toHaveBeenCalledWith('blob:review-only');
  }finally{cleanup();URL.createObjectURL=oldCreate;URL.revokeObjectURL=oldRevoke;}
});

it('issues the approved consolidated originals, not the review PDF',async()=>{
  const record={...base,product_code:'PERSONAL_EMPLOYEE',sub_stage:'Customer Acceptance',status:'In Progress',
    state:{sanction:{document_language:'English',valid_until:'2099-01-01'}},sanction_access:{'los.sanction.acceptance':true}};
  const request=vi.fn(async(path,payload)=>payload?{status:'PENDING_REVIEW'}:path.endsWith('/options')?{}:
    path.includes('consolidated-readiness')?{ready:true,execution_enabled:true,message:'Ready to issue',slots:[]}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Sanction Order + KFS" session={{role_codes:['SANCTION']}}/>);
  await waitFor(()=>expect(screen.getByRole('button',{name:'Generate Sanction Order'}).disabled).toBe(false));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Generate Sanction Order'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'Generate Sanction Order'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/consolidated-issue',
    {document_language:'English',separate_kfs:false},'POST'));
});

it('prefills masked KYC bank details and checks the same pending test mandate',async()=>{
  const record={...base,actor_id:8,assignee_user_id:8,stage:'Post-Ops',sub_stage:'eNACH Mandate',roles:['POSTOPS'],
    flow:{stages:[{label:'Post-Ops',steps:[{label:'eNACH Mandate',owner_role:'POSTOPS'}]}]},
    state:{sanction:{workflow_owner_id:8},agreement:{schedule:{emi:'879.16'}},esign:{status:'SUCCESS'}},
    enach_configuration:{mock_ready:true,live_ready:false,bank:{name:'Test Bank',last_four:'1234'}}};
  const request=vi.fn(async(path,payload)=>{
    if(path.endsWith('/options'))return {};
    if(path.endsWith('/enach')){
      record.state.enach={status:'PENDING',mandate_reference:'NACH-TEST',attempts:[{attempt:1,status:'PENDING',mandate_reference:'NACH-TEST'}]};
      return record.state.enach;
    }
    if(path.endsWith('/enach/refresh'))return record.state.enach;
    return {...record,state:{...record.state}};
  });
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eNACH Mandate" session={{role_codes:['POSTOPS']}}/>);
  expect(await screen.findByText(/Test Bank.*1234/)).toBeTruthy();
  const input=screen.getByLabelText('Test account reference');
  expect(input.value).toBe('TEST-1234');
  fireEvent.change(input,{target:{value:'TEST-9999'}});
  expect(screen.getByRole('button',{name:'Register test mandate'}).disabled).toBe(true);
  fireEvent.change(input,{target:{value:'TEST-1234'}});
  fireEvent.click(screen.getByRole('button',{name:'Register test mandate'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/enach',{account_reference:'TEST-1234',remarks:'Test only',retry:false},'POST'));
  const refresh=await screen.findByRole('button',{name:'Check test authorization status'});
  expect(screen.queryByRole('button',{name:'Register test mandate'})).toBeNull();
  fireEvent.click(refresh);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/enach/refresh',{mandate_reference:'NACH-TEST',remarks:'Check test authorization status'},'POST'));
});

it.each([['pinned',8,8],['legacy assigned',null,8],['unassigned',null,null]])('does not let another Post-Ops officer initiate a %s mandate',async(_label,pinned,assignee)=>{
  const record={...base,actor_id:9,assignee_user_id:assignee,stage:'Post-Ops',sub_stage:'eNACH Mandate',roles:['POSTOPS'],
    flow:{stages:[{label:'Post-Ops',steps:[{label:'eNACH Mandate',owner_role:'POSTOPS'}]}]},
    state:{sanction:{workflow_owner_id:pinned},agreement:{schedule:{emi:'879.16'}},esign:{status:'SUCCESS'}},
    enach_configuration:{mock_ready:true,bank:{name:'Test Bank',last_four:'1234'}}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eNACH Mandate" session={{role_codes:['POSTOPS']}}/>);
  const action=await screen.findByRole('button',{name:'Register test mandate'});
  expect(action.disabled).toBe(true);
  expect(document.getElementById(action.getAttribute('aria-describedby')).textContent).toContain('Only the assigned workflow owner');
  expect(screen.getByText(/An independent authorized officer can decide fallback/)).toBeTruthy();
});

it.each([
  ['expired',{valid_until:'2000-01-01'},true,/Sanction has expired/],
  ['unreviewed',{valid_until:'2099-01-01'},false,/Review the issued documents/],
])('explains %s manual acceptance without making a write',async(_name,extra,reviewed,reason)=>{
  const documents=[{id:51,category:'SANCTION_ORDER',sha256:'order-hash',language:'English'},
    {id:52,category:'KFS',sha256:'kfs-hash',language:'English'}];
  const request=workspace({...base,sub_stage:'Customer Acceptance',issued_sanction_documents:documents,
    sanction_documents_reviewed:reviewed,state:{sanction:{...terms,document_mode:'APPROVED_TEMPLATES',document_language:'English',...extra}}},'Customer Acceptance');
  await screen.findByText('Record customer acceptance');
  fireEvent.change(screen.getByLabelText('Acceptance mode'),{target:{value:'SIGNED_COPY'}});
  const upload=screen.getAllByLabelText('Upload signed PDF')[0];
  const verify=screen.getByRole('button',{name:'Verify signed documents & move to Post-Ops'});
  for(const control of [upload,verify]){
    expect(control.disabled).toBe(true);
    expect(document.getElementById(control.getAttribute('aria-describedby')).textContent).toMatch(reason);
  }
  expect(request.mock.calls.some(([,payload])=>payload)).toBe(false);
});

it.each([
  ['without acceptance permission',{sanction_access:{'los.sanction.acceptance':false}},/does not have permission/],
  ['different assigned employee',{actor_id:12,assignee_user_id:11},/assigned workflow owner/],
])('keeps acceptance read-only %s',async(_name,extra,reason)=>{
  const request=workspace({...base,sub_stage:'Customer Acceptance',assignee_user_id:11,state:{sanction:{...terms,workflow_owner_id:11}},...extra},'Customer Acceptance');
  await screen.findByText('Read-only view');
  expect(screen.getByText(reason)).toBeTruthy();
  expect(screen.queryByText('Record customer acceptance')).toBeNull();
  expect(screen.queryByLabelText('Upload signed PDF')).toBeNull();
  expect(request.mock.calls.some(([,payload])=>payload)).toBe(false);
});

it('explains missing physical stamp reference after attestation on consolidated manual uploads',async()=>{
  const original={id:51,title:'Agreement',category:'AGREEMENT',language:'English',sha256:'original-hash',
    signing_method:'MANUAL',signer_roles:['BORROWER'],estamp:true,stamp_rule:{amount:'50'}};
  const request=workspace({...base,sub_stage:'Customer Acceptance',issued_sanction_documents:[original],
    sanction_documents_reviewed:true,state:{sanction:{...terms,valid_until:'2099-01-01',document_mode:'CONSOLIDATED_PACK',document_language:'English'}}},'Customer Acceptance');
  await screen.findByText('Record customer acceptance');
  fireEvent.click(screen.getByLabelText(/I have compared the signed PDF/));
  const upload=screen.getByLabelText('Upload signed PDF');
  expect(upload.disabled).toBe(true);
  expect(document.getElementById(upload.getAttribute('aria-describedby')).textContent).toMatch(/verified physical stamp reference/);
  fireEvent.change(screen.getByLabelText(/Verified physical stamp reference/),{target:{value:'TEST-STAMP'}});
  expect(upload.disabled).toBe(false);
  expect(upload.hasAttribute('aria-describedby')).toBe(false);
  expect(request.mock.calls.some(([,payload])=>payload)).toBe(false);
});

it('keeps Sanction re-issue blocked until a reason is provided when signed copies exist',async()=>{
  const record={...base,sub_stage:'Customer Acceptance',
    issued_sanction_documents:[{id:71,category:'SANCTION_ORDER',sha256:'order'}],
    state:{sanction:{...terms,valid_until:'2099-01-01',manual_signed_documents:{71:{id:81,sha256:'signed'}}}}};
  const request=workspace(record,'Sanction Order + KFS');
  const issue=await screen.findByRole('button',{name:'Re-issue approved documents'});
  expect(issue.disabled).toBe(true);
  expect(description(issue)).toMatch(/Enter a re-issue reason/);
  fireEvent.change(screen.getByLabelText('Re-issue reason'),{target:{value:'Approved correction'}});
  expect(issue.disabled).toBe(false);
  expect(description(issue)).toBeUndefined();
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});

it('hides issuance and restore actions when explicit Sanction acceptance permission is denied',async()=>{
  const request=workspace({...base,sub_stage:'Customer Acceptance',sanction_access:{'los.sanction.acceptance':false},
    issued_sanction_documents:[{id:71,category:'SANCTION_ORDER',sha256:'order'}],
    state:{sanction:{...terms,valid_until:'2099-01-01'}}},'Sanction Order + KFS');
  expect(await screen.findByText('Read-only view')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Check consolidated pack'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Re-issue approved documents'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Restore original from backup'})).toBeNull();
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});

it.each([['pinned owner',{workflow_owner_id:12}],['legacy assignment',{}]])('shows the order read-only for a different %s',async(_name,owner)=>{
  const request=workspace({...base,sub_stage:'Customer Acceptance',assignee_user_id:12,sanction_access:{'los.sanction.acceptance':true},
    issued_sanction_documents:[{id:71,category:'SANCTION_ORDER',sha256:'order'}],
    state:{sanction:{...terms,valid_until:'2099-01-01',...owner}}},'Sanction Order + KFS');
  expect(await screen.findByText('Read-only view')).toBeTruthy();
  expect(screen.getByText(/assigned workflow owner/)).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Check consolidated pack'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Restore original from backup'})).toBeNull();
  expect(screen.getByRole('button',{name:'Preview PDF'})).toBeTruthy();
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});

it('does not offer final consolidated issuance after provider execution starts',async()=>{
  const record={...base,sub_stage:'Customer Acceptance',assignee_user_id:11,
    state:{sanction:{...terms,valid_until:'2099-01-01',signdesk_execution:{status:'SIGNING_PENDING',reference:'TEST-REF'}}}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:path.includes('consolidated-readiness')?
    {ready:true,execution_enabled:true,slots:[],message:'Ready for review'}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Sanction Order + KFS" session={{role_codes:['SANCTION']}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Check consolidated pack'}));
  const issue=await screen.findByRole('button',{name:'Generate final documents'});
  expect(issue.disabled).toBe(true);
  expect(description(issue)).toMatch(/Provider execution already exists/);
  expect(request.mock.calls.every(call=>call.length===1)).toBe(true);
});

it.each(['Lapsed','Expired'])('keeps %s Sanction documents read-only like the backend',async status=>{
  const request=workspace({...base,sub_stage:'Customer Acceptance',status,assignee_user_id:11,
    sanction_access:{'los.sanction.acceptance':true},
    issued_sanction_documents:[{id:71,category:'SANCTION_ORDER',sha256:'order'}],
    state:{sanction:{...terms,valid_until:'2099-01-01'}}},'Sanction Order + KFS');
  expect(await screen.findByText('Case closed')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Check consolidated pack'})).toBeNull();
  expect(screen.getByRole('button',{name:'Preview PDF'})).toBeTruthy();
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});

it('does not carry manual signer or file evidence into MOCK or back to manual',async()=>{
  const doc={id:80,sha256:'original',title:'Agreement',signers:['borrower'],estamp:true,signing_method:'BOTH'};
  const record={...base,stage:'Post-Ops',sub_stage:'eSign',roles:['POSTOPS'],flow:{stages:[{label:'Post-Ops',steps:[{label:'eSign',owner_role:'POSTOPS'}]}]},
    state:{agreement:{document:doc,configured_documents:[doc]}},sanction_execution_configuration:{ready:true}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eSign" session={{role_codes:['POSTOPS']}}/>);
  fireEvent.change(await screen.findByLabelText('Signed PDF'),{target:{files:[new File(['test'],'signed.pdf',{type:'application/pdf'})]}});
  fireEvent.click(screen.getByLabelText('Verified signature: borrower'));
  fireEvent.click(screen.getByLabelText('Verified physical stamp evidence'));
  expect(screen.getByRole('button',{name:'Verify signed PDF'}).disabled).toBe(false);
  fireEvent.change(screen.getByLabelText('Signing method'),{target:{value:'MOCK'}});
  expect(screen.getByLabelText('Confirm test signer: borrower').checked).toBe(false);
  fireEvent.click(screen.getByLabelText('Confirm test signer: borrower'));
  fireEvent.click(screen.getByLabelText(/I understand this is not a legally signed/));
  expect(screen.getByRole('button',{name:'Simulate stamp and sign'}).disabled).toBe(false);
  fireEvent.change(screen.getByLabelText('Signing method'),{target:{value:'MANUAL'}});
  expect(screen.getByLabelText('Verified signature: borrower').checked).toBe(false);
  expect(screen.getByLabelText('Verified physical stamp evidence').checked).toBe(false);
  expect(screen.getByRole('button',{name:'Verify signed PDF'}).disabled).toBe(true);
  expect(request.mock.calls.every(call=>call.length===1)).toBe(true);
});

it('shows two document slots and blocks generation until the reviewed release is ready',async()=>{
  const record={...base,product_code:'PERSONAL_EMPLOYEE',sub_stage:'Customer Acceptance',status:'In Progress',
    state:{sanction:{document_language:'English',valid_until:'2099-01-01'}},sanction_access:{'los.sanction.acceptance':true}};
  let ready=false;
  const request=vi.fn(async(path,payload)=>{
    if(payload)return {status:'PENDING_REVIEW'};
    if(path.includes('consolidated-readiness'))return {ready,execution_enabled:ready,message:ready?'Ready to issue':'The final legal source is unavailable.'};
    return path.endsWith('/options')?{}:record;
  });
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Sanction Order + KFS" session={{role_codes:['SANCTION']}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Documents',exact:true}));
  expect(await screen.findByText('Loan Agreement')).toBeTruthy();
  expect(screen.getByText('Only when the customer opted for insurance')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Close details'}));
  expect(screen.queryByRole('button',{name:'Check consolidated pack'})).toBeNull();
  const generate=screen.getByRole('button',{name:'Generate Sanction Order'});
  await waitFor(()=>expect(description(generate)).toMatch(/final legal source is unavailable/));
  expect(generate.disabled).toBe(true);
  fireEvent.click(generate);
  expect(request.mock.calls.some(([path])=>path.endsWith('consolidated-issue'))).toBe(false);
  ready=true;
  fireEvent.click(screen.getByRole('button',{name:'Refresh readiness'}));
  await waitFor(()=>expect(generate.disabled).toBe(false));
  fireEvent.click(generate);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/consolidated-issue',
    {document_language:'English',separate_kfs:false},'POST'));
});

it('ignores superseded Credit conditions and restricts active condition completion to its owner',async()=>{
  const record={...base,stage:'Post-Ops',sub_stage:'Pre-disbursement Clearance',roles:['POSTOPS'],
    flow:{stages:[{label:'Post-Ops',steps:[{label:'Pre-disbursement Clearance',owner_role:'POSTOPS'}]}]},
    conditions:[{id:1,description:'Old condition',condition_type:'PRE_DISBURSAL',status:'SUPERSEDED',owner_role:'CREDIT'},
      {id:2,description:'Credit evidence',condition_type:'PRE_DISBURSAL',status:'OPEN',owner_role:'CREDIT'}],
    state:{esign:{status:'SUCCESS'},enach:{status:'SUCCESS'}}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Pre-disbursement Clearance" session={{role_codes:['POSTOPS']}}/>);
  expect(await screen.findByText('Open pre-disbursal conditions: 1')).toBeTruthy();
  expect(screen.getAllByRole('button',{name:'Mark condition complete'})).toHaveLength(1);
  const complete=screen.getByRole('button',{name:'Mark condition complete'});
  expect(description(complete)).toMatch(/Only the condition owner or Admin/);
  expect(screen.getByRole('button',{name:'Complete clearance and send to QC'}).disabled).toBe(true);
  expect(request.mock.calls.every(call=>call.length===1)).toBe(true);
});

it('allows clearance to be requested when only superseded conditions remain',async()=>{
  const record={...base,stage:'Post-Ops',sub_stage:'Pre-disbursement Clearance',roles:['POSTOPS'],
    flow:{stages:[{label:'Post-Ops',steps:[{label:'Pre-disbursement Clearance',owner_role:'POSTOPS'}]}]},
    conditions:[{id:1,description:'Old condition',condition_type:'PRE_DISBURSAL',status:'SUPERSEDED',owner_role:'CREDIT'}],
    state:{esign:{status:'SUCCESS'},enach:{status:'SUCCESS'}}};
  const request=vi.fn(async(path,payload)=>payload?{status:'SUCCESS'}:path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Pre-disbursement Clearance" session={{role_codes:['POSTOPS']}}/>);
  expect(await screen.findByText('Open pre-disbursal conditions: 0')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Mark condition complete'})).toBeNull();
  const complete=screen.getByRole('button',{name:'Complete clearance and send to QC'});
  expect(complete.disabled).toBe(false);
  fireEvent.click(complete);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/pre-disbursement-clearance',expect.any(Object),'POST'));
});

it('prevents overlapping agreement readiness refresh requests',async()=>{
  const record={...base,roles:['POSTOPS'],stage:'Post-Ops',sub_stage:'Agreement Generation',
    flow:{stages:[{label:'Post-Ops',steps:[{label:'Agreement Generation',owner_role:'POSTOPS'}]}]},
    state:{sanction:{customer_acceptance:{document_language:'English'}}}};
  let resolveReadiness;
  const request=vi.fn(async path=>path.endsWith('/options')?{}:path.endsWith('/agreement/readiness')?
    new Promise(resolve=>{resolveReadiness=resolve;}):record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Agreement Generation" session={{role_codes:['POSTOPS']}}/>);
  const refresh=await screen.findByRole('button',{name:'Refresh readiness'});
  expect(refresh.disabled).toBe(true);
  expect(description(refresh)).toMatch(/Wait for the current readiness check/);
  fireEvent.click(refresh);
  await waitFor(()=>expect(request.mock.calls.filter(([path])=>path.endsWith('/agreement/readiness'))).toHaveLength(1));
  resolveReadiness({ready:false,message:'Synthetic blocker'});
  await waitFor(()=>expect(refresh.disabled).toBe(false));
});

it('does not request agreement readiness for a different assigned Post-Ops owner',async()=>{
  const record={...base,roles:['POSTOPS'],stage:'Post-Ops',sub_stage:'Agreement Generation',assignee_user_id:12,
    flow:{stages:[{label:'Post-Ops',steps:[{label:'Agreement Generation',owner_role:'POSTOPS'}]}]},
    state:{sanction:{workflow_owner_id:12,customer_acceptance:{document_language:'English'}}}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Agreement Generation" session={{role_codes:['POSTOPS']}}/>);
  expect(await screen.findByText('Read-only view')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Refresh readiness'})).toBeNull();
  expect(request.mock.calls.some(([path])=>path.endsWith('/agreement/readiness'))).toBe(false);
});

it('clears the legacy signed agreement file and confirmations when switching signing method',async()=>{
  const record={...base,stage:'Post-Ops',sub_stage:'eSign',roles:['POSTOPS'],flow:{stages:[{label:'Post-Ops',steps:[{label:'eSign',owner_role:'POSTOPS'}]}]},
    state:{agreement:{document:{id:80,sha256:'original'}}},sanction_execution_configuration:{ready:true}};
  const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="eSign" session={{role_codes:['POSTOPS']}}/>);
  fireEvent.change(await screen.findByLabelText('Signed agreement PDF'),{target:{files:[new File(['test'],'signed.pdf',{type:'application/pdf'})]}});
  fireEvent.click(screen.getByLabelText(/I reviewed the signed agreement/));
  expect(screen.getByRole('button',{name:'Verify signed agreement & continue to eNACH'}).disabled).toBe(false);
  fireEvent.change(screen.getByLabelText('Signing mode'),{target:{value:'MOCK'}});
  fireEvent.click(screen.getByLabelText(/I understand MOCK is test-only/));
  fireEvent.change(screen.getByLabelText('Signing mode'),{target:{value:'MANUAL'}});
  expect(screen.getByLabelText(/I reviewed the signed agreement/).checked).toBe(false);
  expect(screen.getByRole('button',{name:'Verify signed agreement & continue to eNACH'}).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Signing mode'),{target:{value:'MOCK'}});
  expect(screen.getByLabelText(/I understand MOCK is test-only/).checked).toBe(false);
  expect(request.mock.calls.every(call=>call.length===1)).toBe(true);
});

const qcSteps=['Agreement Generation','Agreement Verification','eSign','eNACH Mandate','Pre-disbursement Clearance','Unsupported'];
const qcRecord={...base,stage:'QC',sub_stage:'QC Checklist',roles:['QC'],actor_id:12,
  flow:{stages:[{label:'Post-Ops',steps:qcSteps.map(label=>({label,code:label,owner_role:'POSTOPS'}))},
    {label:'QC',steps:['QC Checklist','Rework','QC Approval'].map(label=>({label,owner_role:'QC'}))}]},
  qc_checks:[{code:'IDENTITY',title:'Identity verified'},{code:'SIGNATURE',title:'Signatures verified'}],
  state:{sanction:{workflow_owner_id:11},step_state:{'Pre-disbursement Clearance':'Completed'}}};
function qcWorkspace(record=qcRecord,step=record.sub_stage){
  const request=vi.fn(async(path,payload)=>payload?{status:'PASSED'}:path.endsWith('/options')?
    {qc_reasons:[{code:'MISSING',label:'Missing evidence'}]}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="QC" step={step} session={{role_codes:record.roles}}/>);
  return request;
}
it('requires explicit QC remarks and a configured rework target/reason for unchecked items',async()=>{
  const request=qcWorkspace();
  const submit=await screen.findByRole('button',{name:'Submit QC checklist'});
  expect(submit.disabled).toBe(true);
  expect(description(submit)).toMatch(/Select a Post-Ops rework step/);
  fireEvent.change(screen.getByLabelText('Failed Post-Ops step'),{target:{value:'Agreement Verification'}});
  expect(description(submit)).toMatch(/Select an active QC rework reason/);
  fireEvent.change(screen.getByLabelText('Rework reason code'),{target:{value:'MISSING'}});
  expect(description(submit)).toMatch(/Enter QC remarks/);
  fireEvent.change(screen.getByLabelText('QC remarks'),{target:{value:'Missing signed evidence'}});
  expect(submit.disabled).toBe(false);
  fireEvent.click(submit);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/qc/checklist',
    {checks:{IDENTITY:false,SIGNATURE:false},failed_step:'Agreement Verification',reason_code:'MISSING',remarks:'Missing signed evidence'},'POST'));
});
it('submits a fully confirmed QC checklist without a rework target or reason',async()=>{
  const request=qcWorkspace();
  const submit=await screen.findByRole('button',{name:'Submit QC checklist'});
  fireEvent.click(screen.getByLabelText('Identity verified'));
  fireEvent.click(screen.getByLabelText('Signatures verified'));
  expect(screen.queryByLabelText('Failed Post-Ops step')).toBeNull();
  expect(submit.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('QC remarks'),{target:{value:'All reviewed'}});
  expect(submit.disabled).toBe(false);
  fireEvent.click(submit);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/qc/checklist',
    {checks:{IDENTITY:true,SIGNATURE:true},failed_step:null,reason_code:null,remarks:'All reviewed'},'POST'));
});
it.each([
  ['same workflow owner',{actor_id:11},/different employee from the workflow owner/],
  ['clearance incomplete',{state:{...qcRecord.state,step_state:{}}},/Post-Ops clearance must be completed/],
  ['open queries',{open_query_count:1},/Clear the outstanding case queries/]
])('blocks QC checklist for %s',async(_name,extra,reason)=>{
  const request=qcWorkspace({...qcRecord,...extra});
  const submit=await screen.findByRole('button',{name:'Submit QC checklist'});
  expect(submit.disabled).toBe(true);
  expect(description(submit)).toMatch(reason);
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});
it('blocks consolidated agreement and live mandate rework targets but allows clearance rework',async()=>{
  qcWorkspace({...qcRecord,state:{...qcRecord.state,sanction:{...qcRecord.state.sanction,document_mode:'CONSOLIDATED_PACK'},
    enach:{status:'SUCCESS',mode:'LIVE'}}});
  const target=await screen.findByLabelText('Failed Post-Ops step');
  expect([...target.options].map(option=>option.value)).not.toContain('Unsupported');
  expect(screen.getByRole('option',{name:'Agreement Verification'}).disabled).toBe(true);
  expect(screen.getByRole('option',{name:'eNACH Mandate'}).disabled).toBe(true);
  expect(screen.getByRole('option',{name:'Pre-disbursement Clearance'}).disabled).toBe(false);
  expect(screen.getByText(/live mandate must be reconciled/i)).toBeTruthy();
});
const passedQC={...qcRecord,sub_stage:'QC Approval',actor_id:13,state:{...qcRecord.state,qc_maker_id:12,postops_maker_id:11,
  qc:{status:'PASSED',evidence_hash:'synthetic-hash',checks:{IDENTITY:true,SIGNATURE:true},maker_id:12,remarks:'Reviewed'}}};
it.each([
  ['checklist maker',{actor_id:12},/different authorized checker/],
  ['workflow owner',{actor_id:11},/different authorized checker/],
  ['no passed checklist',{state:{...passedQC.state,qc:{status:'REWORK'}}},/QC checklist must pass first/],
  ['no evidence hash',{state:{...passedQC.state,qc:{status:'PASSED'}}},/Repeat QC review/],
  ['open queries',{open_query_count:1},/Clear the outstanding case queries/]
])('blocks QC approval for %s',async(_name,extra,reason)=>{
  const request=qcWorkspace({...passedQC,...extra});
  const button=await screen.findByRole('button',{name:'Approve QC and release to Disbursal'});
  expect(button.disabled).toBe(true);
  expect(description(button)).toMatch(reason);
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});
it('shows passed QC evidence and lets the independent checker submit remarks',async()=>{
  const request=qcWorkspace(passedQC);
  const button=await screen.findByRole('button',{name:'Approve QC and release to Disbursal'});
  expect(screen.getByText('Identity verified: Confirmed')).toBeTruthy();
  expect(button.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Approval remarks'),{target:{value:'Approved evidence'}});
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/qc/approval',{remarks:'Approved evidence'},'POST'));
});
it('shows the stored QC rework outcome without exposing write actions',async()=>{
  const request=qcWorkspace({...qcRecord,stage:'Post-Ops',sub_stage:'Agreement Verification',state:{...qcRecord.state,
    qc:{status:'REWORK',checks:{IDENTITY:true,SIGNATURE:false},failed_step:'Agreement Verification',reason_code:'MISSING',remarks:'Missing evidence'}}},'Rework');
  expect(await screen.findByText('QC rework record')).toBeTruthy();
  expect(screen.getByText('Signatures verified: Not confirmed')).toBeTruthy();
  expect(screen.getByText('Missing evidence')).toBeTruthy();
  expect(screen.queryByRole('button',{name:'Submit QC checklist'})).toBeNull();
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});

const disbursalRecord={...base,stage:'Disbursal',sub_stage:'Disbursement Request',actor_id:11,assignee_user_id:11,roles:['DISBURSEMENT'],
  flow:{stages:[{label:'Disbursal',steps:['Bank Verification','Disbursement Request','Disbursement Approval','Payout (UTR)'].map(label=>({label,owner_role:'DISBURSEMENT'}))}]},
  payout_configuration:{mock_ready:true},state:{sanction:{workflow_owner_id:11},qc:{status:'PASSED',approved_by:15,evidence_hash:'qc-hash'},
    fee_breakup:{net_disbursal:'9900.00'},bank_verification:{verified_by:11,beneficiary_name:'Synthetic Applicant',account_reference:'TEST-1234',ifsc:'TEST0001'}}};
const paymentRules={bands:[{min_amount:'0',max_amount:'10000',modes:['NEFT']},{min_amount:'10000.01',modes:['RTGS']}]};
function disbursalWorkspace(record=disbursalRecord,options={payment_mode_rules:paymentRules,disbursement_reasons:[{code:'REVIEW',label:'Review again'}],bank_verification_reasons:[{code:'MISMATCH',label:'Mismatch'}]},step=record.sub_stage){
  const request=vi.fn(async(path,payload)=>payload?{status:'SUCCESS'}:path.endsWith('/options')?options:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Disbursal" step={step} session={{role_codes:record.roles}}/>);
  return request;
}
it('uses immutable verified bank fields and only the amount-matched payment mode',async()=>{
  const request=disbursalWorkspace();
  const beneficiary=await screen.findByLabelText('Beneficiary name');
  expect(beneficiary.value).toBe('Synthetic Applicant');
  expect(beneficiary.readOnly).toBe(true);
  expect(screen.getByLabelText('Account reference').readOnly).toBe(true);
  expect(screen.queryByRole('option',{name:'RTGS'})).toBeNull();
  const submit=screen.getByRole('button',{name:'Submit for approval'});
  expect(description(submit)).toMatch(/Choose an approved payment mode/);
  fireEvent.change(screen.getByLabelText('Payment mode'),{target:{value:'NEFT'}});
  fireEvent.change(screen.getByLabelText('Disbursement date'),{target:{value:'2099-01-02'}});
  expect(description(submit)).toMatch(/Enter disbursement remarks/);
  fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Synthetic payout request'}});
  expect(submit.disabled).toBe(false);
  fireEvent.click(submit);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/disbursement-request',
    {amount:'9900.00',beneficiary_name:'Synthetic Applicant',account_reference:'TEST-1234',ifsc:'TEST0001',payment_mode:'NEFT',disbursement_date:'2099-01-02',remarks:'Synthetic payout request'},'POST'));
});
it.each([
  ['uncertain payout',{state:{...disbursalRecord.state,payout:{status:'TIMEOUT'}}},/Reconcile the existing payout/],
  ['missing bank verification',{state:{...disbursalRecord.state,bank_verification:{}}},/Verified bank details are required/],
  ['open queries',{open_query_count:1},/Clear the outstanding case queries/],
  ['missing independent QC',{state:{...disbursalRecord.state,qc:{status:'PASSED'}}},/Independent QC approval/]
])('blocks disbursement request for %s',async(_name,extra,reason)=>{
  const request=disbursalWorkspace({...disbursalRecord,...extra});
  const submit=await screen.findByRole('button',{name:'Submit for approval'});
  expect(submit.disabled).toBe(true);
  expect(description(submit)).toMatch(reason);
  expect(request.mock.calls.some(call=>call[2]==='POST')).toBe(false);
});
it('does not offer a payment mode outside the approved net amount band',async()=>{
  disbursalWorkspace(disbursalRecord,{payment_mode_rules:{bands:[{min_amount:'10000.01',modes:['RTGS']}]}});
  const submit=await screen.findByRole('button',{name:'Submit for approval'});
  expect(description(submit)).toMatch(/No approved payment mode covers/);
  expect(screen.queryByRole('option',{name:'RTGS'})).toBeNull();
});
const proposal={amount:'9900.00',beneficiary_name:'Synthetic Applicant',account_reference:'TEST-1234',ifsc:'TEST0001',payment_mode:'NEFT',authority_role:'DISBURSEMENT',idempotency_key:'synthetic-key'};
const approvalRecord={...disbursalRecord,sub_stage:'Disbursement Approval',actor_id:12,
  approvals:[{id:19,approval_type:'DISBURSEMENT',status:'PENDING',maker_id:11,proposed:proposal}],
  state:{...disbursalRecord.state,disbursement_request:proposal}};
it('requires independent checker remarks and a valid rejection reason',async()=>{
  const request=disbursalWorkspace(approvalRecord);
  const approve=await screen.findByRole('button',{name:'Approve request'});
  const reject=screen.getByRole('button',{name:'Reject and return to request'});
  expect(description(approve)).toMatch(/Enter approval comment/);
  fireEvent.change(screen.getByLabelText('Approval comment'),{target:{value:'Review completed'}});
  expect(approve.disabled).toBe(false);
  expect(description(reject)).toMatch(/Choose a rejection reason/);
  fireEvent.change(screen.getByLabelText('Rejection reason'),{target:{value:'REVIEW'}});
  expect(reject.disabled).toBe(false);
  fireEvent.click(reject);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/disbursement-approval/19',
    {decision:'REJECT',comment:'Review completed',reason_code:'REVIEW'},'POST'));
});
it('blocks approval when requested beneficiary differs from verified bank evidence',async()=>{
  disbursalWorkspace({...approvalRecord,state:{...approvalRecord.state,bank_verification:{...disbursalRecord.state.bank_verification,ifsc:'OTHER'}}});
  const approve=await screen.findByRole('button',{name:'Approve request'});
  expect(approve.disabled).toBe(true);
  expect(description(approve)).toMatch(/match verified bank details/);
});
const payoutRecord={...disbursalRecord,sub_stage:'Payout (UTR)',state:{...disbursalRecord.state,
  disbursement_request:proposal,disbursement_approval:{status:'APPROVED',proposal_hash:'synthetic-hash'},
  payout_idempotency_key:'synthetic-key'}};
it('blocks payout without independent approval and key binding',async()=>{
  disbursalWorkspace({...payoutRecord,state:{...payoutRecord.state,payout_idempotency_key:'different'}});
  const payout=await screen.findByRole('button',{name:'Execute test payout'});
  expect(payout.disabled).toBe(true);
  expect(description(payout)).toMatch(/Request independent re-approval/);
});
it('submits only the existing test payout with explicit remarks',async()=>{
  const request=disbursalWorkspace(payoutRecord);
  const payout=await screen.findByRole('button',{name:'Execute test payout'});
  expect(payout.disabled).toBe(true);
  expect(description(payout)).toMatch(/Enter payout remarks/);
  fireEvent.change(screen.getByLabelText('Remarks'),{target:{value:'Synthetic payout test'}});
  expect(payout.disabled).toBe(false);
  fireEvent.click(payout);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/payout',{remarks:'Synthetic payout test'},'POST'));
});
it('blocks invalid bank verification inputs before the POST',async()=>{
  const request=disbursalWorkspace({...disbursalRecord,sub_stage:'Bank Verification',state:{...disbursalRecord.state,bank_verification:{}}});
  const button=await screen.findByRole('button',{name:'Save and go to next check'});
  fireEvent.click(screen.getByRole('button',{name:'Verified'}));
  expect(description(button)).toMatch(/Enter the account holder name/);
  fireEvent.change(screen.getByLabelText('Account holder name'),{target:{value:'Synthetic Applicant'}});
  fireEvent.change(screen.getByLabelText('Account reference'),{target:{value:'TEST-1234'}});
  fireEvent.change(screen.getByLabelText('IFSC'),{target:{value:'TEST0001'}});
  expect(button.disabled).toBe(false);
  fireEvent.click(button);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/bank-verification',expect.objectContaining({officer_decision:'VERIFIED',account_reference:'TEST-1234'}),'POST'));
});

it('matches exact decimal policy boundaries without rounding into another band',async()=>{
  const record={...disbursalRecord,state:{...disbursalRecord.state,fee_breakup:{net_disbursal:'9999999999999999.01'}}};
  disbursalWorkspace(record,{payment_mode_rules:{bands:[
    {max_amount:'9999999999999999.00',modes:['NEFT']},{min_amount:'9999999999999999.01',modes:['RTGS']}]}});
  await screen.findByRole('option',{name:'RTGS'});
  expect(screen.queryByRole('option',{name:'NEFT'})).toBeNull();
});
it('retries outputs after successful payout without initiating another payment',async()=>{
  const request=disbursalWorkspace({...payoutRecord,status:'Completed',state:{...payoutRecord.state,payout:{status:'SUCCESS',utr:'TEST-UTR',document_status:'PENDING'}}});
  const retry=await screen.findByRole('button',{name:'Retry output generation and event publication'});
  expect(screen.queryByRole('button',{name:'Execute test payout'})).toBeNull();
  fireEvent.click(retry);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/payout/outputs',{},'POST'));
  expect(request.mock.calls.some(([path])=>path.endsWith('/payout'))).toBe(false);
});

it('uses the same simple signing screen in the actual Customer Acceptance step',async()=>{
  const record={...base,product_code:'PERSONAL_EMPLOYEE',sub_stage:'Customer Acceptance',status:'In Progress',
    state:{sanction:{document_language:'English',valid_until:'2099-01-01'}},sanction_access:{'los.sanction.acceptance':true}};
  const request=workspace(record,'Customer Acceptance');
  expect(await screen.findByText('Loan documents & signing')).toBeTruthy();
  expect(screen.queryByLabelText('Document language')).toBeNull();
  expect(screen.queryByText('Loan Agreement')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Documents',exact:true}));
  expect(screen.getByText('Loan Agreement')).toBeTruthy();
  expect(screen.getByText('Insurance')).toBeTruthy();
  expect(screen.getAllByText('Pending').some(node=>node.classList.contains('pending'))).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Close details'}));
  expect(screen.getByLabelText('Signing method').value).toBe('SIGNED_COPY');
  expect(screen.queryByText('Document verification pending')).toBeNull();
  expect(screen.queryByText('Record customer acceptance')).toBeNull();
  await waitFor(()=>expect(screen.getByRole('button',{name:'Generate Sanction Order'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'Generate Sanction Order'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/consolidated-issue',
    {document_language:'English',separate_kfs:false},'POST'));
});

it('reviews and uploads the consolidated original on the active step without legacy panels',async()=>{
  const doc={id:71,slot:'agreement',title:'Loan Agreement',category:'SANCTION_TEMPLATE',sha256:'original',page_count:72,language:'English',signing_method:'MANUAL',signer_roles:['borrower'],estamp:false};
  const record={...base,product_code:'PERSONAL_EMPLOYEE',sub_stage:'Customer Acceptance',status:'In Progress',
    state:{sanction:{document_mode:'CONSOLIDATED_PACK',document_language:'English',valid_until:'2099-01-01'}},
    sanction_access:{'los.sanction.acceptance':true},issued_sanction_documents:[doc]};
  const request=vi.fn(async(path,payload,method)=>{
    if(method==='POST'&&path.endsWith('/review')){record.sanction_documents_reviewed=true;return {status:'VERIFIED'};}
    if(method==='POST'&&path.includes('/signed-copy')){record.state.sanction.manual_signed_documents={'71':{id:72,sha256:'signed'}};return {status:'ACCEPTED',next_stage:'Post-Ops'};}
    return path.endsWith('/options')?{}:{...record};
  });
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Customer Acceptance" session={{role_codes:['SANCTION']}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Documents',exact:true}));
  expect(await screen.findByText('72 pages')).toBeTruthy();
  expect(screen.getByRole('button',{name:'Preview Loan Agreement'})).toBeTruthy();
  expect(screen.getByText('Awaiting review')).toBeTruthy();
  fireEvent.click(await screen.findByLabelText(/I reviewed every generated original PDF/));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/review',{documents:{'71':'original'},remarks:'Officer reviewed all issued originals and approved terms'},'POST'));
  const file=await screen.findByLabelText('Upload signed Loan Agreement PDF');
  expect(file.disabled).toBe(true);
  fireEvent.click(screen.getByLabelText(/I have compared the signed PDF/));
  expect(file.disabled).toBe(false);
  fireEvent.change(file,{target:{files:[new File(['signed'],'signed.pdf',{type:'application/pdf'})]}});
  await waitFor(()=>expect(request.mock.calls.some(([path,body])=>path.includes('/71/signed-copy')&&body.get('original_sha256')==='original'&&body.get('confirm_upload')==='true')).toBe(true));
  expect(await screen.findByText('Signed documents verified. Application moved to Post-Ops.')).toBeTruthy();
  expect(screen.queryByText(/UAT configuration checks/)).toBeNull();
});

it('keeps one generation action and blocks stale originals until regeneration',async()=>{
  const original={id:71,slot:'agreement',title:'Agreement pack',category:'SANCTION_TEMPLATE',sha256:'old',language:'English',signing_method:'MANUAL',signer_roles:['borrower'],estamp:false};
  const record={...base,product_code:'PERSONAL_EMPLOYEE',sub_stage:'Customer Acceptance',status:'In Progress',
    sanction_document_refresh_required:true,sanction_documents_reviewed:true,
    state:{sanction:{document_mode:'CONSOLIDATED_PACK',document_language:'English',valid_until:'2099-01-01'}},
    sanction_access:{'los.sanction.acceptance':true},issued_sanction_documents:[original]};
  const request=workspace(record,'Customer Acceptance');
  expect(await screen.findByText(/Case data changed. Generate Sanction Order again before signing/)).toBeTruthy();
  expect(screen.queryByLabelText('Upload signed Loan Agreement PDF')).toBeNull();
  expect(screen.queryByText('Separate KFS PDF (optional)')).toBeNull();
  expect(screen.queryByRole('button',{name:'Re-issue documents'})).toBeNull();
  expect(screen.getAllByRole('button',{name:'Generate Sanction Order'})).toHaveLength(1);
  await waitFor(()=>expect(screen.getByRole('button',{name:'Generate Sanction Order'}).disabled).toBe(false));
  fireEvent.click(screen.getByRole('button',{name:'Generate Sanction Order'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/los/post-sanction/cases/13/sanction/documents/consolidated-issue',{
    document_language:'English',separate_kfs:false,reissue_reason:'Sanction officer requested regeneration of current approved loan documents'},'POST'));
});

describe('Current workflow guidance',()=>{
  it('links a historical Sanction view to the authoritative Post-Ops step',async()=>{
    const navigate=vi.fn();
    workspace({...base,stage:'Post-Ops',sub_stage:'eNACH Mandate',state:{sanction:{document_mode:'CONSOLIDATED_PACK'},enach:{status:'PENDING'}},flow:{stages:[...base.flow.stages,{label:'Post-Ops',steps:[{label:'eNACH Mandate',owner_role:'POSTOPS'}]}]}},'Customer Acceptance',navigate);
    fireEvent.click(await screen.findByRole('button',{name:'Step details'}));
    expect(screen.getByRole('dialog',{name:'Customer Acceptance · Details'})).toBeTruthy();
    expect(screen.getByText('Refresh the pending mandate status.')).toBeTruthy();
    expect(screen.getByText('POSTOPS')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Go to current step'}));
    expect(navigate).toHaveBeenCalledWith('eNACH Mandate','Post-Ops');
  });
  it('does not offer a shortcut into a role-restricted stage',async()=>{
    const navigate=vi.fn();
    const record={...base,stage:'QC',sub_stage:'QC Checklist',flow:{stages:[...base.flow.stages,{label:'QC',steps:[{label:'QC Checklist',owner_role:'QC'}]}]}};
    const request=vi.fn(async path=>path.endsWith('/options')?{}:record);
    render(<PostSanctionWorkspace request={request} applicationId={13} stage="Sanction" step="Customer Acceptance" session={{role_codes:['SANCTION']}} canNavigateCurrent={false} onNavigateStep={navigate}/>);
    fireEvent.click(await screen.findByRole('button',{name:'Step details'}));
    expect(screen.getByText('The current step is not available to your role.')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Go to current step'})).toBeNull();
  });
  it('prioritizes outstanding queries instead of encouraging a blocked action',async()=>{
    workspace({...base,open_query_count:1});
    fireEvent.click(await screen.findByRole('button',{name:'Step details'}));
    expect(screen.getByText('Clear outstanding queries before advancing.')).toBeTruthy();
    expect(screen.getByText('1 outstanding query')).toBeTruthy();
  });
});


it('lets Post-Ops read the accepted PDFs using one preview icon and recorded signer evidence only',async()=>{
  const doc={id:71,slot:'agreement',title:'Loan Agreement',category:'SANCTION_TEMPLATE',file_name:'original.pdf',language:'Telugu',signer_roles:['borrower'],signers:[{key:'borrower',name:'Test Borrower',role:'Borrower'}]};
  const signed={id:72,file_name:'signed.pdf',source_document_id:71,uploader_attestation:{actor_id:11,at:'2026-12-31T09:00:00Z',all_required_signatures_and_stamp_verified:true}};
  const acceptance={document_language:'Telugu',mode:'SIGNED_COPY',accepted_at:'2026-12-31T10:00:00Z',verified_at:'2026-12-31T10:01:00Z',verified_by:11,verified_signers:['71:borrower'],signed_documents:[signed]};
  const record={...base,product_code:'PERSONAL_EMPLOYEE',roles:['POSTOPS'],stage:'Post-Ops',sub_stage:'Agreement Verification',status:'In Progress',issued_sanction_documents:[doc],sanction_access:{'los.sanction.acceptance':false},
    state:{sanction:{document_mode:'CONSOLIDATED_PACK',document_language:'Telugu',customer_acceptance:acceptance},step_state:{}},flow:{stages:[{label:'Post-Ops',steps:[{label:'Agreement Verification',owner_role:'POSTOPS'}]}]}};
  const request=vi.fn(async(path)=>path.endsWith('/options')?{}:record);
  render(<PostSanctionWorkspace request={request} applicationId={13} stage="Post-Ops" step="Agreement Verification" session={{role_codes:['POSTOPS']}}/>);
  await screen.findByRole('heading',{name:'Loan documents & signing'});
  expect(screen.queryByRole('button',{name:'Generate Sanction Order'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Documents',exact:true}));
  const list=screen.getByRole('dialog',{name:'Loan documents & signing · Documents'});
  expect(within(list).getByText('Completed').classList.contains('complete')).toBe(true);
  expect(within(list).getAllByRole('button',{name:'Preview Loan Agreement'})).toHaveLength(1);
  expect(within(list).queryByLabelText(/Upload signed/)).toBeNull();
  fireEvent.click(within(list).getByRole('button',{name:'Preview Loan Agreement'}));
  const preview=screen.getByRole('dialog',{name:'Loan Agreement'});
  expect(within(preview).getByText('Not recorded')).toBeTruthy();
  expect(within(preview).getByText('Test Borrower')).toBeTruthy();
  expect(within(preview).getByText('Verified by officer')).toBeTruthy();
  expect(within(preview).getByTitle('Original PDF – Loan Agreement').getAttribute('src')).toMatch(/documents\/71\/download$/);
  fireEvent.click(within(preview).getByRole('button',{name:'Signed PDF'}));
  expect(within(preview).getByTitle('Signed PDF – Loan Agreement').getAttribute('src')).toMatch(/documents\/72\/download$/);
  fireEvent.click(within(preview).getByRole('button',{name:'Close details'}));
  expect(screen.queryByRole('dialog',{name:'Loan Agreement'})).toBeNull();
  expect(screen.getByRole('dialog',{name:'Loan documents & signing · Documents'})).toBeTruthy();
  expect(request.mock.calls.every(([,payload,method])=>method!=='POST')).toBe(true);
});
