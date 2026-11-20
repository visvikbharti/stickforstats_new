/**
 * How a page words the check of equal variances that a route reports beside its test
 * (`assumptions.equal_variance` in an answer of POST /api/v1/stats/ttest/).
 *
 * The route says what the check is for the test that ran. For Welch's test equal variances are no
 * assumption: the check is reported for information and is neither met nor unmet. For Student's
 * test it is an assumption, and the answer carries the reason and the test named beside it. A
 * check that could not be made is "not evaluated"; it is never shown as met.
 */
const EVALUATED = ['satisfied', 'violated'];

export const describeEqualVariance = (check) => {
  if (!check || typeof check !== 'object') return null;
  const pValue = typeof check.p_value === 'number' && Number.isFinite(check.p_value) ? check.p_value : null;
  const said = (...parts) => parts.filter((part) => typeof part === 'string' && part !== '').join(' ');

  // An answer of an older shape says only whether the check was met.
  if (check.status === undefined && typeof check.is_met === 'boolean') {
    return { severity: check.is_met ? 'success' : 'warning', verdict: check.is_met ? 'Met' : 'Not met', detail: '', pValue };
  }
  if (!EVALUATED.includes(check.status)) {
    return { severity: 'info', verdict: 'Not evaluated', detail: said(check.message) || 'The check was not made.', pValue: null };
  }
  if (check.reported_as === 'information') {
    return { severity: 'info', verdict: 'For information', detail: said(check.reason, check.message), pValue };
  }
  if (check.is_met === true) {
    return { severity: 'success', verdict: 'Met', detail: said(check.message), pValue };
  }
  return { severity: 'warning', verdict: 'Not met', detail: said(check.message, check.reason), pValue };
};

/** Degrees of freedom as a page prints them: whole as they are, fractional (Welch's) with two decimals. */
export const formatDegreesOfFreedom = (df) => {
  if (df === null || df === undefined || df === '') return '—';
  const value = Number(df);
  if (!Number.isFinite(value)) return '—';
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
};
