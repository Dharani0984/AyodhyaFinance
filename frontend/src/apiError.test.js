import {describe, expect, it} from 'vitest';
import {formatApiError} from './apiError';

describe('API error messages', () => {
  it('includes each missing readiness check in the user-facing error', () => {
    expect(formatApiError({detail: {message: 'KYC Verification is incomplete', readiness: {items: [
      {done: true, label: 'Consent'},
      {done: false, label: 'PAN', error: 'KYC · PAN is missing'},
      {done: false, label: 'Address'},
    ]}}})).toBe('KYC Verification is incomplete · KYC · PAN is missing · Address');
  });

  it('does not expose raw error objects when detail is malformed', () => {
    expect(formatApiError({detail: [{type: 'missing'}]})).toBe('Check the entered values.');
    expect(formatApiError({detail: {}})).toBe('Check the entered values.');
  });
});
