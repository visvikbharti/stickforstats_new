/**
 * How the server computed the p-value of a rank test, in words for the result panel.
 *
 * The server names the method for the Mann-Whitney and the Wilcoxon signed-rank test
 * (`p_value_method`): "exact", "exact, given the ties", "normal approximation" or "normal
 * approximation with the correction for ties". The panel printed "Normal approximation" for
 * every result of these two tests, because it read a field the server never set for them.
 *
 * For the other tests of the tab the server names no method, and the panel keeps what it said.
 */

export const pValueMethodOf = (result) => (result && typeof result.p_value_method === 'string' && result.p_value_method) || null;

export const isExactPValue = (result) => {
  const method = pValueMethodOf(result);
  return method ? method.startsWith('exact') : Boolean(result && result.exact_p_value);
};

/** The chip under the title of the result. */
export const methodChipLabel = (result) => {
  const method = pValueMethodOf(result);
  if (method) return `p-value: ${method}`;
  return isExactPValue(result) ? 'Exact p-value' : 'Normal approximation';
};

/** The words in brackets after "p-value" in the table of the result. */
export const pValueRowNote = (result) => pValueMethodOf(result) || (isExactPValue(result) ? 'exact' : 'normal approximation');
