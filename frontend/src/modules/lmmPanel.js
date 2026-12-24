/**
 * What the Linear Mixed Model tab shows of a fit, read from the answer of
 * POST /api/v1/core/mixed/lmm/fit/ as the server sends it:
 *
 *   fixed_effects            { parameter: { estimate, std_error, z_value, p_value, ... } }
 *   random_effects_variance  { Intercept, Slope? }
 *   residual_variance        number
 *   aic, bic                 null for the default fit
 *   converged, warnings      what the fitter reported
 */
const isNumber = (value) => typeof value === 'number' && Number.isFinite(value);

/** One row for each fixed effect, in the order the server sends them. */
export const fixedEffectRows = (fit) => {
  const effects = fit ? fit.fixed_effects : null;
  if (!effects || typeof effects !== 'object' || Array.isArray(effects)) return [];
  return Object.entries(effects).map(([parameter, effect]) => ({
    parameter,
    estimate: effect.estimate,
    stdError: effect.std_error,
    statistic: effect.z_value,
    pValue: effect.p_value,
  }));
};

/**
 * The variance components that were estimated. `percentOfTotal` is the component's share of the
 * intercept and residual variance, and is given for a random-intercept model only: the variance
 * of a random slope is on another scale (it multiplies the squared predictor), so there is no
 * total it is a share of.
 */
export const varianceComponentRows = (fit) => {
  const variance = (fit && fit.random_effects_variance) || {};
  const rows = [];
  if (isNumber(variance.Intercept)) rows.push({ component: 'Random intercept', variance: variance.Intercept });
  if (isNumber(variance.Slope)) rows.push({ component: 'Random slope', variance: variance.Slope });
  if (fit && isNumber(fit.residual_variance)) rows.push({ component: 'Residual', variance: fit.residual_variance });

  const hasSlope = rows.some((row) => row.component === 'Random slope');
  const total = rows.reduce((sum, row) => sum + row.variance, 0);
  return rows.map((row) => ({
    ...row,
    sd: Math.sqrt(row.variance),
    percentOfTotal: !hasSlope && total > 0 ? (100 * row.variance) / total : null,
  }));
};

/**
 * The share of the variance that lies between groups, in percent, for a random-intercept model
 * whose two components were both estimated; null otherwise.
 */
export const betweenGroupShare = (fit) => {
  const rows = varianceComponentRows(fit);
  const intercept = rows.find((row) => row.component === 'Random intercept');
  const residual = rows.find((row) => row.component === 'Residual');
  return intercept && residual ? intercept.percentOfTotal : null;
};

/**
 * The predicted random effects of each group (BLUPs), read from the answer of
 * POST /api/v1/core/mixed/lmm/random-effects/ as the server sends it:
 *
 *   blups  { group: { Group: number, <slope variable>?: number } }
 *
 * "Group" is the name the fitter gives the random intercept. The server sends no standard error
 * and no interval for a prediction, so there is none to show. (The tab read `effects.intercept`
 * and `effects.slopes`, which the server never sent, and stayed empty after every fit.)
 */
export const randomEffectRows = (answer) => {
  const blups = answer ? answer.blups : null;
  if (!blups || typeof blups !== 'object' || Array.isArray(blups)) return { columns: [], rows: [] };
  const columns = [];
  const rows = Object.entries(blups).map(([group, effects]) => {
    const values = {};
    Object.entries(effects && typeof effects === 'object' ? effects : {}).forEach(([name, value]) => {
      const column = name === 'Group' ? 'Intercept' : name;
      if (!columns.includes(column)) columns.push(column);
      values[column] = isNumber(value) ? value : null;
    });
    return { group, values };
  });
  return { columns, rows };
};

/** What is said about convergence: never a success while the fitter left a warning. */
export const convergenceNote = (fit) => {
  const warnings = fit && Array.isArray(fit.warnings) ? fit.warnings.filter((text) => typeof text === 'string' && text) : [];
  if (!fit || fit.converged !== true) {
    return { severity: 'warning', text: 'Warning: Model may not have converged. Results should be interpreted with caution.', warnings };
  }
  if (warnings.length > 0) {
    return { severity: 'warning', text: 'The fitter reports convergence, with the warnings below.', warnings };
  }
  return { severity: 'success', text: 'Model converged successfully', warnings };
};
