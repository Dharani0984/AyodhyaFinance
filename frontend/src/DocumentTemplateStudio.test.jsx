import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {describe,expect,it,vi} from 'vitest';
import DocumentTemplateStudio from './DocumentTemplateStudio.jsx';

const admin={access_admin:true,employee_id:11,role_codes:['ADMIN']};

describe('Document template studio',()=>{
  it('creates a product-specific HTML draft and inserts dynamic placeholders',async()=>{
    const request=vi.fn((path,payload,method)=>path==='/documents/templates'
      ?Promise.resolve({id:8,version:1,approval_status:'DRAFT'})
      :Promise.resolve({items:[]}));
    render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE',is_active:true}]} session={admin} initialProductCode="PERSONAL_EMPLOYEE"/>);
    fireEvent.click(await screen.findByRole('button',{name:'New HTML template'}));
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
    render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE',is_active:true}]} session={admin}/>);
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

it('persists a product-specific Post-Ops assignment and opt-in condition',async()=>{
  const request=vi.fn(async(path,payload,method)=>method==='POST'?{id:9,version:1}:{items:[]});
  render(<DocumentTemplateStudio request={request} products={[{product_code:'PERSONAL_EMPLOYEE'}]} session={admin} initialProductCode="PERSONAL_EMPLOYEE"/>);
  fireEvent.click(await screen.findByRole('button',{name:'New HTML template'}));
  fireEvent.change(screen.getByLabelText('Document code'),{target:{value:'MY-INSURANCE'}});
  fireEvent.change(screen.getByLabelText('Document title'),{target:{value:'Insurance form'}});
  fireEvent.change(screen.getByLabelText(/Workflow assignment/),{target:{value:'POST_OPS'}});
  fireEvent.change(screen.getByLabelText(/Condition JSON/),{target:{value:'{"insurance_elected":true}'}});
  fireEvent.change(screen.getByLabelText('HTML body'),{target:{value:'<p>Insurance test wording</p>'}});
  fireEvent.click(screen.getByRole('button',{name:'Save draft version'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/templates',expect.objectContaining({
    product_code:'PERSONAL_EMPLOYEE',condition_json:{insurance_elected:true,execution_stage:'POST_OPS'}
  }),'POST'));
});
