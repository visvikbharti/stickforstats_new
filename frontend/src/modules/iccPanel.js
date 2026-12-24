/**
 * What the ICC panel of the Mixed Models page prints beside and under the coefficient.
 *
 * `null >= 0.25` is false in JavaScript, so a coefficient the server could not compute fell
 * through every step of the reliability ladder into its last one: "Poor reliability". And an
 * interval without bounds was printed as "[, ]".
 */
const isNumber = (value) => typeof value === 'number' && Number.isFinite(value);

/** The line under the numbers: the reliability band of a coefficient, or why there is none. */
export const iccVerdict = (result) => {
  const icc = result ? result.icc_value : undefined;
  if (!isNumber(icc)) {
    const given = result && typeof result.not_evaluated === 'string' ? result.not_evaluated : '';
    const reason = given || 'not evaluated';
    return { evaluated: false, severity: 'warning', text: reason.charAt(0).toUpperCase() + reason.slice(1) };
  }
  if (icc >= 0.75) return { evaluated: true, severity: 'success', text: 'Excellent reliability (ICC ≥ 0.75)' };
  if (icc >= 0.5) return { evaluated: true, severity: 'info', text: 'Moderate to good reliability (0.5 ≤ ICC < 0.75)' };
  if (icc >= 0.25) return { evaluated: true, severity: 'warning', text: 'Poor to moderate reliability (0.25 ≤ ICC < 0.5)' };
  return { evaluated: true, severity: 'error', text: 'Poor reliability (ICC < 0.25)' };
};

/** The interval as text, or a dash when either bound is missing. */
export const iccInterval = (result) => {
  const lower = result ? result.ci_lower : undefined;
  const upper = result ? result.ci_upper : undefined;
  return isNumber(lower) && isNumber(upper) ? `[${lower.toFixed(2)}, ${upper.toFixed(2)}]` : '-';
};
