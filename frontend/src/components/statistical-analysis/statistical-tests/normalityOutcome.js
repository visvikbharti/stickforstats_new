/**
 * The answer of the diagnostics-only normality request, in the shape the warning card reads.
 * Nothing is added to it: a column that could not be assessed is listed as not evaluable, never
 * as a pass, and there is no test, no decision and no score.
 */
export const normalityOutcomeAsReport = (outcome) => {
  if (!outcome || typeof outcome !== 'object') return null;
  const assessed = outcome.status === 'satisfied' || outcome.status === 'violated';
  return {
    test_type: 'normality',
    procedure: null,
    status: null,
    can_proceed: true,
    confidence_score: null,
    assumptions_checked: assessed ? ['normality'] : [],
    violations: outcome.status === 'violated'
      ? [{
          assumption: 'normality',
          test_name: outcome.test_name,
          severity: outcome.severity,
          p_value: outcome.p_value,
          statistic: outcome.statistic,
          message: outcome.message,
          recommendation: outcome.recommendation || ''
        }]
      : [],
    not_evaluable: outcome.status === 'not_evaluable'
      ? [{ assumption: 'normality', test_name: outcome.test_name, reason: outcome.reason, message: outcome.message }]
      : [],
    alternative_tests: [],
    information: [],
    notes: outcome.missing_removed
      ? [`${outcome.missing_removed} missing value(s) were left out; ${outcome.n} values were checked.`]
      : []
  };
};
