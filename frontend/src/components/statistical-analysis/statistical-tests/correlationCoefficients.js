/**
 * The coefficients of the hub's correlation tab.
 *
 * Each has the name under which Guardian is asked about it. Until December 2026 the tab asked
 * Guardian about Pearson's r whichever coefficient was chosen, so a rank correlation was judged by
 * the assumptions of a linear one. It asks about the coefficient that was chosen.
 *
 * `method` is what the correlation route is sent. `inTheMatrix` says whether the correlation
 * matrix, which is computed in the browser, has the coefficient; it has no Kendall's tau.
 * `exportTest` is the name under which the code export and the debugger know the test, and null
 * where they do not know it. `rSquared` says whether the tab shows the square of the coefficient
 * beside it, as the share of the variance that is explained. It is that for Pearson's r alone: the
 * square of a rank correlation, Spearman's rho or Kendall's tau, is no share of a variance, and is
 * not shown.
 */
export const COEFFICIENTS = {
  pearson: {
    label: 'Pearson r', symbol: 'r', inTheList: 'Pearson r (Linear)', guardianTest: 'pearson', method: 'pearson',
    inTheMatrix: true, exportTest: 'pearson_correlation', rSquared: true,
  },
  spearman: {
    label: 'Spearman ρ', symbol: 'ρ', inTheList: 'Spearman ρ (Rank/Monotonic)', guardianTest: 'spearman', method: 'spearman',
    inTheMatrix: true, exportTest: 'spearman_correlation', rSquared: false,
  },
  kendall: {
    label: "Kendall's τ", symbol: 'τ', inTheList: "Kendall's τ (Rank/Concordance)", guardianTest: 'kendall', method: 'kendall',
    inTheMatrix: false, exportTest: null, rSquared: false,
  },
};

/** The test that Guardian is asked about when this coefficient is chosen. */
export const guardianTestFor = (coefficient) => COEFFICIENTS[coefficient].guardianTest;
