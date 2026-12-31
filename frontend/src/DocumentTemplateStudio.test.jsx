import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import DocumentTemplateStudio from './DocumentTemplateStudio.jsx';

const admin={access_admin:true,employee_id:11}; // Compatibility fixtures without role claims exercise the legacy review UI.

describe('Document template studio',()=>{
  it('creates a product-specific HTML draft and inserts dynamic placeholders',async()=>{
    const request=vi.fn((path,payload,method)=>path==='/documents/templates'
      ?Promise.resolve({id:8,version:1,approval_status:'DRAFT'})
      :Promise.resolve({items:[]}));
    render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE',is_active:true}]} session={{...admin,role_codes:['ADMIN']}} independentApproval initialProductCode="PERSONAL_EMPLOYEE"/>);
    fireEvent.click(await screen.findByRole('button',{name:'New template'}));
    expect(screen.getByLabelText('Product').value).toBe('PERSONAL_EMPLOYEE');
    fireEvent.change(screen.getByLabelText('Document code'),{target:{value:'ABFPL/PL/LD-01'}});
    fireEvent.change(screen.getByLabelText('Document title'),{target:{value:'Sanction Letter'}});
    fireEvent.click(screen.getByRole('button',{name:'Borrower name'}));
    expect(screen.getByLabelText('HTML body').value).toContain('{{borrower.full_name}}');
    fireEvent.change(screen.getByPlaceholderText('credit.employer_reference'),{target:{value:'preops.inspection_date'}});
    fireEvent.click(screen.getByRole('button',{name:'Insert and collect this field'}));
    expect(screen.getByLabelText('HTML body').value).toContain('{{preops.inspection_date}}');
    fireEvent.change(screen.getByLabelText('HTML body'),{target:{value:'<h1>{{borrower.full_name}}</h1><p>{{preops.inspection_date}}</p>'}});
    fireEvent.click(screen.getByRole('button',{name:'Save draft version'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/templates',expect.objectContaining({
      doc_code:'ABFPL/PL/LD-01',product_code:'PERSONAL_EMPLOYEE',stage:'PRE_DISBURSAL',language:'EN',
      html_body:'<h1>{{borrower.full_name}}</h1><p>{{preops.inspection_date}}</p>',
      required_fields:['preops.inspection_date'],
    }),'POST'));
    expect(await screen.findByText(/different Admin must approve/i)).toBeTruthy();
  });

  it('requires a different Admin to approve a draft',async()=>{
    const draft={id:4,doc_code:'ABFPL/PL/LD-01',title:'Sanction Letter',product_code:'PERSONAL_EMPLOYEE',
      stage:'PRE_DISBURSAL',language:'EN',version:1,approval_status:'DRAFT',maker_id:11,html_body:'<p>approved wording</p>',
      signers:['borrower'],required_fields:[],condition_json:{},sort_order:1};
    const request=vi.fn((path)=>Promise.resolve({items:path.startsWith('/documents/templates')?[draft]:[]}));
    render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE',is_active:true}]} session={{...admin,role_codes:['ADMIN']}} independentApproval/>);
    const approve=await screen.findByRole('button',{name:'Approve'});
    expect(approve.disabled).toBe(true);
    expect(approve.title).toMatch(/different Admin/i);
    expect(request).not.toHaveBeenCalledWith('/documents/templates/4/approve',{},'POST');
  });

  it('blocks approval of an empty seeded catalogue template and explains how to fix it',async()=>{
    const draft={id:1,doc_code:'ABFPL/PL/LD-01',title:'Sanction Letter',product_code:'*',
      stage:'PRE_DISBURSAL',language:'EN',version:1,approval_status:'DRAFT',maker_id:5,html_body:'',
      signers:['borrower'],required_fields:[],condition_json:{},sort_order:1};
    const request=vi.fn(()=>Promise.resolve({items:[draft]}));
    render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE',is_active:true}]} session={admin}/>);
    const approve=await screen.findByRole('button',{name:'Approve'});
    expect(approve.disabled).toBe(true);
    expect(approve.title).toMatch(/Import the approved HTML wording/i);
    expect(screen.getByText(/Import approved HTML wording before approval/i)).toBeTruthy();
    expect(request).not.toHaveBeenCalledWith('/documents/templates/1/approve',{},'POST');
  });

  it('edits a seeded draft in place repeatedly without creating a version',async()=>{
    let draft={id:2,doc_code:'ABFPL/PL/LD-02',title:'KFS',product_code:'*',stage:'PRE_DISBURSAL',
      language:'EN',version:1,approval_status:'DRAFT',maker_id:null,html_body:'',
      draft_revision:'first-revision',signers:['borrower'],required_fields:[],condition_json:{},sort_order:20,
      required:true,customer_facing:true,include_in_pack:true};
    const request=vi.fn(async(path,payload,method)=>{
      if(method==='PUT'){
        draft={...draft,...payload,maker_id:11,draft_revision:'next-revision'};
        return {id:2,version:1,approval_status:'DRAFT'};
      }
      return {items:[draft]};
    });
    render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE'}]} session={admin}/>);
    fireEvent.click(await screen.findByRole('button',{name:'Edit draft'}));
    expect(screen.getByLabelText('Document code').readOnly).toBe(true);
    expect(screen.getByLabelText('Product').disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('HTML body'),{target:{value:'<p>KFS draft test</p>'}});
    fireEvent.click(screen.getByRole('button',{name:'Save changes'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/templates/2',expect.objectContaining({
      doc_code:'ABFPL/PL/LD-02',html_body:'<p>KFS draft test</p>',expected_revision:'first-revision'
    }),'PUT'));
    await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
    fireEvent.click(screen.getByRole('button',{name:'Edit draft'}));
    expect(screen.getByLabelText('HTML body').value).toBe('<p>KFS draft test</p>');
    fireEvent.change(screen.getByLabelText('HTML body'),{target:{value:'<p>Updated test</p>'}});
    fireEvent.click(screen.getByRole('button',{name:'Save changes'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/templates/2',expect.objectContaining({
      html_body:'<p>Updated test</p>',expected_revision:'next-revision'
    }),'PUT'));
    expect(request).not.toHaveBeenCalledWith('/documents/templates',expect.anything(),'POST');
    await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByRole('button',{name:'Approve'}).disabled).toBe(true);
  });

  it('offers New version but no inplace edit for an approved template',async()=>{
    const approved={id:4,doc_code:'ABFPL/PL/LD-01',title:'Sanction Letter',product_code:'*',
      stage:'PRE_DISBURSAL',language:'EN',version:1,approval_status:'APPROVED',html_body:'<p>Approved wording</p>',
      signers:['borrower'],required_fields:[],condition_json:{},sort_order:10};
    render(<DocumentTemplateStudio request={vi.fn(async()=>({items:[approved]}))} session={admin}/>);
    fireEvent.click(await screen.findByRole('button',{name:'New version'}));
    expect(screen.queryByRole('button',{name:'Edit draft'})).toBeNull();
    expect(screen.getByLabelText('HTML body').value).toBe(approved.html_body);
    expect(screen.getByRole('button',{name:'Save draft version'})).toBeTruthy();
  });
});

