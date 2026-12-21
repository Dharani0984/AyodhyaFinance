// @vitest-environment jsdom
import React from 'react';
import {afterEach,it,expect,vi} from 'vitest';
import {cleanup,render,screen,fireEvent,waitFor} from '@testing-library/react';
import PdfDocumentConfiguration from './PdfDocumentConfiguration';
afterEach(cleanup);
it('selects approved templates only and saves an independent product/stage/language mapping',async()=>{
  const template={id:8,title:'Loan Agreement',doc_code:'ABFPL/PL/LD-14',version:2,stage:'PRE_DISBURSAL',language:'EN',product_code:'PERSONAL_EMPLOYEE',customer_facing:true,include_in_pack:true,html_body:'<p>Test</p>',approval_status:'APPROVED'};
  const request=vi.fn(async(path,payload,method)=>method==='POST'?{id:4}:path.includes('/templates?')?{items:[template,{...template,id:9,title:'Draft insurance',doc_code:'INSURANCE',approval_status:'DRAFT'}]}:{items:[]});
  render(<PdfDocumentConfiguration request={request} products={[{product_code:'PERSONAL_EMPLOYEE',product_name:'Personal / Employee Loan'}]} session={{employee_id:1}}/>);
  const agreement=await screen.findByRole('checkbox',{name:/Loan Agreement/});
  expect(screen.getByRole('checkbox',{name:/Draft insurance/}).disabled).toBe(true);
  fireEvent.click(agreement);
  fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Configure agreement'}});
  fireEvent.click(screen.getByRole('button',{name:'Save mapping draft'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/execution-mappings',{
    product_code:'PERSONAL_EMPLOYEE',execution_stage:'POST_OPS',language:'EN',template_ids:[8],change_reason:'Configure agreement',expected_version:0
  },'POST'));
});
