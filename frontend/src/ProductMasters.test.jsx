import React from 'react';
import {fireEvent,render,screen,within,waitFor} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import ProductMasters from './ProductMasters';

const approved={id:10,product_code:'PERSONAL_EMPLOYEE',sub_product_code:'STANDARD',product_name:'Personal / Employee Loan',version:1,is_active:true,approval_status:'APPROVED',category:'UNSECURED',repayment_type:'EMI',effective_from:'2026-01-01',configuration:{required_documents:['aadhaar','pan']}};
const draft={...approved,id:11,version:2,approval_status:'DRAFT_PENDING_APPROVAL'};
const catalogue=[
  {id:1,name:'Aadhaar',document_type:'AADHAAR',version:1,status:'APPROVED',allowed_formats:['pdf'],max_size_mb:10,mandatory:true,applicant_type:'BORROWER',mapped_products:[{product_version_id:10,product_name:approved.product_name,sub_product_code:'STANDARD',version:1,effective:true,approval_status:'APPROVED'}]},
  {id:2,name:'PAN',document_type:'PAN',version:1,status:'APPROVED',allowed_formats:['pdf'],max_size_mb:10,mandatory:true,applicant_type:'BORROWER',mapped_products:[]},
];
function setup(session){
  let products=[approved], assigned=[{document_version_id:1,needs_review:false}];
  const request=vi.fn(async(path,payload,method)=>{
    if(path==='/masters/products')return {items:products};
    if(path==='/masters/charges')return {items:[]};
    if(path==='/masters/documents')return {items:catalogue};
    if(path==='/masters/products/10/mappings')return {charges:[],documents:[{document_version_id:1}]};
    if(path==='/masters/products/11/mappings')return {charges:[],documents:assigned};
    if(path==='/masters/products/10'&&method==='PUT'){products=[draft,approved];return draft;}
    if(path==='/masters/products/11/documents'&&method==='PUT'){assigned=payload.items;return {items:assigned};}
    throw Error('unexpected request '+path);
  });
  render(<ProductMasters request={request} session={session} initialTab="Documents"/>);
  return request;
}
describe('Product document mapping',()=>{
  it('shows exact product mapping, creates a draft and saves missing mandatory document without changing approved version',async()=>{
    const request=setup({can_edit_policy:true});
    expect(await screen.findByText('Effective product',{exact:false})).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Product / version'),{target:{value:'10'}});
    fireEvent.change(screen.getByLabelText('Product mapping'),{target:{value:'UNMAPPED'}});
    expect(screen.getByRole('row',{name:/PAN/})).toBeTruthy();
    expect(screen.queryByRole('row',{name:/^Aadhaar/})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Open product document mapping'}));
    const modal=screen.getByRole('dialog');
    expect(await within(modal).findByText(/Missing mandatory mappings: PAN/i)).toBeTruthy();
    expect(within(modal).getByRole('button',{name:'Save document mapping'}).disabled).toBe(true);
    fireEvent.click(within(modal).getByRole('button',{name:'Create new draft version'}));
    await waitFor(()=>{
      expect(within(modal).getByRole('checkbox',{name:/^Aadhaar/}).checked).toBe(true);
      expect(within(modal).getByRole('checkbox',{name:/PAN/}).disabled).toBe(false);
      expect(within(modal).getByRole('button',{name:'Save document mapping'}).disabled).toBe(false);
    });
    fireEvent.click(within(modal).getByRole('checkbox',{name:/PAN/}));
    expect(within(modal).getByRole('checkbox',{name:/^PAN/}).checked).toBe(true);
    fireEvent.click(within(modal).getByRole('button',{name:'Save document mapping'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/masters/products/11/documents',{items:[{document_version_id:1,needs_review:false},{document_version_id:2,needs_review:false}]},'PUT'));
    expect(request.mock.calls.some(([path,,method])=>path==='/masters/products/10/documents'&&method==='PUT')).toBe(false);
  });
  it('allows checker to view mappings but not create a new draft or edit approved mapping',async()=>{
    setup({can_approve_policy:true});
    await screen.findByText('Effective product',{exact:false});
    fireEvent.change(screen.getByLabelText('Product / version'),{target:{value:'10'}});
    fireEvent.click(screen.getByRole('button',{name:'Open product document mapping'}));
    const modal=screen.getByRole('dialog');
    await within(modal).findByText(/Missing mandatory mappings: PAN/i);
    expect(within(modal).queryByRole('button',{name:'Create new draft version'})).toBeNull();
    expect(within(modal).getByRole('button',{name:'Save document mapping'}).disabled).toBe(true);
  });
});
