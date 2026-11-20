/**
 * The check of equal variances as a route reports it beside its test, and how a page words it.
 * The four answers below are what POST /api/v1/stats/ttest/ returned for two samples.
 */
import { describeEqualVariance, formatDegreesOfFreedom } from '../equalVarianceCheck';

const WELCH = {
  procedure: 'welch_t', reported_as: 'information', reason: "Not an assumption of Welch's test.", counterpart: null,
  status: 'violated', is_met: null, severity: null, test_name: 'Brown-Forsythe (median-centred Levene)',
  test_statistic: 7.164009986556563, p_value: 0.018066439653817084, message: 'Variances differ (ratio 10.40, p = 0.0181).',
};
const STUDENT = {
  procedure: 'independent_t', reported_as: 'assumption',
  reason: 'The pooled variance is wrong when variances differ, most of all with unequal n.', counterpart: 'welch_t',
  status: 'violated', is_met: false, severity: 'warning', test_name: 'Brown-Forsythe (median-centred Levene)',
  test_statistic: 7.164009986556563, p_value: 0.018066439653817084, message: 'Variances differ (ratio 10.40, p = 0.0181).',
};
const STUDENT_MET = { ...STUDENT, status: 'satisfied', is_met: true, severity: null, test_statistic: 0.3442622950819679, p_value: 0.566720847380131, message: '' };
const NOT_MADE = {
  procedure: 'welch_t', reported_as: 'information', reason: "Not an assumption of Welch's test.", counterpart: null,
  status: 'not_evaluated', is_met: null, severity: null, test_name: null, test_statistic: null, p_value: null,
  message: 'The check was not made: no group varies.',
};

describe('describeEqualVariance', () => {
  test("for Welch's test the check is information, whatever it found", () => {
    expect(describeEqualVariance(WELCH)).toEqual({
      severity: 'info', verdict: 'For information',
      detail: "Not an assumption of Welch's test. Variances differ (ratio 10.40, p = 0.0181).", pValue: 0.018066439653817084,
    });
    const equal = describeEqualVariance({ ...WELCH, status: 'satisfied', message: '' });
    expect([equal.severity, equal.verdict, equal.detail]).toEqual(['info', 'For information', "Not an assumption of Welch's test."]);
  });

  test("for Student's test it is an assumption: not met, with the reason", () => {
    expect(describeEqualVariance(STUDENT)).toEqual({
      severity: 'warning', verdict: 'Not met',
      detail: 'Variances differ (ratio 10.40, p = 0.0181). The pooled variance is wrong when variances differ, most of all with unequal n.',
      pValue: 0.018066439653817084,
    });
  });

  test("for Student's test it is an assumption: met", () => {
    expect(describeEqualVariance(STUDENT_MET)).toEqual({ severity: 'success', verdict: 'Met', detail: '', pValue: 0.566720847380131 });
  });

  test('a check that could not be made is not evaluated, and is never met', () => {
    expect(describeEqualVariance(NOT_MADE)).toEqual({
      severity: 'info', verdict: 'Not evaluated', detail: 'The check was not made: no group varies.', pValue: null,
    });
    // also when an answer says "met" beside a status that is no result
    expect(describeEqualVariance({ ...STUDENT, status: 'not_evaluated', is_met: true }).verdict).toBe('Not evaluated');
    expect(describeEqualVariance({ ...STUDENT, status: 'not_applicable', is_met: true }).verdict).toBe('Not evaluated');
  });

  test('an answer of the older shape says only whether the check was met', () => {
    expect(describeEqualVariance({ is_met: true, p_value: 0.4 })).toEqual({ severity: 'success', verdict: 'Met', detail: '', pValue: 0.4 });
    expect(describeEqualVariance({ is_met: false, p_value: 0.01 }).verdict).toBe('Not met');
  });

  test('nothing to describe', () => {
    expect(describeEqualVariance(null)).toBeNull();
    expect(describeEqualVariance(undefined)).toBeNull();
    expect(describeEqualVariance('violated')).toBeNull();
  });
});

describe('formatDegreesOfFreedom', () => {
  test.each([
    [14, '14'], ['14', '14'], ['8.333516861521982', '8.33'], [9.5521, '9.55'], ['7.0', '7'], [0, '0'],
    [null, '—'], [undefined, '—'], ['', '—'], ['abc', '—'], [NaN, '—'], [Infinity, '—'],
  ])('%p is printed as %p', (df, printed) => {
    expect(formatDegreesOfFreedom(df)).toBe(printed);
  });
});
