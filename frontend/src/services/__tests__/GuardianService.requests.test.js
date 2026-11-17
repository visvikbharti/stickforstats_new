/**
 * The Guardian service: what a check sends, and what an export sends.
 *
 * An export built a request of its own from the column the page handed it (for a two-group test,
 * one column), with no design and no declaration. It now re-sends the request of the check whose
 * report is on the screen, unchanged.
 */
import guardianService from '../GuardianService';

const GROUPS = { a: [1, 2, 3, 4], b: [2, 3, 4, 6] };

let calls;

beforeEach(() => {
  calls = [];
  global.fetch = jest.fn(async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) });
    return {
      ok: true,
      json: async () => ({ status: 'clear', procedure: 'paired_t', violations: [] }),
      blob: async () => new Blob(['%PDF']),
    };
  });
});

afterEach(() => {
  delete global.fetch;
});

test('a check sends only what it was given', async () => {
  await guardianService.checkAssumptions(GROUPS, 'welch_t', 0.01);
  expect(calls[0].body).toEqual({ data: GROUPS, test_type: 'welch_t', alpha: 0.01 });

  await guardianService.checkAssumptions(GROUPS, 'paired_t', 0.05, {
    design: 'paired', matched: true, outcomeType: 'continuous', observationOrder: 'sequential',
    unitIds: [['s1', 's2', 's3', 's4'], ['s1', 's2', 's3', 's4']],
  });
  expect(calls[1].body).toEqual({
    data: GROUPS, test_type: 'paired_t', alpha: 0.05, design: 'paired', matched: true,
    outcome_type: 'continuous', observation_order: 'sequential',
    unit_ids: [['s1', 's2', 's3', 's4'], ['s1', 's2', 's3', 's4']],
  });
});

test('a declaration of "no" is sent as no, and one that was not made is not sent', async () => {
  await guardianService.checkAssumptions(GROUPS, 'welch_t', 0.05, { declaredIndependent: false, matched: undefined });
  expect(calls[0].body.declared_independent).toBe(false);
  expect(calls[0].body).not.toHaveProperty('matched');
});

test('the null value of a one-sample test is sent, zero included, and only if it is a number', async () => {
  await guardianService.checkAssumptions([1, 2, 3], 'one_sample_t', 0.05, { mu0: 0 });
  await guardianService.checkAssumptions([1, 2, 3], 'one_sample_t', 0.05, { mu0: 2.5 });
  await guardianService.checkAssumptions([1, 2, 3], 'one_sample_t', 0.05, { mu0: NaN });
  await guardianService.checkAssumptions([1, 2, 3], 'one_sample_t', 0.05, { mu0: '2.5' });
  expect(calls.map((c) => c.body.mu0)).toEqual([0, 2.5, undefined, undefined]);
});

test('an export sends the request of the check again, unchanged', async () => {
  const options = { design: 'paired', outcomeType: 'continuous' };
  const report = await guardianService.checkAssumptions(GROUPS, 'paired_t', 0.01, options);
  const checked = calls[0].body;

  await guardianService.exportJSON(report);
  await guardianService.exportPDF(report);

  expect(calls.map((c) => c.url.replace(/^.*\/guardian/, ''))).toEqual(['/check/', '/export/json/', '/export/pdf/']);
  expect(calls[1].body).toEqual(checked);
  expect(calls[2].body).toEqual(checked);
  expect(checked).toMatchObject({ design: 'paired', outcome_type: 'continuous', alpha: 0.01 });
});

test('a copy of the report made by a page exports the same request', async () => {
  const report = await guardianService.checkAssumptions(GROUPS, 'student_t', 0.05, { declaredIndependent: true });
  const shown = { ...report, alternative_tests: [] };
  await guardianService.exportJSON(shown);
  expect(calls[1].body).toEqual(calls[0].body);
});

test('each report exports its own request', async () => {
  const first = await guardianService.checkAssumptions(GROUPS, 'student_t', 0.05);
  const second = await guardianService.checkAssumptions({ a: [5, 6, 7], b: [1, 2, 9] }, 'welch_t', 0.1);
  await guardianService.exportJSON(first);
  await guardianService.exportJSON(second);
  expect(calls[2].body).toEqual(calls[0].body);
  expect(calls[3].body).toEqual(calls[1].body);
  expect(calls[2].body).not.toEqual(calls[3].body);
});

test('something that is not the report of a check cannot be exported, and nothing is sent', async () => {
  const spy = jest.spyOn(console, 'error').mockImplementation(() => {});
  for (const notAReport of [null, undefined, {}, { test_type: 't_test', violations: [] }, [1, 2, 3], 't_test']) {
    await expect(guardianService.exportPDF(notAReport)).rejects.toThrow('Run it again, then export it.');
    await expect(guardianService.exportJSON(notAReport)).rejects.toThrow('Run it again, then export it.');
    expect(guardianService.requestFor(notAReport)).toBeUndefined();
  }
  expect(calls).toEqual([]);
  spy.mockRestore();
});

test('the requests of the last forty checks are kept, and no more', async () => {
  const first = await guardianService.checkAssumptions(GROUPS, 'student_t', 0.05);
  expect(guardianService.requestFor(first)).toBeDefined();
  let last;
  for (let i = 0; i < 40; i += 1) {
    last = await guardianService.checkAssumptions(GROUPS, 'welch_t', 0.05);
  }
  expect(guardianService.requestFor(first)).toBeUndefined();
  expect(guardianService.requestFor(last)).toBeDefined();
});
