// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it} from 'vitest';
import {cleanup, render, screen} from '@testing-library/react';
import TechnicalErrorDetails from './TechnicalErrorDetails.jsx';

afterEach(cleanup);

describe('development error details',()=>{
  it('shows a copyable reference, path, summary and traceback only when returned by the API',()=>{
    const failure={requestId:'request-1',technicalDetails:{reference_id:'request-1',
      request_path:'/api/los/credit/cases/6/appraisal/terms-preview',
      exception_summary:'OperationalError: database unavailable',traceback:'Traceback details'}};
    const {container}=render(<TechnicalErrorDetails failure={failure}/>);
    expect(screen.getByText('Show technical details')).toBeTruthy();
    expect(container.textContent).toContain('/api/los/credit/cases/6/appraisal/terms-preview');
    expect(container.textContent).toContain('OperationalError: database unavailable');
    expect(screen.getByLabelText('Technical traceback').value).toBe('Traceback details');
  });

  it('renders nothing when the server does not return development diagnostics',()=>{
    const {container}=render(<TechnicalErrorDetails failure={{message:'Request failed'}}/>);
    expect(container.firstChild).toBeNull();
  });

  it('shows document pack provenance diagnostics in the technical details panel',()=>{
    const failure={technicalDetails:{diagnostics:{application_id:7,kyc:[{field:'current_address',exists:false,
      table:'los.application_sections',key:'payload.address'}],pack_data_builder_placeholders:[]}}};
    render(<TechnicalErrorDetails failure={failure}/>);
    expect(screen.getByLabelText('Document pack data diagnostics').textContent).toContain('payload.address');
    expect(screen.getByLabelText('Document pack data diagnostics').textContent).toContain('current_address');
  });
});
