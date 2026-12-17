/**
 * Where a test that Guardian names runs on this site, by the name that the server gives it.
 *
 * Which test fits is the server's to say, and it says so with the reason. This file knows only the page that runs a
 * test, so that a name leads somewhere. It holds no way from one test to another. A test of the backend holds it to the
 * registry: every test that an answer can name has a line here.
 */
export const HUB = '/statistical-analysis-tools';
export const RANK_TESTS_PAGE = '/modules/nonparametric-real';
export const ANOVA_PAGE = '/modules/anova';

export const WHERE_A_TEST_RUNS = {
  welch_t_test: { page: 'Parametric Tests, in the analysis hub', path: HUB },
  paired_t: { page: 'Parametric Tests, in the analysis hub', path: HUB },
  one_sample_t: { page: 'Parametric Tests, in the analysis hub', path: HUB },
  welch_anova: { page: 'ANOVA, design One-Way', path: ANOVA_PAGE },
  repeated_measures_anova: { page: 'ANOVA, design Repeated Measures', path: ANOVA_PAGE },
  mann_whitney: { page: 'Non-Parametric Tests', path: RANK_TESTS_PAGE },
  wilcoxon_signed_rank: { page: 'Non-Parametric Tests (for pairs of measurements)', path: RANK_TESTS_PAGE },
  kruskal_wallis: { page: 'Non-Parametric Tests', path: RANK_TESTS_PAGE },
  friedman: { page: 'Non-Parametric Tests', path: RANK_TESTS_PAGE },
  spearman: { page: 'Correlation, in the analysis hub', path: HUB },
  fisher_exact: { page: 'Categorical Tests, in the analysis hub', path: HUB },
  // The server computes the sign test; no page asks for it.
  sign_test: null,
};

// The tests of the page of the rank tests: its own name for each, and the form in which it takes the data.
const OF_THE_RANK_TESTS_PAGE = {
  mann_whitney: { selectedTest: 'mann-whitney', groups: (n) => n === 2 },
  kruskal_wallis: { selectedTest: 'kruskal-wallis', groups: (n) => n >= 2 },
  friedman: { selectedTest: 'friedman', groups: (n) => n >= 3, sameLength: true },
  wilcoxon_signed_rank: { selectedTest: 'wilcoxon', pairs: true },
};

/**
 * What the page of the rank tests needs to run a named test on the data of another page (its `location.state`), or null
 * when these data are not in the form of that test: the page then has nothing to run, and the name leads to it without data.
 *
 * @param {string} test - the test, by the name that the answer gives it
 * @param {Object} data - { groups: { name: values } } for groups or conditions, { pairs: [first, second] } for pairs
 * @param {string} from - the test that was requested, in words
 */
export const handOverTo = (test, { groups = {}, pairs = null } = {}, from = 'other test') => {
  if (!Object.keys(OF_THE_RANK_TESTS_PAGE).includes(test)) return null;
  const target = OF_THE_RANK_TESTS_PAGE[test];
  const base = { fromGuardian: true, autoRun: true, selectedTest: target.selectedTest, datasetLabel: `Imported from your ${from}` };
  if (target.pairs) {
    const [before, after] = pairs || [];
    if (!before || !after || before.length < 2 || before.length !== after.length) return null;
    return { ...base, pairedData: { before: [...before], after: [...after] } };
  }
  const dataGroups = Object.entries(groups).map(([name, values]) => ({ name, values: [...values] }));
  if (!target.groups(dataGroups.length) || dataGroups.some((group) => group.values.length < 2)) return null;
  if (target.sameLength && new Set(dataGroups.map((group) => group.values.length)).size !== 1) return null;
  return { ...base, dataGroups };
};
