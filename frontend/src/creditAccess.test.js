import {describe, expect, it} from 'vitest';
import {canReadApplicationLeadQueue, isCreditAnalystOnly, onlyAssignedCreditCases} from './creditAccess.js';

describe('Credit role workspace routing', () => {
  it('routes a Credit Analyst to assigned cases without requiring Application-stage access', () => {
    const session = {role_codes: ['CREDIT_ANALYST']};
    expect(isCreditAnalystOnly(session)).toBe(true);
    expect(canReadApplicationLeadQueue(session)).toBe(false);
  });

  it('keeps the lead queue for users with Application-stage roles and Credit Managers', () => {
    expect(canReadApplicationLeadQueue({role_codes: ['SM', 'CREDIT_ANALYST']})).toBe(true);
    expect(isCreditAnalystOnly({role_codes: ['CREDIT_ANALYST', 'CREDIT_MANAGER']})).toBe(false);
  });

  it('shows only cases assigned to the signed-in analyst', () => {
    expect(onlyAssignedCreditCases([
      {id: 1, assigned_to_me: true}, {id: 2, assigned_to_me: false}, {id: 3},
    ])).toEqual([{id: 1, assigned_to_me: true}]);
  });
});
