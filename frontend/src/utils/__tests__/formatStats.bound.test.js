/**
 * A p-value that is a bound prints as a bound.
 *
 * Above 5,000 values the server computes the Anderson-Darling statistic, whose p-value comes from an
 * approximation with a smallest value, 1e-12. It sends that value with a flag. Printed through
 * formatPValue it read "1.00e-12", which no calculation returned.
 */
import { formatPValue, formatPValueOrBound, formatPClauseOrBound } from '../formatStats';

describe('formatPValueOrBound', () => {
  test('a flagged p-value prints as "< value"', () => {
    expect(formatPValueOrBound(1e-12, true)).toBe('< 1e-12');
    expect(formatPClauseOrBound(1e-12, true)).toBe('p < 1e-12');
    expect(formatPClauseOrBound(1e-12, true, 'p-value')).toBe('p-value < 1e-12');
  });

  test('without the flag it prints as every other p-value', () => {
    for (const flag of [false, undefined, null, 'true', 1]) {
      expect(formatPValueOrBound(1e-12, flag)).toBe(formatPValue(1e-12));
      expect(formatPValueOrBound(0.0312, flag)).toBe('0.0312');
    }
    expect(formatPValue(1e-12)).toBe('1.00e-12');
    expect(formatPClauseOrBound(0.0312, false)).toBe('p = 0.0312');
    expect(formatPClauseOrBound(0, false)).toBe('p < 2.2e-16');
  });

  test('a flag next to no p-value prints no bound', () => {
    expect(formatPValueOrBound(null, true)).toBe('—');
    expect(formatPValueOrBound(undefined, true)).toBe('—');
    expect(formatPValueOrBound(NaN, true)).toBe('—');
    expect(formatPValueOrBound(0, true)).toBe('< 2.2e-16');
  });
});
