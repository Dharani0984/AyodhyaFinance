import {expect,it} from 'vitest';
import PdfDocumentConfiguration from './PdfDocumentConfiguration';
import WorkflowDocumentConfiguration from './WorkflowDocumentConfiguration';

it('the former PDF mapping component uses the authoritative configuration editor',()=>{
  expect(PdfDocumentConfiguration).toBe(WorkflowDocumentConfiguration);
});
