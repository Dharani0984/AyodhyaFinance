// @vitest-environment jsdom
import React from 'react';
import {afterEach,expect,it} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {SigningPreview,signingStatus} from './SigningDocuments.jsx';

afterEach(cleanup);
it('uses pending, in-progress, completed, not-applicable and test-only states without fabricated status',()=>{
  const original={id:1},signed={id:2};
  expect(signingStatus({}).tone).toBe('pending');
  expect(signingStatus({original}).tone).toBe('progress');
  expect(signingStatus({original,signed}).tone).toBe('progress');
  expect(signingStatus({original,signed,accepted:true}).tone).toBe('complete');
  expect(signingStatus({original,signed,accepted:true,simulated:true}).tone).toBe('neutral');
  expect(signingStatus({original,signed,accepted:true,outdated:true}).tone).toBe('pending');
  expect(signingStatus({notApplicable:true}).tone).toBe('neutral');
});
it('opens original-only PDFs and never offers a missing signed PDF',()=>{
  render(<SigningPreview label="Loan Agreement" original={{id:1}} urlFor={doc=>'/documents/'+doc.id}/>);
  fireEvent.click(screen.getByRole('button',{name:'Preview Loan Agreement'}));
  const dialog=screen.getByRole('dialog',{name:'Loan Agreement'});
  expect(within(dialog).getByTitle('Original PDF – Loan Agreement').getAttribute('src')).toBe('/documents/1');
  expect(within(dialog).queryByRole('button',{name:'Signed PDF'})).toBeNull();
  expect(within(dialog).queryByText('Signing information')).toBeNull();
});
