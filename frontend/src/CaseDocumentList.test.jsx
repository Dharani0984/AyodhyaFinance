// @vitest-environment jsdom
import React from 'react';
import {afterEach,it,expect} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import CaseDocumentList from './CaseDocumentList.jsx';
import CaseInfoPopup from './CaseInfoPopup.jsx';
afterEach(cleanup);
const file={id:1,file_name:'sample.pdf',mime_type:'application/pdf',review_status:'VERIFIED',uploaded_at:'2026-12-31T10:00:00Z'};
it('opens a document preview above its supporting document dialog without replacing the page',()=>{
 render(<><h1>Customer Details</h1><CaseInfoPopup label="Supporting Documents"><CaseDocumentList files={[file]} urlFor={()=>'/api/sample.pdf'}/></CaseInfoPopup></>);
 expect(screen.queryByRole('region',{name:'Supporting document records'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Supporting Documents'}));
 const supporting=screen.getByRole('dialog',{name:'Supporting Documents'});
 fireEvent.click(within(supporting).getByRole('button',{name:'Preview sample.pdf'}));
 const preview=screen.getByRole('dialog',{name:'sample.pdf'});
 expect(within(preview).getByTitle('Preview sample.pdf').getAttribute('src')).toBe('/api/sample.pdf');
 fireEvent.click(within(preview).getByRole('button',{name:'Close details'}));
 expect(screen.queryByRole('dialog',{name:'sample.pdf'})).toBeNull();
 expect(screen.getByRole('dialog',{name:'Supporting Documents'})).toBeTruthy();
 fireEvent.click(within(supporting).getByRole('button',{name:'Close details'}));
 expect(screen.getByRole('heading',{name:'Customer Details'})).toBeTruthy();
});
