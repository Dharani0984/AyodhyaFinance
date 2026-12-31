import React from 'react';
import {fireEvent,render,screen,waitFor,within} from '@testing-library/react';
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
    if(path.startsWith('/documents/workflow-configurations?'))return {items:[{id:4,version:1,maker_id:11,approval_status:'DRAFT',rules:[{name:'KFS',template_id:1,generation_stage:'SANCTION',verification_stage:'SANCTION',requirement:'MANDATORY',condition:'ALWAYS',signing_method:'MANUAL',signers:['borrower'],estamp:false,per_guarantor:false,order:10}]}]};
    if(path.startsWith('/documents/templates'))return {items:[{id:1,title:'KFS',doc_code:'ABFPL/PL/LD-02',product_code:'PERSONAL_EMPLOYEE',stage:'PRE_DISBURSAL',language:'EN',version:1,approval_status:'APPROVED',html_body:'<p>Synthetic test only</p>',signers:['borrower'],required_fields:[],condition_json:{},sort_order:10}]};
    if(path==='/masters/products/10/mappings')return {charges:[],documents:[{document_version_id:1}]};
    if(path==='/masters/products/11/mappings')return {charges:[],documents:assigned};
    if(path==='/masters/products/10'&&method==='PUT'){products=[draft,approved];return draft;}
    if(path==='/masters/products/11/documents'&&method==='PUT'){assigned=payload.items;return {items:assigned};}
    throw Error('unexpected request '+path);
  });
  render(<ProductMasters request={request} session={session} initialTab="Documents"/>);
  return request;
}
describe('Single Documents master',()=>{
  it('shows imported documents and removes legacy paths',async()=>{
    setup({role_codes:['SUPER_ADMIN']});
    expect(await screen.findByRole('row',{name:/Aadhaar/})).toBeTruthy();
    for (const name of ['Customer document checklist','PDF document configuration','PDF templates'])
      expect(screen.queryByRole('button',{name,exact:true})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'New document'}));
    expect(screen.getByRole('dialog',{name:'Document details'})).toBeTruthy();
    fireEvent.change(within(screen.getByRole('dialog')).getByRole('combobox',{name:'Type',exact:true}),{target:{value:'POST_SANCTION'}});
    expect(within(screen.getByRole('dialog')).getByRole('combobox',{name:'Category',exact:true}).value).toBe('Agreement');
    expect(screen.getByText('Products (none selected = all)')).toBeTruthy();
  });
  it('admin reaches generated rules and template library without extra master navigation; preserves unsaved edits',async()=>{
    const request=setup({role_codes:['ADMIN'],employee_id:11});
    await screen.findByRole('row',{name:/Aadhaar/});
    fireEvent.click(screen.getByRole('button',{name:'Generated PDF rules'}));
    await screen.findByDisplayValue('KFS');
    expect(screen.getByRole('button',{name:'Approve configuration'}).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Review synthetic rule'}});
    fireEvent.click(screen.getByRole('button',{name:'Open template library'}));
    expect(await screen.findByRole('button',{name:'New version'})).toBeTruthy();
    expect(screen.queryByRole('button',{name:'Edit',exact:true})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'Generated PDF rules'}));
    expect(screen.getByLabelText('Change reason').value).toBe('Review synthetic rule');
    fireEvent.click(screen.getByRole('button',{name:'Refresh template choices'}));
    await screen.findByText(/unsaved rule edits are preserved/);
    expect(screen.getByLabelText('Change reason').value).toBe('Review synthetic rule');
    expect(request.mock.calls.some(([, ,method])=>method==='POST'||method==='PUT')).toBe(false);
    fireEvent.click(screen.getByRole('button',{name:'Upload requirements'}));
    expect(screen.getByRole('row',{name:/Aadhaar/})).toBeTruthy();
  });
  it('checker sees documents without edit permission',async()=>{
    setup({can_approve_policy:true});
    await screen.findByRole('row',{name:/Aadhaar/});
    expect(screen.queryByRole('button',{name:'New document'})).toBeNull();
    expect(screen.queryByRole('button',{name:'Generated PDF rules'})).toBeNull();
    expect(screen.queryByRole('button',{name:'Template library'})).toBeNull();
    expect(screen.getByText(/Only master administrators/)).toBeTruthy();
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

it('creates an administrator document with selected parties and product scope',async()=>{
  const request=vi.fn(async(path,payload,method)=>{
    if(path==='/masters/products')return {items:[approved]};
    if(path==='/masters/documents?direct=true'&&method==='POST')return {id:99};
    return {items:[]};
  });
  render(<ProductMasters request={request} session={{role_codes:['SUPER_ADMIN']}} initialTab="Documents"/>);
  fireEvent.click(await screen.findByRole('button',{name:'New document'}));
  const dialog=within(screen.getByRole('dialog'));
  fireEvent.change(dialog.getByRole('textbox',{name:'Document name'}),{target:{value:'Extra bank statement'}});
  fireEvent.click(dialog.getByRole('checkbox',{name:'Co-applicant'}));
  await waitFor(()=>expect(dialog.getByRole('checkbox',{name:'Personal / Employee Loan / STANDARD'})).toBeTruthy());
  fireEvent.click(dialog.getByRole('checkbox',{name:'Personal / Employee Loan / STANDARD'}));
  fireEvent.click(dialog.getByRole('button',{name:'Save changes'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/masters/documents?direct=true',expect.objectContaining({
    document_type:'EXTRA_BANK_STATEMENT',master_config:expect.objectContaining({applies_to:['BORROWER','CO_BORROWER'],products:['PERSONAL_EMPLOYEE|STANDARD'],active:true})
  }),'POST'));
});

it('explains missing document parties and restores focus on Escape',async()=>{
  setup({role_codes:['SUPER_ADMIN']});
  await screen.findByRole('row',{name:/Aadhaar/});
  const opener=screen.getByRole('button',{name:'New document'});
  opener.focus();fireEvent.click(opener);
  const editor=screen.getByRole('dialog',{name:'Document details'});
  expect(document.activeElement).toBe(within(editor).getByRole('button',{name:'Close'}));
  const party=within(editor).getByRole('checkbox',{name:'Applicant',exact:true});
  fireEvent.click(party);
  const save=within(editor).getByRole('button',{name:'Save changes'});
  expect(save.disabled).toBe(true);
  expect(document.getElementById(save.getAttribute('aria-describedby')).textContent).toBe('Select at least one applicable party.');
  const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  try {
    fireEvent.keyDown(document.activeElement,{key:'Escape'});
    expect(screen.getByRole('dialog',{name:'Document details'})).toBe(editor);
    expect(party.checked).toBe(false);
    fireEvent.keyDown(document.activeElement,{key:'Escape'});
    expect(confirm).toHaveBeenCalledTimes(2);
  } finally {confirm.mockRestore();}
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(document.activeElement).toBe(opener);
});

it('protects product edits and closes without prompting after reverting the value',async()=>{
  const request=vi.fn(async path=>path==='/masters/products'?{items:[approved]}:path.endsWith('/mappings')?{charges:[],documents:[]}:{items:[]});
  render(<ProductMasters request={request} session={{role_codes:['SUPER_ADMIN'],access_admin:true}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Personal / Employee Loan',exact:true}));
  const dialog=await screen.findByRole('dialog',{name:'Product details'});
  const rate=within(dialog).getByLabelText('Rate max (% p.a.)');
  const original=rate.value;
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/masters/products/10/mappings'));
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  try{
    fireEvent.change(rate,{target:{value:'37'}});
    fireEvent.keyDown(rate,{key:'Escape'});
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(rate.value).toBe('37');
    fireEvent.change(rate,{target:{value:original}});
    fireEvent.keyDown(rate,{key:'Escape'});
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(request.mock.calls.some(([, ,method])=>method==='PUT'||method==='POST')).toBe(false);
  }finally{confirm.mockRestore();}
});

it('prevents leaving product charge mappings while there are unsaved assignments',async()=>{
  const fee={id:21,charge_code:'FEE',name:'Fixture fee',version:1,status:'APPROVED'};
  const request=vi.fn(async path=>path==='/masters/products'?{items:[approved]}:path==='/masters/charges'?{items:[fee]}:path.endsWith('/mappings')?{charges:[],documents:[]}:{items:[]});
  render(<ProductMasters request={request} session={{role_codes:['SUPER_ADMIN'],access_admin:true}}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Personal / Employee Loan',exact:true}));
  const dialog=await screen.findByRole('dialog',{name:'Product details'});
  fireEvent.click(within(dialog).getByRole('button',{name:'Charges',exact:true}));
  const feeInput=await within(dialog).findByRole('checkbox',{name:/Fixture fee/});
  fireEvent.click(feeInput);
  const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  try{
    fireEvent.click(within(dialog).getByRole('button',{name:'Close product details'}));
    expect(feeInput.checked).toBe(true);
    expect(screen.getByRole('dialog')).toBe(dialog);
    fireEvent.click(within(dialog).getByRole('button',{name:'Close product details'}));
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(request.mock.calls.some(([, ,method])=>method==='PUT'||method==='POST')).toBe(false);
  }finally{confirm.mockRestore();}
});
