import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import ProductMasters from './ProductMasters';

const approved={id:10,product_code:'PERSONAL_EMPLOYEE',sub_product_code:'STANDARD',product_name:'Personal / Employee Loan',version:1,is_active:true,is_effective:true,approval_status:'APPROVED',category:'UNSECURED',repayment_type:'EMI',effective_from:'2026-01-01',configuration:{required_documents:['aadhaar','pan']}};
const draft={...approved,id:11,version:2,approval_status:'DRAFT_PENDING_APPROVAL'};
const catalogue=[
  {id:1,name:'Aadhaar',document_type:'AADHAAR',version:1,status:'APPROVED',allowed_formats:['pdf'],max_size_mb:10,mandatory:true,applicant_type:'BORROWER',mapped_products:[{product_version_id:10,product_name:approved.product_name,sub_product_code:'STANDARD',version:1,effective:true,approval_status:'APPROVED'}]},
  {id:2,name:'PAN',document_type:'PAN',version:1,status:'APPROVED',allowed_formats:['pdf'],max_size_mb:10,mandatory:true,applicant_type:'BORROWER',mapped_products:[]},
];
function setup(session){
  let products=[approved], assigned=[{document_version_id:1,needs_review:false}];
  const request=vi.fn(async(path,payload,method)=>{
    if(path==='/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD'&&method==='POST')return {id:1};
    if(path==='/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD')return {product_version_id:10,product_version:1,required_codes:['aadhaar','pan'],active_items:[{document_version_id:1,mandatory:true,needs_review:false}],history:[]};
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
  it('shows exact product mapping, submits missing mandatory document without changing approved version',async()=>{
    const request=setup({can_edit_policy:true});
    expect(await screen.findByText('Effective product',{exact:false})).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Product / version'),{target:{value:'10'}});
    fireEvent.change(screen.getByLabelText('Product mapping'),{target:{value:'UNMAPPED'}});
    expect(screen.getByRole('row',{name:/PAN/})).toBeTruthy();
    expect(screen.queryByRole('row',{name:/^Aadhaar/})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Open product document mapping'}));
    expect(await screen.findByText(/Missing mandatory mappings: PAN/i)).toBeTruthy();
    fireEvent.click(screen.getByRole('checkbox',{name:'Include PAN v1'}));
    fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Repair missing PAN'}});
    fireEvent.click(screen.getByRole('button',{name:'Submit mapping for approval'}));
    await waitFor(()=>expect(request).toHaveBeenCalledWith('/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD',{product_version_id:10,expected_active_id:null,expected_pending_id:null,change_reason:'Repair missing PAN',items:[{document_version_id:1,mandatory:true,needs_review:false},{document_version_id:2,mandatory:true,needs_review:false}]},'POST'));
    expect(request.mock.calls.some(([path,,method])=>path.startsWith('/masters/products/')&&method==='PUT')).toBe(false);
  });
  it('allows checker to view mappings but not create a new draft or edit approved mapping',async()=>{
    setup({can_approve_policy:true});
    await screen.findByText('Effective product',{exact:false});
    fireEvent.change(screen.getByLabelText('Product / version'),{target:{value:'10'}});
    fireEvent.click(screen.getByRole('button',{name:'Open product document mapping'}));
    await screen.findByText(/Missing mandatory mappings: PAN/i);
    expect(screen.queryByRole('button',{name:'Create new draft version'})).toBeNull();
    expect(screen.getByRole('checkbox',{name:'Include PAN v1'}).disabled).toBe(true);
  });
});

it('shows searchable product names and opens the existing product editor',async()=>{
  const request=vi.fn(async path=>{
    if(path==='/masters/products')return {items:[approved,{...approved,id:12,product_code:'HOUSING',product_name:'Housing Loan'}]};
    if(path.endsWith('/mappings'))return {charges:[],documents:[]};
    return {items:[]};
  });
  render(<ProductMasters request={request} session={{access_admin:true}}/>);
  expect(await screen.findByRole('button',{name:'Personal / Employee Loan',exact:true})).toBeTruthy();
  fireEvent.change(screen.getByRole('searchbox',{name:'Search products'}),{target:{value:'housing'}});
  expect(screen.queryByRole('button',{name:'Personal / Employee Loan',exact:true})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Housing Loan',exact:true}));
  expect(await screen.findByRole('dialog',{name:'Product details and approval'})).toBeTruthy();
});
