import {describe, expect, it} from 'vitest';
import {applicationErrorToast, mapApplicationFieldErrors} from './applicationFieldErrors';

describe('Application form validation mapping', () => {
  it('maps FastAPI missing fields and nested field locations to visible control names', () => {
    expect(mapApplicationFieldErrors({responseData: {detail: {
      message: 'Invalid application',
      missing_fields: ['customer_name', 'application.borrower.pan_number'],
      errors: [{loc: ['body', 'payload', 'current_address'], msg: 'Invalid address'}],
    }}})).toEqual({customer_name: 'Customer name is required.', pan: 'PAN is required.', current_address: 'Invalid address'});
  });

  it('provides a short count toast and leaves non-field errors unmapped', () => {
    expect(applicationErrorToast({one: 'x', two: 'y', three: 'z'})).toBe('3 fields need attention.');
    expect(mapApplicationFieldErrors(new Error('Service unavailable'))).toEqual({});
  });
});
