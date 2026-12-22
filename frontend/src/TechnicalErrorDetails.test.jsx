import React from 'react';
import {describe,expect,it} from 'vitest';
import {render,screen} from '@testing-library/react';
import TechnicalErrorDetails from './TechnicalErrorDetails.jsx';

describe('development error details',()=>{
  it('only renders allowlisted support metadata, not raw error data',()=>{
    const {container}=render(<TechnicalErrorDetails failure={{requestId:'request-1',technicalDetails:{
      method:'POST',status:500,exception_summary:'OperationalError',traceback:'secret',
      request_path:'/api/private',diagnostics:{password:'secret'}
    }}}/>);
    expect(screen.getByText('Show technical details')).toBeTruthy();
    expect(container.textContent).toContain('OperationalError');
    expect(container.textContent).toContain('request-1');
    expect(container.textContent).not.toContain('secret');
    expect(container.textContent).not.toContain('/api/private');
  });
  it('renders nothing without technical metadata',()=>{
    const {container}=render(<TechnicalErrorDetails failure={{message:'Request failed'}}/>);
    expect(container.firstChild).toBeNull();
  });
});
