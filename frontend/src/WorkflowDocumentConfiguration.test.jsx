import React from 'react';
import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import WorkflowDocumentConfiguration from './WorkflowDocumentConfiguration';

it('shows suggested stage rules and saves an independent sub-product draft',async()=>{
  const rules=[{name:'KFS',template_id:1,generation_stage:'SANCTION',verification_stage:'SANCTION',requirement:'MANDATORY',condition:'ALWAYS',signing_method:'DIGITAL',signers:['borrower'],estamp:false,per_guarantor:false,order:1}];
  const request=vi.fn(async(url)=>url.includes('/templates')?{items:[{id:1,title:'KFS',version:1,language:'EN',approval_status:'APPROVED'}]}:{items:[],suggested_rules:rules});
  render(<WorkflowDocumentConfiguration request={request} products={[{product_code:'PERSONAL_EMPLOYEE',sub_product_code:'EMPLOYEE',product_name:'Personal / Employee'}]} session={{employee_id:1}}/>);
  await screen.findByDisplayValue('KFS');
  const save=screen.getByRole('button',{name:'Save configuration draft'});
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText('Change reason'),{target:{value:'Configure KFS'}});
  fireEvent.click(save);
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/documents/workflow-configurations',expect.objectContaining({product_code:'PERSONAL_EMPLOYEE',sub_product_code:'EMPLOYEE',rules}), 'POST'));
});
