/**
 * What the T-Test module asks the Guardian check: the test it computes, under that test's name,
 * on the columns it computes it on.
 *
 * It asked about "t_test" whatever it computed, and for a paired test it sent the differences as
 * one column, so the check could not see that the design was paired.
 */
import { guardianRequestForTTest } from '../ttestGuardianRequest';

const first = [5.1, 6.2, 7.3, 8.4];
const second = [4.9, 6.0, 7.9, 8.0];

test('two samples with "Assume equal variances" on: Student\'s test, by its name', () => {
  expect(guardianRequestForTTest('two-sample', true, first, second)).toEqual({
    data: { group1: first, group2: second }, testType: 'student_t', options: {},
  });
});

test("two samples with it off: Welch's test", () => {
  expect(guardianRequestForTTest('two-sample', false, first, second)).toEqual({
    data: { group1: first, group2: second }, testType: 'welch_t_test', options: {},
  });
});

test('paired: both columns, as a paired t-test, never the differences as one column', () => {
  const request = guardianRequestForTTest('paired', true, first, second);
  expect(request).toEqual({ data: { first, second }, testType: 'paired_t', options: { design: 'paired' } });
  expect(Object.values(request.data)).toHaveLength(2);
});

test('one sample: the one-sample test, with the mean it is compared with', () => {
  expect(guardianRequestForTTest('one-sample', true, first, null, 5)).toEqual({ data: first, testType: 'one_sample_t', options: { mu0: 5 } });
  // a field that holds no number names no mean
  expect(guardianRequestForTTest('one-sample', true, first, null, NaN)).toEqual({ data: first, testType: 'one_sample_t', options: {} });
});

test('no kind of t-test is asked about under the bare name "t_test"', () => {
  for (const kind of ['one-sample', 'two-sample', 'paired']) {
    for (const equalVariance of [true, false]) {
      expect(guardianRequestForTTest(kind, equalVariance, first, second).testType).not.toBe('t_test');
    }
  }
});
