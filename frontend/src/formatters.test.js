import {describe, expect, it} from 'vitest';
import {displayName, formatDate, formatDateTime, formatIndianAmount, maskMobile} from './formatters';

describe('shared UI formatters',()=>{
  it('formats amounts with Indian digit grouping',()=>{
    expect(formatIndianAmount(300000)).toBe('₹ 3,00,000');
    expect(formatIndianAmount('1234567.5')).toBe('₹ 12,34,567.5');
    expect(formatIndianAmount(null)).toBe('—');
  });
  it('formats dates as DD MMM YYYY',()=>{
    expect(formatDate('2026-12-11')).toBe('11 Dec 2026');
    expect(formatDate('')).toBe('—');
  });
  it('formats UTC upload timestamps consistently in Indian time',()=>{
    expect(formatDateTime('2026-12-11T10:00:00')).toBe(formatDateTime('2026-12-11T10:00:00Z'));
    expect(formatDateTime('2026-12-11T10:00:00Z')).toMatch(/03:30/i);
    expect(formatDateTime('invalid')).toBe('—');
  });
  it('masks mobile numbers while retaining the last four digits',()=>{
    expect(maskMobile('9550948939')).toBe('••••••8939');
  });
  it('humanizes raw catalog codes when a display name is missing',()=>{
    expect(displayName('PERSONAL_EMPLOYEE')).toBe('Personal Employee');
    expect(displayName('Personal / Employee Loan')).toBe('Personal / Employee Loan');
  });
});
