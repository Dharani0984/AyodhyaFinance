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
});
