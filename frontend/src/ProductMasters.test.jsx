import React from 'react';
import {fireEvent,render,screen,waitFor} from '@testing-library/react';
import {describe,it,expect,vi} from 'vitest';
import ProductMasters from './ProductMasters';
import PolicyMaster from './PolicyMaster';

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

it('admin sees current product tabs and saves terms with frozen mappings in one request',async()=>{
  const fee={id:21,charge_code:'FEE',name:'Fee',version:1,status:'APPROVED',effective_from:'2026-01-01'};
  const request=vi.fn(async(path,payload,method)=>{
    if(path==='/masters/products')return {items:[{...draft,is_effective:false},approved]};
    if(path==='/masters/charges')return {items:[fee]};
    if(path==='/masters/documents')return {items:catalogue};
    if(path.endsWith('/mappings'))return {charges:[{charge_version_id:21,is_applicable:true}],documents:[{document_version_id:1}]};
    if(path==='/masters/products/10?direct=true'&&method==='PUT')return {...approved,id:12,rate_max_pa:30};
    if(path.endsWith('/history'))return {items:[approved]};
    throw Error('unexpected '+path);
  });
  render(<ProductMasters request={request} session={{role_codes:['SUPER_ADMIN'],access_admin:true}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Personal / Employee Loan',exact:true}));
  const dialog=await screen.findByRole('dialog',{name:'Product details'});
  expect(dialog.textContent).not.toContain('VERSION 1');
  expect(screen.queryByLabelText('Effective from')).toBeNull();
  fireEvent.change(screen.getByLabelText('Rate max (% p.a.)'),{target:{value:'30'}});
  const save=screen.getByRole('button',{name:'Save changes'});
  await waitFor(()=>expect(save.disabled).toBe(false));
  fireEvent.click(save);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/masters/products/10?direct=true',expect.objectContaining({
    rate_max_pa:30,charge_items:[{charge_version_id:21,is_applicable:true}],document_items:[{document_version_id:1,needs_review:false}]
  }),'PUT'));
});


it('admin edits the active policy, not a newer pending record, without effective dates',async()=>{
  const current={id:1,product_code:'GLOBAL_DEFAULT',policy_key:'foir_max_pct',version:1,status:'APPROVED',policy_value:40,effective_from:'2026-01-01',description:'Maximum FOIR'};
  const request=vi.fn(async(path,payload,method)=>{
    if(path==='/policies')return {items:[{...current,id:2,version:2,status:'DRAFT_PENDING_APPROVAL',policy_value:80},current]};
    if(path==='/masters/products')return {items:[]};
    if(path==='/policies/1?direct=true'&&method==='PUT')return {...current,policy_value:45};
    throw Error('unexpected '+path);
  });
  render(<PolicyMaster request={request} session={{role_codes:['SUPER_ADMIN']}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Open',exact:true}));
  const value=screen.getByRole('spinbutton',{name:'Policy value'});
  expect(value.value).toBe('40');
  fireEvent.change(value,{target:{value:'45'}});
  fireEvent.change(screen.getByLabelText('Change / decision reason'),{target:{value:'Annual review'}});
  fireEvent.click(screen.getByRole('button',{name:'Save changes'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/policies/1?direct=true',{policy_value:45,description:'Maximum FOIR',change_reason:'Annual review'},'PUT'));
});

it('stamping rules use the direct current save and retained history',async()=>{
  const {default:StampingRules}=await import('./StampingRules');
  const rule={id:1,state_code:'ZZ',document_type:'KFS',rule_json:{calculation:'FLAT',amount:'10'},cap_amount:null,status:'ACTIVE',approval_status:'APPROVED'};
  const request=vi.fn(async(path,payload,method)=>{
    if(path.endsWith('/history'))return {items:[rule]};
    if(method==='POST')return {id:2};
    return {items:[rule]};
  });
  render(<StampingRules request={request}/>);
  await screen.findByRole('cell',{name:'ZZ'});
  fireEvent.click(screen.getByRole('button',{name:'Open',exact:true}));
  expect(screen.queryByLabelText('Effective from')).toBeNull();
  expect(screen.getByRole('button',{name:'Save current rule'}).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Amount',{exact:true}),{target:{value:'20'}});
  fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Fixture correction'}});
  fireEvent.click(screen.getByRole('button',{name:'Save current rule'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/stamp-duty-rules?direct=true',expect.objectContaining({expected_id:1,rule_json:{calculation:'FLAT',amount:'20'}}),'POST'));
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  fireEvent.click(screen.getByRole('button',{name:'View history',exact:true}));
  expect(await screen.findByRole('dialog',{name:'Stamping rule history'})).toBeTruthy();
});

it('offers deviation and company fields using the existing current policy master',async()=>{
  const request=vi.fn(async(path)=>path==='/masters/products'?{items:[approved]}:{items:[]});
  render(<PolicyMaster request={request} session={{role_codes:['SUPER_ADMIN']}}/>);
  const select=screen.getByLabelText('Policy to configure');
  fireEvent.change(select,{target:{value:'credit_deviation_approval_matrix'}});
  expect(screen.getByText(/Enter rules with deviation_type/)).toBeTruthy();
  fireEvent.change(select,{target:{value:'company_profile'}});
  expect(screen.getByText(/Use Global default with legal_name/)).toBeTruthy();
  expect(screen.getByLabelText('Scope').value).toBe('GLOBAL_DEFAULT');
  expect(screen.queryByLabelText('Effective from')).toBeNull();
});

it('saves current checklist mapping as admin without a new loan terms version',async()=>{
  const {default:ProductDocumentMapping}=await import('./ProductDocumentMapping');
  const request=vi.fn(async(path,payload,method)=>{
    if(method==='POST')return {id:2};
    return {product_version_id:10,product_version:1,required_codes:['aadhaar'],active_items:[{document_version_id:1,mandatory:true,needs_review:false}],history:[]};
  });
  render(<ProductDocumentMapping request={request} session={{employee_id:4,role_codes:['ADMIN']}} products={[approved]} documents={catalogue} initialProductId={10}/>);
  await screen.findByText('Loan terms unchanged');
  fireEvent.click(screen.getByRole('checkbox',{name:'Include PAN v1'}));
  fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Add PAN as approved'}});
  fireEvent.click(screen.getByRole('button',{name:'Save current mapping'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/masters/document-mappings/PERSONAL_EMPLOYEE/STANDARD?direct=true',expect.objectContaining({product_version_id:10,expected_active_id:null,expected_pending_id:null,items:[{document_version_id:1,mandatory:true,needs_review:false},{document_version_id:2,mandatory:true,needs_review:false}]}),'POST'));
  expect(screen.queryByRole('button',{name:'Submit mapping for approval'})).toBeNull();
});
