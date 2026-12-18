/**
 * The hub's one-way ANOVA: its tab computes the classical F test and says so.
 *
 * The route computes Welch's ANOVA for a request that names only the design ("one_way"). The hub
 * asked with that name. It asks for the classical test by its own name now, so the tab still
 * computes what it says.
 */
import { runOneWayAnova } from '../hubTestService';

const GROUPS = [[5.1, 4.8, 6.0, 5.5], [5.6, 5.9, 6.4, 5.2], [7.9, 9.4, 6.6, 10.8]];
const ANSWER = {
  anova_type: 'one_way_anova',
  procedure: 'one_way_anova',
  test_name: 'One-way ANOVA (equal variances)',
  high_precision_result: {
    f_statistic: '7.5200000000000000000000000000000000000000000000000', p_value: '0.0120', df_between: 2, df_within: 9,
    ss_between: '21.5', ss_within: '12.9', ms_between: '10.75', ms_within: '1.43', eta_squared: '0.625', omega_squared: '0.52', cohen_f: '1.29',
  },
};

let bodies;
beforeEach(() => {
  bodies = [];
  global.fetch = jest.fn(async (url, init) => {
    bodies.push({ url: String(url), body: JSON.parse(init.body) });
    return { ok: true, json: async () => ANSWER };
  });
});
afterEach(() => {
  delete global.fetch;
});

test("a request that names no test asks for Welch's ANOVA, by its name in the registry", async () => {
  await runOneWayAnova(GROUPS);
  expect(bodies).toHaveLength(1);
  expect(bodies[0].body.anova_type).toBe('welch_anova');
  await runOneWayAnova(GROUPS, 'welch_anova');
  expect(bodies[1].body.anova_type).toBe('welch_anova');
});

test('the classical one-way test is asked for by its name in the registry', async () => {
  await runOneWayAnova(GROUPS, 'one_way_anova');
  expect(bodies).toHaveLength(1);
  expect(bodies[0].url).toMatch(/\/stats\/anova\/$/);
  expect(bodies[0].body.anova_type).toBe('one_way_anova');
  expect(bodies[0].body.groups).toEqual(GROUPS);
  expect(bodies[0].body).not.toHaveProperty('post_hoc');
});

test('the name of the test that ran is read from the answer, with the numbers of the table', async () => {
  const result = await runOneWayAnova(GROUPS, 'one_way_anova');
  expect([result.procedure, result.procedureLabel]).toEqual(['one_way_anova', 'One-way ANOVA (equal variances)']);
  expect(result.tableNote).toBeNull();
  expect([result.fStatistic, result.dfBetween, result.dfWithin, result.pValue]).toEqual([7.52, 2, 9, 0.012]);
});

test('an answer that names no test leaves the two names empty', async () => {
  global.fetch = jest.fn(async () => ({ ok: true, json: async () => ({ high_precision_result: ANSWER.high_precision_result }) }));
  const result = await runOneWayAnova(GROUPS);
  expect([result.procedure, result.procedureLabel]).toEqual([null, null]);
});
