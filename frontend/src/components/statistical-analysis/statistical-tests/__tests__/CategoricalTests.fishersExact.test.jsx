/**
 * The tab of categorical tests can run Fisher's exact test where it names it.
 *
 * For a table whose expected counts are below 5 the tab said "Fisher's exact test is the
 * appropriate test here", and offered no way to run it; a comment in the file said the backend
 * ran it automatically, which the chi-square route does not do. The tab now sends the same
 * table to Fisher's route when the user asks for the test, in the sentence that names it and in
 * Guardian's panel, and shows the answer under the chi-square result.
 *
 * The answers of the two routes below are what they return for the table [[3, 1], [1, 4]]:
 * 26 of the 126 tables with these margins are as unlikely as this one or less, p = 26/126.
 */
import React from 'react';
import { render, screen, fireEvent, within, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom';
import CategoricalTests from '../CategoricalTests';
import guardianService from '../../../../services/GuardianService';

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    BarChart: Stub, Bar: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub,
    Tooltip: Stub, Legend: Stub, ResponsiveContainer: Stub,
  };
});
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: jest.fn(), requestFor: () => undefined },
}));
// Guardian's panel, reduced to the two things this test needs of it: the names it hands over.
jest.mock('../../../Guardian/GuardianWarning', () => ({ guardianReport, onSelectAlternative }) => (
  <div data-testid="guardian-warning">
    {(guardianReport.alternative_tests || []).map((name) => (
      <button key={name} onClick={() => onSelectAlternative(name)}>{`choose ${name}`}</button>
    ))}
  </div>
));
jest.mock('../../../VisualEvidence', () => () => <div />);
jest.mock('../../../common', () => ({ CodeExportPanel: () => <div /> }));
jest.mock('../../../statistical-debugger', () => ({ DebuggerPanel: () => <div /> }));
jest.mock('../../../../context/SettingsContext', () => ({
  useSettings: () => ({ expertMode: false }),
}));

// The grids have the shape of the table that was sent, as the route's have.
const chiSquareAnswer = (enough, table) => ({
  success: true,
  results: {
    test_name: 'Chi-square Test of Independence',
    test_statistic: '2.7225',
    p_value: '0.09894293606729646',
    degrees_of_freedom: 1,
    cramers_v: '0.55',
    phi_coefficient: '0.55',
    expected_frequencies: table.map((row) => row.map(() => 2.25)),
    standardized_residuals: table.map((row) => row.map(() => 0.5)),
    assumptions_met: { expected_frequencies_ge_5: enough },
    recommendations: ["Consider Fisher's exact test for small expected frequencies"],
    interpretation: 'stub',
  },
});

const fisherAnswer = {
  success: true,
  results: {
    test_name: "Fisher's Exact Test",
    test_statistic: '12',
    p_value: '0.20634920634920634920634920634920634920634920634921',
    odds_ratio: '12',
    odds_ratio_ci: ['0.51412198743244945332437543644967167346885214259267', '280.08916856317135523086995535874102199591986629087'],
    odds_ratio_ci_level: 0.95,
    method: 'exact: every table with the margins of this one is counted in whole numbers; only the final division is rounded',
    alternative: 'two-sided',
    alpha: 0.05,
  },
  method: 'fishers_exact',
  procedure: 'fisher_exact',
  test_name: "Fisher's exact test",
};

const NOT_TWO_BY_TWO = "Fisher's exact test does not run: Fisher's exact test is implemented for 2 x 2 tables; this one is 2 x 3. "
  + 'Collapse sparse categories, or use an exact or Monte Carlo test.';

const isFisher = (url) => String(url).includes('/categorical/fishers/');

