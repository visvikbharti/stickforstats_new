/**
 * The hub's normality service passes on the server's statement that a p-value is a bound.
 */
import { runNormalityTests } from '../hubTestService';

afterEach(() => jest.resetAllMocks());

const answer = {
  n: 6000, alpha: 0.05, primary_test: 'Anderson-Darling', is_normal: false,
  summary: 'Anderson-Darling (the appropriate test at n = 6000) gives p < 1e-12, so at alpha = 0.05 the data are NOT consistent with a normal distribution.',
  descriptives: {},
  tests: [
    { name: 'Shapiro-Wilk', statistic: null, statistic_label: 'W', p_value: null, p_value_is_upper_bound: null, normal: null, note: 'Not run' },
    { name: 'Anderson-Darling', statistic: 147.42, statistic_label: 'A²', p_value: 1e-12, p_value_is_upper_bound: true, normal: false, note: '' },
    { name: "D'Agostino-Pearson", statistic: 2194.0, statistic_label: 'K²', p_value: 0, p_value_is_upper_bound: false, normal: false, note: '' },
    { name: 'Jarque-Bera', statistic: 9000.1, statistic_label: 'JB', p_value: 0, normal: false, note: '' },
  ],
};

test('the flag reaches the page for the test that carries it, and for no other', async () => {
  global.fetch = jest.fn().mockResolvedValue({ ok: true, status: 200, statusText: 'OK', json: () => Promise.resolve(answer) });
  const result = await runNormalityTests([1, 2, 3]);
  expect(result.tests.map((t) => [t.name, t.pValue, t.pValueIsUpperBound])).toEqual([
    ['Shapiro-Wilk', null, false],
    ['Anderson-Darling', 1e-12, true],
    ["D'Agostino-Pearson", 0, false],
    ['Jarque-Bera', 0, false],        // an answer without the field: not a bound
  ]);
});