it('keeps Personal/Employee execution rules out of the reusable template editor',async()=>{
  const request=vi.fn(async(path,payload,method)=>method==='POST'?{id:9,version:1}:{items:[]});
  render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE'}]} session={admin} initialProductCode="PERSONAL_EMPLOYEE"/>);
  fireEvent.click(await screen.findByRole('button',{name:'New template'}));
  fireEvent.change(screen.getByLabelText('Document code'),{target:{value:'MY-INSURANCE'}});
  fireEvent.change(screen.getByLabelText('Document title'),{target:{value:'Insurance form'}});
  expect(screen.queryByLabelText(/Workflow assignment/i)).toBeNull();
  expect(screen.queryByLabelText(/Signer roles/)).toBeNull();
  expect(screen.getByText(/controlled in Documents → Generated PDF rules/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText('HTML body'),{target:{value:'<p>Insurance test wording</p>'}});
  fireEvent.click(screen.getByRole('button',{name:'Save draft version'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/templates',expect.objectContaining({
    product_code:'PERSONAL_EMPLOYEE',condition_json:{execution_stage:'UNASSIGNED'}
  }),'POST'));
});

it('admin saves current approved wording while older records remain available in History',async()=>{
  const approved={id:4,doc_code:'ABFPL/PL/LD-01',title:'Sanction Letter',product_code:'*',
    stage:'PRE_DISBURSAL',language:'EN',version:1,approval_status:'APPROVED',html_body:'<p>Approved wording</p>',
    signers:['borrower'],required_fields:[],condition_json:{},sort_order:10,draft_revision:'revision',required:true,customer_facing:true,include_in_pack:true};
  const draft={...approved,id:5,version:2,approval_status:'DRAFT',html_body:'<p>Pending wording</p>'};
  const request=vi.fn(async(path,payload,method)=>method==='PUT'?{id:6}:{items:[draft,approved]});
  render(<DocumentTemplateStudio request={request} session={{...admin,role_codes:['ADMIN']}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'History',exact:true}));
  expect(await screen.findByRole('dialog',{name:'Template history'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Close',exact:true}));
  fireEvent.click(screen.getByRole('button',{name:'Edit',exact:true}));
  expect(screen.getByLabelText('HTML body').value).toBe(approved.html_body);
  expect(screen.queryByRole('button',{name:'Approve'})).toBeNull();
  fireEvent.change(screen.getByLabelText('HTML body'),{target:{value:'<p>Current wording</p>'}});
  fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Reviewed wording'}});
  fireEvent.click(screen.getByRole('button',{name:'Save changes'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/templates/4?direct=true',
    expect.objectContaining({html_body:'<p>Current wording</p>',expected_revision:'revision'}),'PUT'));
});

it('guards changed template content and allows an unchanged draft to close',async()=>{
  const request=vi.fn(async()=>({items:[]}));
  render(<DocumentTemplateStudio request={request} session={{...admin,role_codes:['ADMIN']}}/>);
  const open=await screen.findByRole('button',{name:'New template'});
  const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  try{
    fireEvent.click(open);
    fireEvent.click(screen.getByRole('button',{name:'Close',exact:true}));
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.click(open);
    const body=screen.getByLabelText('HTML body');
    fireEvent.change(body,{target:{value:'<p>Unsaved fixture wording</p>'}});
    fireEvent.keyDown(body,{key:'Escape'});
    expect(body.value).toBe('<p>Unsaved fixture wording</p>');
    expect(screen.getByRole('dialog')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'Close',exact:true}));
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('dialog')).toBeNull();
  }finally{confirm.mockRestore();}
});
