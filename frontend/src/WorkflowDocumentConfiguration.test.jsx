import React from 'react';
import {render,screen,fireEvent,waitFor,within,cleanup} from '@testing-library/react';
import {expect,it,vi,afterEach} from 'vitest';
import WorkflowDocumentConfiguration from './WorkflowDocumentConfiguration';

afterEach(cleanup);
const products=[{product_code:'PERSONAL_EMPLOYEE',sub_product_code:'EMPLOYEE',product_name:'Personal / Employee'}];
const rules=[{name:'KFS',template_id:1,generation_stage:'SANCTION',verification_stage:'SANCTION',requirement:'MANDATORY',condition:'ALWAYS',signing_method:'DIGITAL',signers:['borrower'],estamp:false,per_guarantor:false,order:1}];
const approved={id:1,title:'KFS',doc_code:'LD-02',version:1,language:'EN',approval_status:'APPROVED',html_body:'<p>Approved wording</p>'};
it('shows all stages and saves an independent sub-product draft',async()=>{
  const request=vi.fn(async(url)=>url.includes('/templates')?{items:[approved]}:{items:[],suggested_rules:rules});
  render(<WorkflowDocumentConfiguration request={request} products={products} session={{employee_id:1}}/>);
  await screen.findByDisplayValue('KFS');
  for(const name of ['Application','Pre-Ops','Credit','Pre-Sanction','Sanction','Post-Ops','QC','Disbursal','Post-Disbursement']){
    expect(screen.getByRole('region',{name:name+' document configuration'})).toBeTruthy();
  }
  expect(screen.queryByLabelText('Stage')).toBeNull();
  const save=screen.getByRole('button',{name:'Save configuration draft'});
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Configure KFS'}});
  fireEvent.click(save);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/workflow-configurations',expect.objectContaining({product_code:'PERSONAL_EMPLOYEE',sub_product_code:'EMPLOYEE',rules}), 'POST'));
});

it('adds a rule in the selected stage, shows prior mappings, and never selects draft templates',async()=>{
  const request=vi.fn(async url=>url.includes('/templates')?{items:[approved,{...approved,id:2,title:'Agreement draft',approval_status:'DRAFT'}]}:
    {items:[{id:4,version:1,maker_id:1,approval_status:'DRAFT',rules}],legacy_mappings:[{id:9,version:1,execution_stage:'POST_OPS',approval_status:'APPROVED',template_ids:[2]}]});
  render(<WorkflowDocumentConfiguration request={request} products={products} session={{employee_id:1}}/>);
  await screen.findByDisplayValue('KFS');
  expect(screen.getByRole('button',{name:'Approve configuration'}).disabled).toBe(true);
  expect(screen.getByText('Earlier execution mappings (read-only)')).toBeTruthy();
  const section=screen.getByRole('region',{name:'Post-Ops document configuration'});
  fireEvent.click(within(section).getByRole('button',{name:'Add Post-Ops document'}));
  expect(within(section).getByDisplayValue('New document')).toBeTruthy();
  expect(within(section).getByLabelText('Generation stage').value).toBe('POST_OPS');
  expect(within(section).queryByRole('option',{name:/Agreement draft/})).toBeNull();
  expect(request.mock.calls.some(([url])=>url.includes('/execution-mappings'))).toBe(false);
});

it('does not allow a failed configuration load to overwrite an existing scope',async()=>{
  const request=vi.fn(async()=>{throw new Error('Configuration unavailable');});
  render(<WorkflowDocumentConfiguration request={request} products={products} session={{employee_id:1}}/>);
  await screen.findByRole('alert');
  expect(screen.getByRole('button',{name:'Save configuration draft'}).disabled).toBe(true);
  expect(screen.getByRole('button',{name:'Add Post-Ops document'}).disabled).toBe(true);
});
