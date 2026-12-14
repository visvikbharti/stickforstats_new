/**
 * What a user of the hub declares, and what the six requests of its tabs then carry.
 *
 * Guardian cannot see in the values whether every row is another subject, or whether an outcome is
 * a continuous measurement. In its panel the user can say so: two statements, neither ticked
 * beforehand. The request of the check carries what was declared, of what its test asks, and
 * nothing more; the paired test is asked for the outcome alone. A declaration belongs to the data
 * it was made for: with new data nothing is declared. A result that reads "clear" names what its
 * request declared.
 *
 * The six requests: the correlation, the Mann-Whitney test, the table of counts, the t-test of two
 * groups, the one-way ANOVA and the paired t-test. The service and the panel are the real ones;
 * `fetch` is the test's, and it answers a check as the server does: "clear" when what the test
 * needs was declared, "unverified" when it was not.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import ParametricTests from '../ParametricTests';
import NonParametricTests from '../NonParametricTests';
import CorrelationTests from '../CorrelationTests';
import CategoricalTests from '../CategoricalTests';
import { asksFor, declaredOptions, declaredInTheRequest, NOTHING_DECLARED, STATEMENTS } from '../../../Guardian/declaration';

// What these tests assert is what the page asks and shows, not how fast it is.
jest.setTimeout(10 * 60 * 1000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    BarChart: Stub, Bar: Stub, ScatterChart: Stub, Scatter: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub, Tooltip: Stub,
    Legend: Stub, ResponsiveContainer: Stub, ErrorBar: Stub, ReferenceLine: Stub, Cell: Stub,
  };
});
jest.mock('../../../Guardian/TransformationWizard', () => () => null);
jest.mock('../../../VisualEvidence', () => () => <div />);
jest.mock('../../../common', () => ({ CodeExportPanel: () => <div /> }));
jest.mock('../../../statistical-debugger', () => ({ DebuggerPanel: () => <div /> }));
jest.mock('../../../../context/SettingsContext', () => ({
  useSettings: () => ({ expertMode: false, shouldBlockTest: () => false }),
}));

const ROWS = 'Every row is another subject';
const OUTCOME = 'The outcome is a continuous measurement';

// What the server needs declared before it answers "clear", for the tests of the hub (a test of the backend holds the
// client's table to the server itself). Spearman's rho is never clear: one of its assumptions has no check.
const NEEDED = {
  pearson: ['declared_independent'], spearman: null, mann_whitney: ['declared_independent'],
  chi_square: ['declared_independent'],
  student_t: ['declared_independent', 'outcome_type'], welch_t_test: ['declared_independent', 'outcome_type'],
  one_way_anova: ['declared_independent', 'outcome_type'],
  paired_t: ['outcome_type'],
};

let checks;

beforeEach(() => {
  checks = [];
  global.fetch = jest.fn(async (url, init) => {
    const body = init && init.body ? JSON.parse(init.body) : null;
    if (String(url).endsWith('/guardian/check/')) {
      checks.push(body);
      const needed = NEEDED[body.test_type];
      const clear = needed !== null && needed.every((field) => body[field] === true || body[field] === 'continuous');
      return {
        ok: true, status: 200, statusText: 'OK',
        json: async () => ({
          test_type: body.test_type, status: clear ? 'clear' : 'unverified', can_proceed: true, violations: [], alternative_tests: [],
          confidence_score: clear ? 1.0 : null, assumptions_satisfied: clear ? true : null,
          guardian_status: clear ? { level: 'success', message: 'Every assumption of the test holds.' }
            : { level: 'info', message: 'The assumptions are not verified.' },
        }),
      };
    }
    return { ok: false, status: 500, statusText: 'not sent', json: async () => ({ error: 'the request was read by the test and not sent' }) };
  });
});

afterEach(() => {
  delete global.fetch;
});

const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};
const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });
const lastCheck = () => checks[checks.length - 1];
const box = (name) => screen.queryByRole('checkbox', { name });
const declaredOf = (body) => Object.keys(body).filter((field) => field === 'declared_independent' || field === 'outcome_type' || field === 'unit_ids' || field === 'matched').sort();

const A = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8];
const B = [5.2, 5.6, 5.1, 5.9, 5.4, 5.7];
const C = [4.6, 4.9, 4.5, 5.0, 4.8, 4.7];
const groups = (...named) => named.flatMap(([group, values]) => values.map((measurement) => ({ group, measurement })));
const TABLE = [
  ...Array.from({ length: 12 }, () => ({ treatment: 'drug', outcome: 'better' })),
  ...Array.from({ length: 8 }, () => ({ treatment: 'drug', outcome: 'same' })),
  ...Array.from({ length: 7 }, () => ({ treatment: 'placebo', outcome: 'better' })),
  ...Array.from({ length: 13 }, () => ({ treatment: 'placebo', outcome: 'same' })),
];

// The six requests: the tab, its rows, how its columns are chosen, the test it asks Guardian about, and the statements it asks for.
const REQUESTS = [
  { name: 'the correlation', Tab: CorrelationTests, rows: A.map((x, index) => ({ x, y: B[index] })), testType: 'pearson', asks: [ROWS],
    pick: () => { choose(2, 'x'); choose(3, 'y'); } },
  { name: 'the Mann-Whitney test', Tab: NonParametricTests, rows: groups(['low', A], ['high', B]), testType: 'mann_whitney', asks: [ROWS],
    pick: () => { choose(0, 'Mann-Whitney U Test (2 independent groups)'); choose(2, 'measurement'); choose(3, 'group'); } },
  { name: 'the table of counts', Tab: CategoricalTests, rows: TABLE, testType: 'chi_square', asks: [ROWS],
    pick: () => { choose(0, 'treatment'); choose(1, 'outcome'); } },
  { name: 'the t-test of two groups', Tab: ParametricTests, rows: groups(['low', A], ['high', B]), testType: 'student_t', asks: [ROWS, OUTCOME],
    pick: () => { choose(0, 'Independent Samples t-test'); choose(2, 'measurement'); choose(3, 'group'); } },
  { name: 'the one-way ANOVA', Tab: ParametricTests, rows: groups(['low', A], ['middle', C], ['high', B]), testType: 'one_way_anova', asks: [ROWS, OUTCOME],
    pick: () => { choose(0, 'One-way ANOVA'); choose(2, 'measurement'); choose(3, 'group'); } },
  { name: 'the paired t-test', Tab: ParametricTests, rows: A.map((before, index) => ({ before, after: B[index] })), testType: 'paired_t', asks: [OUTCOME],
    pick: () => { choose(0, 'Paired Samples t-test'); choose(2, 'before'); choose(3, 'after'); } },
];
const EXPECTED = {
  [ROWS]: ['declared_independent', true],
  [OUTCOME]: ['outcome_type', 'continuous'],
};

const open = async ({ Tab, rows, pick }) => {
  const view = render(<MemoryRouter><Tab data={rows} /></MemoryRouter>);
  pick();
  await settle();
  await screen.findByTestId('declaration');
  return view;
};

describe('the statements and what each test asks for', () => {
  test('two statements, and nothing declared to begin with', () => {
    expect(STATEMENTS).toEqual({ rows: ROWS, outcome: OUTCOME });
    expect(NOTHING_DECLARED).toEqual({ rows: false, outcome: false });
  });

  test('the t-tests of two groups and the ANOVA ask for both, the paired test for the outcome alone, the others for the rows', () => {
    expect(['student_t', 'welch_t_test', 'one_way_anova'].map(asksFor)).toEqual(Array(3).fill(['rows', 'outcome']));
    expect(asksFor('paired_t')).toEqual(['outcome']);
    expect(['one_sample_t', 'mann_whitney', 'pearson', 'spearman', 'kendall', 'chi_square'].map(asksFor)).toEqual(Array(6).fill(['rows']));
    expect(asksFor('a_test_that_the_hub_does_not_ask_about')).toEqual([]);
  });

  test('a request carries what was declared, of what its test asks, and nothing more', () => {
    const both = { rows: true, outcome: true };
    expect(declaredOptions('student_t', NOTHING_DECLARED)).toEqual({});
    expect(declaredOptions('student_t', both)).toEqual({ declaredIndependent: true, outcomeType: 'continuous' });
    expect(declaredOptions('student_t', { rows: true, outcome: false })).toEqual({ declaredIndependent: true });
    expect(declaredOptions('student_t', { rows: false, outcome: true })).toEqual({ outcomeType: 'continuous' });
    expect(declaredOptions('paired_t', both)).toEqual({ outcomeType: 'continuous' });
    expect(declaredOptions('mann_whitney', both)).toEqual({ declaredIndependent: true });
    expect(declaredOptions('a_test_that_the_hub_does_not_ask_about', both)).toEqual({});
  });

  test('what a request declared, in the words of the statements', () => {
    expect(declaredInTheRequest(undefined)).toEqual([]);
    expect(declaredInTheRequest({ test_type: 'student_t' })).toEqual([]);
    expect(declaredInTheRequest({ declared_independent: false, outcome_type: 'ordinal' })).toEqual([]);
    expect(declaredInTheRequest({ declared_independent: true, outcome_type: 'continuous' })).toEqual([ROWS, OUTCOME]);
    expect(declaredInTheRequest({ outcome_type: 'continuous' })).toEqual([OUTCOME]);
  });
});

describe.each(REQUESTS)('$name', (request) => {
  test('nothing declared: the request declares nothing, no box is ticked, and the result is not verified', async () => {
    await open(request);
    expect(lastCheck().test_type).toBe(request.testType);
    expect(declaredOf(lastCheck())).toEqual([]);
    expect(within(screen.getByTestId('declaration')).getAllByRole('checkbox').map((each) => each.checked)).toEqual(request.asks.map(() => false));
    expect([ROWS, OUTCOME].filter((name) => box(name))).toEqual(request.asks);
    expect(screen.getByText('The assumptions are not verified.')).toBeInTheDocument();
    expect(screen.queryByTestId('declared-by-you')).not.toBeInTheDocument();
  });

  test('declared: the request carries what was declared and nothing more, and the clear result names it', async () => {
    await open(request);
    for (let index = 0; index < request.asks.length; index += 1) {
      const name = request.asks[index];
      fireEvent.click(box(name));
      await waitFor(() => expect(lastCheck()[EXPECTED[name][0]]).toBe(EXPECTED[name][1]));
      await screen.findByTestId('declaration');
      // what is ticked is what was declared so far, and the request carries just that
      const so_far = request.asks.slice(0, index + 1);
      expect(declaredOf(lastCheck())).toEqual(so_far.map((each) => EXPECTED[each][0]).sort());
      expect(request.asks.map((each) => box(each).checked)).toEqual(request.asks.map((each) => so_far.includes(each)));
      // only a result that reads "clear" names what was declared: that is when everything the test asks for is declared
      expect(Boolean(screen.queryByTestId('declared-by-you'))).toBe(index === request.asks.length - 1);
    }
    expect(lastCheck().test_type).toBe(request.testType);
    expect(await screen.findByTestId('declared-by-you')).toHaveTextContent(`Declared by you: ${request.asks.join('; ')}.`);
    expect(screen.getByText('Every assumption of the test holds.')).toBeInTheDocument();
    // a request says that the rows are independent only where its test asks for that: the paired test never does
    expect(checks.some((body) => 'declared_independent' in body)).toBe(request.asks.includes(ROWS));
    expect(checks.some((body) => 'outcome_type' in body)).toBe(request.asks.includes(OUTCOME));
    // a box that is unticked again takes its statement out of the request
    const [field] = EXPECTED[request.asks[0]];
    fireEvent.click(box(request.asks[0]));
    await waitFor(() => expect(field in lastCheck()).toBe(false));
    await screen.findByTestId('declaration');
    expect(box(request.asks[0]).checked).toBe(false);
    expect(screen.queryByTestId('declared-by-you')).not.toBeInTheDocument();
    expect(screen.getByText('The assumptions are not verified.')).toBeInTheDocument();
  });

  test('new data after a declaration: nothing is declared', async () => {
    const { rerender } = await open(request);
    for (const name of request.asks) {
      fireEvent.click(box(name));
      await waitFor(() => expect(lastCheck()[EXPECTED[name][0]]).toBe(EXPECTED[name][1]));
      await screen.findByTestId('declaration');
    }
    await screen.findByTestId('declared-by-you');
    const before = checks.length;
    rerender(<MemoryRouter><request.Tab data={request.rows.map((row) => ({ ...row }))} /></MemoryRouter>);
    await waitFor(() => expect(checks.length).toBeGreaterThan(before));
    await settle();
    await screen.findByTestId('declaration');
    expect(declaredOf(lastCheck())).toEqual([]);
    expect(request.asks.map((each) => box(each).checked)).toEqual(request.asks.map(() => false));
    expect(screen.getByText('The assumptions are not verified.')).toBeInTheDocument();
    expect(screen.queryByTestId('declared-by-you')).not.toBeInTheDocument();
  });
});

describe('a declaration belongs to the test and the columns it was made for', () => {
  test('another coefficient of the correlation tab: nothing is declared', async () => {
    await open(REQUESTS[0]);
    fireEvent.click(box(ROWS));
    await waitFor(() => expect(lastCheck().declared_independent).toBe(true));
    await screen.findByTestId('declared-by-you');
    choose(0, 'Spearman ρ (Rank/Monotonic)');
    await waitFor(() => expect(lastCheck().test_type).toBe('spearman'));
    await settle();
    await screen.findByTestId('declaration');
    expect(declaredOf(lastCheck())).toEqual([]);
    expect(box(ROWS).checked).toBe(false);
  });

  test('from the t-test of two groups to Welch\'s test: nothing is declared', async () => {
    await open(REQUESTS[3]);
    fireEvent.click(box(ROWS));
    await waitFor(() => expect(lastCheck().declared_independent).toBe(true));
    await screen.findByTestId('declaration');
    // (the tab forgets its columns when the test is changed; they are chosen again)
    choose(0, "Welch's t-test (unequal variances)");
    choose(2, 'measurement');
    choose(3, 'group');
    await waitFor(() => expect(lastCheck().test_type).toBe('welch_t_test'));
    await settle();
    await screen.findByTestId('declaration');
    expect(declaredOf(lastCheck())).toEqual([]);
    expect([box(ROWS).checked, box(OUTCOME).checked]).toEqual([false, false]);
  });
});
