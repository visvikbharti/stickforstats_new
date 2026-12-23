/**
 * Regression tests for null-safe stat formatters (robustness audit 2026-06-04, fe-crash follow-up).
 *
 * Guards the crash class where a numeric formatter (.toFixed/.toExponential) was
 * called on a backend-nullable value -> "Cannot read properties of null" ->
 * white-screen. The genomics page of that time, which ran a test for every gene, hit this on
 * adjusted_p_value (null for failed-test / zero-variance genes).
 */

import { formatPValue, formatNumber, formatSixSignificant, compareWithMissingLast } from './formatStats';

const DASH = '—';

describe('formatPValue', () => {
  it('renders a placeholder for null / undefined / NaN (no crash)', () => {
    expect(formatPValue(null)).toBe(DASH);
    expect(formatPValue(undefined)).toBe(DASH);
    expect(formatPValue(NaN)).toBe(DASH);
  });

  it('uses scientific notation below 0.001', () => {
    expect(formatPValue(0.0001)).toBe('1.00e-4');
    expect(formatPValue(1.34e-35)).toBe('1.34e-35');
  });

  it('uses fixed 4 decimals at or above 0.001', () => {
    expect(formatPValue(0.03)).toBe('0.0300');
    expect(formatPValue(0.5)).toBe('0.5000');
  });
});

describe('formatNumber', () => {
  it('renders a placeholder for missing values', () => {
    expect(formatNumber(null)).toBe(DASH);
    expect(formatNumber(undefined)).toBe(DASH);
    expect(formatNumber(NaN)).toBe(DASH);
  });

  it('formats real numbers to the requested precision', () => {
    expect(formatNumber(3.14159, 2)).toBe('3.14');
    expect(formatNumber(1, 0)).toBe('1');
  });
});

describe('compareWithMissingLast', () => {
  it('sorts missing values last regardless of direction', () => {
    expect(compareWithMissingLast(null, 0.5, 'asc')).toBe(1);
    expect(compareWithMissingLast(0.5, null, 'asc')).toBe(-1);
    expect(compareWithMissingLast(null, 0.5, 'desc')).toBe(1);
    expect(compareWithMissingLast(0.5, null, 'desc')).toBe(-1);
    expect(compareWithMissingLast(null, null, 'asc')).toBe(0);
  });

  it('orders present values normally', () => {
    expect(compareWithMissingLast(0.1, 0.2, 'asc')).toBeLessThan(0);
    expect(compareWithMissingLast(0.1, 0.2, 'desc')).toBeGreaterThan(0);
  });

  it('a failed-test gene (null p) never sorts to the most-significant top', () => {
    const genes = [{ p: null }, { p: 0.5 }, { p: 0.01 }];
    const asc = [...genes].sort((a, b) => compareWithMissingLast(a.p, b.p, 'asc'));
    expect(asc.map((g) => g.p)).toEqual([0.01, 0.5, null]);
  });
});

describe('formatSixSignificant', () => {
  it('rounds a number to six significant digits', () => {
    expect(formatSixSignificant(14.105663219)).toBe('14.1057');
    expect(formatSixSignificant(-1.3449342576123503)).toBe('-1.34493');
    expect(formatSixSignificant(280.08916856317136)).toBe('280.089');
    expect(formatSixSignificant(0.5015072606096839)).toBe('0.501507');
    expect(formatSixSignificant(1234567.89)).toBe('1234570');
  });

  it('prints no trailing zeros, and a whole number stays whole', () => {
    expect(formatSixSignificant(2.5)).toBe('2.5');
    expect(formatSixSignificant(18)).toBe('18');
    expect(formatSixSignificant(0)).toBe('0');
    expect(formatSixSignificant(0.51)).toBe('0.51');
  });

  it('uses scientific notation below 1e-6', () => {
    expect(formatSixSignificant(0.000123456789)).toBe('0.000123457');
    expect(formatSixSignificant(1.23456789e-7)).toBe('1.23457e-7');
  });

  it("reads the server's long decimal strings", () => {
    expect(formatSixSignificant('-8.6617013131302910540300793932505604890876456526992')).toBe('-8.6617');
    expect(formatSixSignificant('5.4593746560036878105938697628621229725446757246637')).toBe('5.45937');
    expect(formatSixSignificant('12')).toBe('12');
    expect(formatSixSignificant('7.7615315650003952552146497347420289454645218856193E-8')).toBe('7.76153e-8');
  });

  it('renders a placeholder for a missing value or a text that is no number (no crash)', () => {
    expect(formatSixSignificant(null)).toBe(DASH);
    expect(formatSixSignificant(undefined)).toBe(DASH);
    expect(formatSixSignificant(NaN)).toBe(DASH);
    expect(formatSixSignificant('')).toBe(DASH);
    expect(formatSixSignificant('N/A')).toBe(DASH);
    expect(formatSixSignificant({})).toBe(DASH);
    expect(formatSixSignificant(true)).toBe(DASH);
  });

  it('prints an infinite value as a sign, not as a number', () => {
    expect(formatSixSignificant(Infinity)).toBe('∞');
    expect(formatSixSignificant(-Infinity)).toBe('-∞');
  });
});