/** Both routes behind one fetch. `fisher` is the answer of Fisher's route, or { status, body } where it does not compute. */
const answerWith = ({ enough = false, fisher = fisherAnswer } = {}) => {
  global.fetch = jest.fn((url, options) => {
    if (isFisher(url)) {
      const refused = fisher && fisher.status;
      return Promise.resolve({
        ok: !refused,
        status: refused ? fisher.status : 200,
        statusText: refused ? 'Unprocessable Entity' : 'OK',
        json: async () => (refused ? fisher.body : fisher),
      });
    }
    const sent = JSON.parse(options.body).contingency_table;
    return Promise.resolve({ ok: true, status: 200, statusText: 'OK', json: async () => chiSquareAnswer(enough, sent) });
  });
};

const requestsTo = (wanted) => global.fetch.mock.calls.filter(([url]) => isFisher(url) === wanted);
const bodyOf = (call) => JSON.parse(call[1].body);

// 3 and 1 in the first group, 1 and 4 in the second; a third column with three categories
const rows = () => {
  const out = [];
  const push = (group, outcome, grade, n) => {
    for (let i = 0; i < n; i++) out.push({ Group: group, Outcome: outcome, Grade: grade });
  };
  push('Treated', 'Improved', 'High', 3);
  push('Treated', 'Unchanged', 'Low', 1);
  push('Control', 'Improved', 'Middle', 1);
  push('Control', 'Unchanged', 'Low', 4);
  return out;
};

// The two variables are the first two selects of the tab, in this order.
const VARIABLE_1 = 0;
const VARIABLE_2 = 1;

const choose = (which, optionText) => {
  expect(screen.getAllByText(/^Variable [12]/, { selector: 'label' })).toHaveLength(2);
  fireEvent.mouseDown(screen.getAllByRole('combobox')[which]);
  const listbox = screen.getByRole('listbox');
  fireEvent.click(within(listbox).getByRole('option', { name: optionText }));
};

const openTheTable = async (second = 'Outcome') => {
  render(<CategoricalTests data={rows()} />);
  choose(VARIABLE_1, 'Group');
  choose(VARIABLE_2, second);
  await waitFor(() => expect(requestsTo(false).length).toBeGreaterThan(0));
};

beforeEach(() => {
  guardianService.checkAssumptions.mockReset();
  guardianService.checkAssumptions.mockResolvedValue({ can_proceed: true, violations: [], alternative_tests: [] });
});

afterEach(() => {
  jest.restoreAllMocks();
  delete global.fetch;
});

