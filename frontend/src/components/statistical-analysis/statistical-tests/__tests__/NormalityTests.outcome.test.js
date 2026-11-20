/**
 * The Normality tab asks for a normality check of one column, not for a test. What comes back is
 * shown as it is: no test, no decision, no score.
 */
import { normalityOutcomeAsReport } from '../normalityOutcome';

const outcome = (extra) => ({
  assumption: 'normality', status: 'satisfied', is_normal: true, assessed: true, test_name: 'Shapiro-Wilk',
  statistic: 0.98, p_value: 0.81, severity: 'none', reason: null, message: '', n: 20,
  missing_removed: 0, ...extra,
});

test('a column that passed: listed as checked, nothing else is claimed', () => {
  const report = normalityOutcomeAsReport(outcome());
  expect(report.assumptions_checked).toEqual(['normality']);
  expect(report.violations).toEqual([]);
  expect(report.not_evaluable).toEqual([]);
  expect(report).toMatchObject({ procedure: null, status: null, confidence_score: null, alternative_tests: [] });
});

test('a violation carries the statistic and the p-value of the check', () => {
  const report = normalityOutcomeAsReport(outcome({
    status: 'violated', is_normal: false, severity: 'critical', statistic: 0.48, p_value: 2.25e-7,
    message: 'Normality rejected in the column (W = 0.4833, p = 2.25e-7); smallest n = 20.',
  }));
  expect(report.violations).toEqual([{
    assumption: 'normality', test_name: 'Shapiro-Wilk', severity: 'critical', p_value: 2.25e-7, statistic: 0.48,
    message: 'Normality rejected in the column (W = 0.4833, p = 2.25e-7); smallest n = 20.',
  }]);
  // The check names no other test, and an answer that held advice would not be passed on.
  const advised = normalityOutcomeAsReport(outcome({ status: 'violated', recommendation: 'Use a rank test instead.' }));
  expect(advised.violations[0]).not.toHaveProperty('recommendation');
  expect(report.can_proceed).toBe(true);        // a diagnostic stops nothing
});

test('a column that could not be assessed is not listed as checked and is not a pass', () => {
  const report = normalityOutcomeAsReport(outcome({
    status: 'not_evaluable', is_normal: null, assessed: false, reason: 'heavily_tied', p_value: null, statistic: null,
    message: 'Normality was not assessed for the column: only 2 distinct values.',
  }));
  expect(report.assumptions_checked).toEqual([]);
  expect(report.violations).toEqual([]);
  expect(report.not_evaluable).toEqual([{
    assumption: 'normality', test_name: 'Shapiro-Wilk', reason: 'heavily_tied',
    message: 'Normality was not assessed for the column: only 2 distinct values.',
  }]);
});

test('missing values that were left out are said', () => {
  expect(normalityOutcomeAsReport(outcome({ n: 18, missing_removed: 2 })).notes)
    .toEqual(['2 missing value(s) were left out; 18 values were checked.']);
  expect(normalityOutcomeAsReport(outcome()).notes).toEqual([]);
});

test('nothing that is not an outcome becomes a report', () => {
  expect(normalityOutcomeAsReport(null)).toBeNull();
  expect(normalityOutcomeAsReport(undefined)).toBeNull();
  expect(normalityOutcomeAsReport('satisfied')).toBeNull();
});
