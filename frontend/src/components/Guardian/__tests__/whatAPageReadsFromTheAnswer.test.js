/**
 * What the pages read from an answer of Guardian, and where a test that it names runs.
 *
 * The client used to hold a table from each design to "its" rank test, and corrected the tests that the server named
 * with it. The registry names them by the design now, each with the reason; the client prints what it is given.
 *
 * The six answers are the captured ones (fixtures/guardianExport.json; a test of the backend fails when the server no
 * longer gives them).
 */
import fixture from './fixtures/guardianExport.json';
import { doesNotRun, labelOf, notAssessed, testAssessed, testReplaced, testsNamed } from '../theAnswer';
import { ANOVA_PAGE, HUB, RANK_TESTS_PAGE, WHERE_A_TEST_RUNS, handOverTo } from '../whereATestRuns';

const answers = Object.fromEntries(fixture.cases.map((c) => [c.label, c.check]));

describe('the answer', () => {
  test('names the test that was assessed, in the words of the answer', () => {
    expect(fixture.cases.map((c) => testAssessed(c.check))).toEqual([
      "Welch's t-test", "Student's t-test (equal variances)", "Welch's t-test", "Fisher's exact test",
      'Paired t-test', "Welch's t-test",
    ]);
    // the check of one column for normality is about no test
    expect(testAssessed({ procedure: null })).toBeNull();
    expect(testAssessed(null)).toBeNull();
  });

  test('names the test that was requested only where another one runs in its place', () => {
    expect(fixture.cases.map((c) => testReplaced(c.check))).toEqual([null, null, null, 'Chi-square test of independence', null, null]);
  });

  test('says which tests it names, in its order, each with its own reason', () => {
    expect(testsNamed(answers['a critical finding, and the test runs'])).toEqual([
      { test: 'welch_t_test', label: "Welch's t-test", because: answers['a critical finding, and the test runs'].recommendations[0].because },
    ]);
    // a test that runs in the place of the requested one is named without a reason of its own: the sentence of the answer gives it
    expect(testsNamed(answers['another test runs'])).toEqual([{ test: 'fisher_exact', label: "Fisher's exact test", because: null }]);
    // two tests, each with the reason that stands beside its own name
    expect(testsNamed({
      alternative_tests: ['mann_whitney', 'welch_t_test'],
      recommendations: [{ test: 'welch_t_test', because: 'Variances differ.' }, { test: 'mann_whitney', because: 'Not normal.' }],
    }).map(({ test, because }) => [test, because])).toEqual([['mann_whitney', 'Not normal.'], ['welch_t_test', 'Variances differ.']]);
    expect(testsNamed(answers['nothing is violated'])).toEqual([]);
    expect(testsNamed(null)).toEqual([]);
  });

  test('says what was not assessed', () => {
    expect(notAssessed(answers['nothing is declared']).map((each) => each.assumption)).toEqual(['independence', 'outcome_type']);
    expect(notAssessed({})).toEqual([]);
  });

  test('stops a test only when it says so: a finding is no stop, and neither is an answer without a verdict', () => {
    expect(fixture.cases.map((c) => doesNotRun(c.check))).toEqual([false, false, true, true, false, false]);
    expect([null, undefined, {}, { can_proceed: null }, { guardian: { assessed: false } }].map(doesNotRun)).toEqual([false, false, false, false, false]);
    expect(doesNotRun({ can_proceed: true, violations: [{ severity: 'critical' }] })).toBe(false);
  });

  test('a name without words is shown as it is, and never left out', () => {
    expect(labelOf({}, 'kruskal_wallis')).toBe('kruskal wallis');
    expect(labelOf({ test_labels: { kruskal_wallis: 'Kruskal-Wallis test' } }, 'kruskal_wallis')).toBe('Kruskal-Wallis test');
  });
});

describe('where a named test runs', () => {
  const groups = { Control: [1, 2, 3, 4], Treated: [5, 6, 7, 8] };
  const three = { ...groups, Other: [2, 4, 6, 8] };

  test('every name leads to a page but the sign test, which no page asks for', () => {
    const without = Object.entries(WHERE_A_TEST_RUNS).filter(([, where]) => !where).map(([test]) => test);
    expect(without).toEqual(['sign_test']);
    Object.values(WHERE_A_TEST_RUNS).filter(Boolean).forEach(({ page, path }) => {
      expect(page.length).toBeGreaterThan(5);
      expect([HUB, RANK_TESTS_PAGE, ANOVA_PAGE]).toContain(path);
    });
  });

  test('two groups are handed over for the Mann-Whitney test, with the names that they have', () => {
    expect(handOverTo('mann_whitney', { groups }, "Welch's t-test")).toEqual({
      fromGuardian: true, autoRun: true, selectedTest: 'mann-whitney', datasetLabel: "Imported from your Welch's t-test",
      dataGroups: [{ name: 'Control', values: [1, 2, 3, 4] }, { name: 'Treated', values: [5, 6, 7, 8] }],
    });
  });

  test('pairs are handed over for the signed-rank test, and only when every value has its partner', () => {
    expect(handOverTo('wilcoxon_signed_rank', { pairs: [[1, 2, 3], [4, 5, 6]] }).pairedData).toEqual({ before: [1, 2, 3], after: [4, 5, 6] });
    expect(handOverTo('wilcoxon_signed_rank', { pairs: [[1, 2, 3], [4, 5]] })).toBeNull();
    // one column, or two groups, are no pairs
    expect(handOverTo('wilcoxon_signed_rank', { groups })).toBeNull();
  });

  test('two groups are never handed over for a test of pairs, nor pairs for a test of groups', () => {
    expect(handOverTo('mann_whitney', { pairs: [[1, 2, 3], [4, 5, 6]] })).toBeNull();
    expect(handOverTo('mann_whitney', { groups: three })).toBeNull();
  });

  test('two groups and more are handed over for Kruskal-Wallis; three conditions of one length for Friedman', () => {
    expect(handOverTo('kruskal_wallis', { groups }).dataGroups).toHaveLength(2);
    expect(handOverTo('kruskal_wallis', { groups: three }).selectedTest).toBe('kruskal-wallis');
    expect(handOverTo('friedman', { groups: three }).selectedTest).toBe('friedman');
    expect(handOverTo('friedman', { groups })).toBeNull();
    expect(handOverTo('friedman', { groups: { ...three, Other: [2, 4] } })).toBeNull();
  });

  test('a group of one value is not handed over, and no test that the page does not run', () => {
    expect(handOverTo('kruskal_wallis', { groups: { A: [1, 2], B: [3] } })).toBeNull();
    for (const test of ['welch_t_test', 'spearman', 'fisher_exact', 'sign_test', 'constructor', undefined]) {
      expect(handOverTo(test, { groups, pairs: [[1, 2], [3, 4]] })).toBeNull();
    }
  });

  test('the arrays are copied, so that the other page cannot change those of this one', () => {
    const source = { A: [1, 2], B: [3, 4] };
    handOverTo('mann_whitney', { groups: source }).dataGroups[0].values.push(999);
    expect(source.A).toEqual([1, 2]);
  });
});