describe("the tab of categorical tests runs Fisher's exact test where it names it", () => {
  it('names the test for a sparse 2 x 2 table, and does not run it before it is asked', async () => {
    answerWith();
    await openTheTable();

    expect(await screen.findByText(/Fisher's exact test is the appropriate test here\./)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: "Run Fisher's exact test" })).toBeInTheDocument();
    expect(requestsTo(true)).toHaveLength(0);
    expect(screen.queryByTestId('fisher-result')).toBeNull();
  });

  it("sends the table of the chi-square test to Fisher's route and shows its answer", async () => {
    answerWith();
    await openTheTable();

    fireEvent.click(await screen.findByRole('button', { name: "Run Fisher's exact test" }));
    const shown = await screen.findByTestId('fisher-result');

    const asked = requestsTo(true);
    expect(asked).toHaveLength(1);
    expect(String(asked[0][0])).toMatch(/\/v1\/categorical\/fishers\/$/);
    const sent = bodyOf(asked[0]);
    // the same table that the chi-square route was given, and the level of the tab
    expect(sent).toEqual({ table: bodyOf(requestsTo(false)[0]).contingency_table, alpha: 0.05 });
    expect([...sent.table[0], ...sent.table[1]].sort()).toEqual([1, 1, 3, 4]);

    expect(within(shown).getByText("Fisher's exact test")).toBeInTheDocument();
    expect(within(shown).getByText('0.2063')).toBeInTheDocument();
    expect(within(shown).getByText('Not Significant')).toBeInTheDocument();
    expect(within(shown).getByText('12.0000')).toBeInTheDocument();
    expect(within(shown).getByText('95% interval of the odds ratio')).toBeInTheDocument();
    expect(within(shown).getByText('0.5141 to 280.0892')).toBeInTheDocument();
    expect(within(shown).getByText(/every table with the margins of this one is counted in whole numbers/)).toBeInTheDocument();
    // the chi-square result stays beside it
    expect(screen.getAllByText('0.0989').length).toBeGreaterThan(0);
  });

  it('shows the sentence of the route, and no p-value, where the route does not compute', async () => {
    answerWith({ fisher: { status: 422, body: { success: false, error: NOT_TWO_BY_TWO, results: null } } });
    await openTheTable();

    fireEvent.click(await screen.findByRole('button', { name: "Run Fisher's exact test" }));

    expect(await screen.findByText(NOT_TWO_BY_TWO)).toBeInTheDocument();
    expect(screen.getByText("Fisher's exact test was not computed.")).toBeInTheDocument();
    expect(screen.queryByTestId('fisher-result')).toBeNull();
  });

  it('offers nothing to run for a larger table, and says why', async () => {
    answerWith();
    await openTheTable('Grade');

    expect(await screen.findByText(/Fisher's exact test is computed here for 2 x 2 tables only, and this table is larger\./)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: "Run Fisher's exact test" })).toBeNull();
    expect(screen.queryByText(/is the appropriate test here/)).toBeNull();
    expect(requestsTo(true)).toHaveLength(0);
  });

  it('names no other test and offers none where the expected counts are large enough', async () => {
    answerWith({ enough: true });
    await openTheTable();

    await waitFor(() => expect(screen.getAllByText('0.0989').length).toBeGreaterThan(0));
    expect(screen.queryByText(/Fisher's exact test/)).toBeNull();
    expect(screen.queryByRole('button', { name: "Run Fisher's exact test" })).toBeNull();
  });

  it("runs it from Guardian's panel when Fisher's test is chosen there, and starts nothing for another name", async () => {
    guardianService.checkAssumptions.mockResolvedValue({ can_proceed: true, violations: [], alternative_tests: ['fisher_exact', 'mann_whitney'] });
    answerWith();
    await openTheTable();

    fireEvent.click(await screen.findByRole('button', { name: 'choose mann_whitney' }));
    expect(requestsTo(true)).toHaveLength(0);

    fireEvent.click(screen.getByRole('button', { name: 'choose fisher_exact' }));
    const shown = await screen.findByTestId('fisher-result');

    expect(requestsTo(true)).toHaveLength(1);
    expect(within(shown).getByText('0.2063')).toBeInTheDocument();
  });

  it('takes the answer away when another table is chosen', async () => {
    answerWith();
    await openTheTable();
    fireEvent.click(await screen.findByRole('button', { name: "Run Fisher's exact test" }));
    await screen.findByTestId('fisher-result');

    choose(VARIABLE_2, 'Grade');

    await waitFor(() => expect(screen.queryByTestId('fisher-result')).toBeNull());
    // and the tab goes on to the new table: its answer comes, with the sentence for a larger table
    expect(await screen.findByText(/Fisher's exact test is computed here for 2 x 2 tables only/)).toBeInTheDocument();
  });

  it('shows no result of the table before while the answer for the new table is on its way', async () => {
    // The old result stayed in the state until the new answer came. The heat map of the residuals
    // then looked up a category of the new table in it and the tab ended in an error.
    answerWith({ enough: true });
    await openTheTable();
    await waitFor(() => expect(screen.getAllByText('0.0989').length).toBeGreaterThan(0));

    let release;
    global.fetch = jest.fn((url, options) => new Promise((resolve) => {
      const sent = JSON.parse(options.body).contingency_table;
      release = () => resolve({ ok: true, status: 200, statusText: 'OK', json: async () => chiSquareAnswer(true, sent) });
    }));
    choose(VARIABLE_2, 'Grade');

    // the table of the new variable is on the screen, and no number of the old one
    await waitFor(() => expect(global.fetch).toHaveBeenCalled());
    expect(screen.queryByText('0.0989')).toBeNull();
    release();
    await waitFor(() => expect(screen.getAllByText('0.0989').length).toBeGreaterThan(0));
  });
});
