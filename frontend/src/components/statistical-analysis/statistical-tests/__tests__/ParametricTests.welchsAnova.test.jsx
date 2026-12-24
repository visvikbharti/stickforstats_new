/**
 * The Parametric Tests tab offers both one-way tests of three or more groups, each under its name in the registry of
 * procedures: Welch's ANOVA, which stands first, and the classical F test with equal variances. Each is asked for by
 * its own name, Guardian is asked about the one that is computed, and the title of the result is the name that the
 * answer gives the test.
 *
 * The server's answers below are the route's own for these three groups (fixtures/oneWayAnovaResponses.json; a test
 * of the backend holds that file to the route).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import guardianService from '../../../../services/GuardianService';
import ParametricTests, { TESTS_OF_THE_MENU } from '../ParametricTests';
import answers from './fixtures/oneWayAnovaResponses.json';

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    BarChart: Stub, Bar: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub, Tooltip: Stub,
    Legend: Stub, ResponsiveContainer: Stub, ErrorBar: Stub, ReferenceLine: Stub,
  };
});
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: jest.fn(), requestFor: () => undefined },
}));
jest.mock('../../../Guardian/TransformationWizard', () => () => null);
jest.mock('../../../VisualEvidence', () => () => <div />);
// The two panels under a result: which test they are shown for is recorded.
const mockPanels = [];
jest.mock('../../../common', () => ({
  ...jest.requireActual('../../../common'),
  CodeExportPanel: (props) => {
    mockPanels.push(['export', props.testType]);
    return <div data-testid="code-export" />;
  },
}));
jest.mock('../../../statistical-debugger', () => ({
  DebuggerPanel: (props) => {
    mockPanels.push(['debugger', props.testType]);
    return <div data-testid="debugger" />;
  },
}));

const rows = Object.entries(answers.groups).flatMap(([group, values]) => values.map((measurement) => ({ group, measurement })));

let bodies;
beforeEach(() => {
  bodies = [];
  mockPanels.length = 0;
  global.fetch = jest.fn(async (url, init) => {
    const body = JSON.parse(init.body);
    bodies.push({ url: String(url), body });
    return { ok: true, json: async () => answers[body.anova_type] };
  });
  guardianService.checkAssumptions.mockImplementation(async () => ({
    status: 'clear', can_proceed: true, violations: [], alternative_tests: [], assumptions_checked: ['normality'],
  }));
});
afterEach(() => {
  delete global.fetch;
});

const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};
const open = (testName) => {
  render(<MemoryRouter><ParametricTests data={rows} /></MemoryRouter>);
  choose(0, testName);
  choose(2, 'measurement');
  choose(3, 'group');
};
const cellsOf = (firstCell) =>
  within(screen.getAllByRole('row').find((row) => within(row).queryAllByRole('cell')[0]?.textContent === firstCell))
    .getAllByRole('cell')
    .map((cell) => cell.textContent);

test('the names of the menu, in its order', () => {
  expect(TESTS_OF_THE_MENU.map((test) => test.name)).toEqual([
    'One-Sample t-test',
    "Welch's t-test",
    "Student's t-test (equal variances)",
    'Paired Samples t-test',
    "Welch's ANOVA",
    'One-way ANOVA (equal variances)',
  ]);
  // the two tests with equal variances bear the names that the answers give them
  expect(answers.one_way_anova.test_name).toBe('One-way ANOVA (equal variances)');
  expect(answers.welch_anova.test_name).toBe("Welch's ANOVA");
});

test("Welch's ANOVA is asked for by its name, Guardian is asked about it, and the result is the server's", async () => {
  open("Welch's ANOVA");
  expect(await screen.findByText("Welch's ANOVA Results")).toBeInTheDocument();
  expect(bodies.map(({ body }) => body.anova_type)).toEqual(['welch_anova']);
  expect(bodies[0].url).toMatch(/\/stats\/anova\/$/);
  expect(bodies[0].body.groups).toEqual(Object.values(answers.groups));
  await waitFor(() =>
    expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'welch_anova', 0.05, { design: 'between' })
  );
  const hp = answers.welch_anova.high_precision_result;
  const between = cellsOf('Between Groups');
  expect(between[4]).toBe(String(Number(Number(hp.f_statistic).toPrecision(6))));
  // the second degrees of freedom are estimated: four decimals, and no total of the two
  expect(cellsOf('Within Groups')[2]).toBe(Number(hp.df_within).toFixed(4));
  expect(Number.isInteger(Number(hp.df_within))).toBe(false);
  expect(cellsOf('Total')[2]).toBe('\u2014');
  // what the sums of squares of the table are, in the server's words
  expect(screen.getByTestId('welch-anova-table-note')).toHaveTextContent(hp.table_note);
  expect(hp.table_note).toMatch(/Welch's F is not their ratio/);
  // the exported code and the debugger are written for the classical test: not shown here
  expect(screen.queryByTestId('code-export')).not.toBeInTheDocument();
  expect(screen.queryByTestId('debugger')).not.toBeInTheDocument();
  expect(mockPanels).toEqual([]);
});

test('the classical F test runs when it is chosen by its name, and its result says which test it is', async () => {
  open('One-way ANOVA (equal variances)');
  expect(await screen.findByText('One-way ANOVA (equal variances) Results')).toBeInTheDocument();
  expect(bodies.map(({ body }) => body.anova_type)).toEqual(['one_way_anova']);
  await waitFor(() =>
    expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'one_way_anova', 0.05, { design: 'between' })
  );
  const hp = answers.one_way_anova.high_precision_result;
  expect(cellsOf('Between Groups')[4]).toBe(String(Number(Number(hp.f_statistic).toPrecision(6))));
  expect(cellsOf('Within Groups')[2]).toBe(String(Number(hp.df_within)));
  expect(cellsOf('Total')[2]).toBe(String(Number(hp.df_between) + Number(hp.df_within)));
  expect(screen.queryByTestId('welch-anova-table-note')).not.toBeInTheDocument();
  expect(screen.getByTestId('code-export')).toBeInTheDocument();
  expect(screen.getByTestId('debugger')).toBeInTheDocument();
  expect(new Set(mockPanels.map(([, testType]) => testType))).toEqual(new Set(['one_way_anova']));
  // the two tests give two statistics for these groups
  expect(hp.f_statistic).not.toBe(answers.welch_anova.high_precision_result.f_statistic);
});

test("beside a finding on the classical test the answer names Welch's ANOVA, and nothing beside the finding runs it", async () => {
  guardianService.checkAssumptions.mockImplementation(async (data, name) =>
    name === 'one_way_anova'
      ? {
          status: 'caveats', can_proceed: true, procedure: 'one_way_anova', assumptions_checked: ['variance_homogeneity'],
          violations: [{ assumption: 'variance_homogeneity', test_name: "Levene's test", severity: 'critical', p_value: 0.001, message: 'The variances differ.' }],
          alternative_tests: ['welch_anova'],
          recommendations: [{ test: 'welch_anova', because: 'It does not assume equal variances.' }],
          test_labels: { one_way_anova: 'One-way ANOVA (equal variances)', welch_anova: "Welch's ANOVA" },
        }
      : { status: 'clear', can_proceed: true, violations: [], alternative_tests: [], assumptions_checked: ['normality'] }
  );
  open('One-way ANOVA (equal variances)');
  expect(await screen.findByText('One-way ANOVA (equal variances) Results')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: "Run Welch's ANOVA" })).not.toBeInTheDocument();
  expect(screen.queryByText("Welch's ANOVA Results")).not.toBeInTheDocument();
  expect(bodies.map(({ body }) => body.anova_type)).toEqual(['one_way_anova']);
});
