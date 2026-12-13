// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen} from '@testing-library/react';
import CreditMyCases from './CreditMyCases.jsx';

afterEach(cleanup);

describe('My Credit cases', () => {
  it('links only the signed-in analyst’s assigned cases', async () => {
    const request = vi.fn().mockResolvedValue({items: [
      {id: 1, application_number: 'APP-CAM-001', product_code: 'PERSONAL_EMPLOYEE', requested_amount: 300000,
        sub_stage: 'Credit Appraisal', assigned_to_me: true, assigned_analyst_name: 'Credit Analyst One'},
      {id: 2, application_number: 'APP-OTHER-002', assigned_to_me: false},
    ]});
    render(<CreditMyCases request={request} branch={1} />);
    expect((await screen.findByRole('link', {name: /APP-CAM-001/})).getAttribute('href')).toBe('?branch=1&case=APP-CAM-001');
    expect(screen.queryByText('APP-OTHER-002')).toBeNull();
    expect(screen.getByText(/Assigned to Credit Analyst One/)).toBeTruthy();
  });

  it('shows a retry action when the Credit queue fails', async () => {
    const request = vi.fn().mockRejectedValueOnce(new Error('private stack details'))
      .mockResolvedValueOnce({items: []});
    render(<CreditMyCases request={request} branch={1} />);
    fireEvent.click(await screen.findByRole('button', {name: 'Retry'}));
    expect(await screen.findByText('No Credit cases are assigned to you.')).toBeTruthy();
    expect(screen.queryByText('private stack details')).toBeNull();
  });
});
