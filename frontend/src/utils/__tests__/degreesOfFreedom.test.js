/** Degrees of freedom as the pages print them: Welch's are fractional, Student's are whole. */
import { formatDegreesOfFreedom } from '../degreesOfFreedom';

test.each([
  [14, '14'], ['14', '14'], ['8.333516861521982', '8.33'], [9.5521, '9.55'], ['7.0', '7'], [0, '0'],
  [null, '—'], [undefined, '—'], ['', '—'], ['abc', '—'], [NaN, '—'], [Infinity, '—'],
])('%p is printed as %p', (df, printed) => {
  expect(formatDegreesOfFreedom(df)).toBe(printed);
});
