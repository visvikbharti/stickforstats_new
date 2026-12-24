/**
 * Welch's t-test on the Parametric tab, on the demo file.
 *
 * On fixtures/guardian_demo_long.csv the variances of the two groups differ (p = 5.52e-5). For the
 * independent t-test, which pools them, Guardian reports a critical finding and names Welch's
 * t-test with the reason. The finding stops nothing: the result stands beside it, and Welch's test
 * runs when the user asks for it. The server's answers below are the real responses for this file
 * (fixtures/welchDemoResponses.json).
 */
import React from 'react';
import fs from 'fs';
import path from 'path';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import guardianService from '../../../../services/GuardianService';
import ParametricTests from '../ParametricTests';
import captured from './fixtures/welchDemoResponses.json';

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


const demoRows = fs
  .readFileSync(path.join(__dirname, 'fixtures', 'guardian_demo_long.csv'), 'utf8')
  .trim()
  .split('\n')
  .slice(1)
  .map((line) => {
    const [group, measurement] = line.split(',');
    return { group, measurement: Number(measurement) };
  });

const valuesOf = (group) => demoRows.filter((r) => r.group === group).map((r) => r.measurement);

let ttestBodies;

beforeEach(() => {
  ttestBodies = [];
  global.fetch = jest.fn(async (url, init) => {
    const body = JSON.parse(init.body);
    ttestBodies.push(body);
    const payload = body.equal_variance === false ? captured.ttest_welch : captured.ttest_student;
    return { ok: true, json: async () => payload };
  });
  guardianService.checkAssumptions.mockImplementation(async (data, testType) =>
    testType === 'welch_t_test' ? captured.guardian_welch_t_test : captured.guardian_t_test
  );
});

afterEach(() => {
  delete global.fetch;
});

// Comboboxes in page order: Test Type, Significance Level, Data Column, Group Column.
const combobox = (index) => screen.getAllByRole('combobox')[index];

const choose = (index, optionName) => {
  fireEvent.mouseDown(combobox(index));
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const runOnDemoFile = (testName) => {
  render(
    <MemoryRouter>
      <ParametricTests data={demoRows} />
    </MemoryRouter>
  );
  choose(0, testName);
  choose(2, 'measurement');
  choose(3, 'group');
};

/** The cells of the table row whose first cell reads `firstCell`. */
const rowCells = (firstCell) => {
  const row = screen
    .getAllByRole('row')
    .find((r) => within(r).queryAllByRole('cell')[0]?.textContent === firstCell);
  if (!row) throw new Error(`no row starting "${firstCell}"`);
  return within(row).getAllByRole('cell').map((cell) => cell.textContent);
};

test("the menu: Welch's test stands before Student's t-test and before the classical F test, each under its name", () => {
  render(
    <MemoryRouter>
      <ParametricTests data={demoRows} />
    </MemoryRouter>
  );
  fireEvent.mouseDown(combobox(0));
  const names = within(screen.getByRole('listbox')).getAllByRole('option').map((o) => o.textContent);
  expect(names).toEqual([
    'Choose a test...',
    'One-Sample t-test',
    "Welch's t-test",
    "Student's t-test (equal variances)",
    'Paired Samples t-test',
    "Welch's ANOVA",
    'One-way ANOVA (equal variances)',
  ]);
});

test("Welch's t-test shows the demo file's numbers, Treatment minus Control", async () => {
  runOnDemoFile("Welch's t-test");

  expect(await screen.findByText("Welch's t-test Results")).toBeInTheDocument();
  expect(rowCells('Treatment')).toEqual(['Treatment', '10', '91.63', '17.0081']);
  expect(rowCells('Control')).toEqual(['Control', '40', '98.9725', '5.92353']);
  expect(rowCells('Mean Difference (Treatment − Control)')[1]).toBe('-7.3425');
  expect(rowCells('95% CI of the Difference')[1]).toBe('[-19.5845, 4.89951]');
  expect(rowCells('Standard Error')[1]).toBe('5.45937');
  expect(rowCells('t-statistic')[1]).toBe('-1.34493');
  expect(rowCells('Degrees of Freedom (Welch–Satterthwaite)')[1]).toBe('9.5521');
  expect(rowCells('p-value')[1]).toBe('0.2097');
  expect(rowCells("Cohen's d*")[1]).toBe('-0.576558');
  expect(screen.getByText("Welch's t-test: t(9.55) = -1.34493, p = 0.2097")).toBeInTheDocument();

  // The page asked for Welch's, with the groups in the order the independent test uses.
  const welchRequest = ttestBodies.find((b) => b.equal_variance === false);
  expect(welchRequest).toMatchObject({ test_type: 'two_sample', data1: valuesOf('Treatment'), data2: valuesOf('Control') });
});

test("Guardian checks Welch's as itself, and its variance check is information, not a violation", async () => {
  runOnDemoFile("Welch's t-test");

  expect(await screen.findByText("Welch's t-test Results")).toBeInTheDocument();
  expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(
    { Treatment: valuesOf('Treatment'), Control: valuesOf('Control') },
    'welch_t_test',
    0.05,
    { design: 'independent' }
  );
  expect(screen.getByTestId('for-information')).toHaveTextContent(
    "For information: variance homogeneity. Not an assumption of Welch's test. Variances differ (ratio 8.24, p = 5.52e-5)."
  );
  expect(screen.queryByTestId('the-test-does-not-run')).not.toBeInTheDocument();
});

test("the independent t-test is Student's, and the check is asked about Student's by name", async () => {
  runOnDemoFile("Student's t-test (equal variances)");

  expect(await screen.findByTestId('the-test-assessed')).toHaveTextContent("Test assessed: Student's t-test (equal variances)");
  // "t_test" is Welch's t-test on the server; the pooled-variance test is asked for as "student_t".
  expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'student_t', 0.05, { design: 'independent' });
  await waitFor(() => expect(ttestBodies.length).toBeGreaterThan(0));
  // The route computes Welch's test unless it is asked for equal variances: Student's is asked for.
  ttestBodies.forEach((body) => expect(body.equal_variance).toBe(true));
  expect(screen.queryByTestId('for-information')).not.toBeInTheDocument();
  expect(screen.queryByText("Welch's t-test Results")).not.toBeInTheDocument();
});

test('a critical finding stops nothing: it stands in the panel, and the result beside it', async () => {
  expect([captured.guardian_t_test.critical_findings, captured.guardian_t_test.can_proceed]).toEqual([['variance_homogeneity'], true]);
  runOnDemoFile("Student's t-test (equal variances)");
  expect(await screen.findByText(captured.guardian_t_test.guardian_status.message)).toBeInTheDocument();
  expect(await screen.findByText("Student's t-test (equal variances) Results")).toBeInTheDocument();
  expect(screen.queryByTestId('the-test-does-not-run')).not.toBeInTheDocument();
});

test("Welch's t-test is named by the answer with its reason and the sentence, and nothing beside the finding runs it", async () => {
  runOnDemoFile("Student's t-test (equal variances)");
  const named = await screen.findByTestId('named-welch_t_test');
  expect(named).toHaveTextContent("Welch's t-test. Variances differ (ratio 8.24, p = 5.52e-5).");
  const box = screen.getByTestId('tests-named');
  expect(within(box).queryByRole('button')).not.toBeInTheDocument();
  expect(within(box).queryByRole('link')).not.toBeInTheDocument();
  expect(within(box).getByTestId('choosing-after-the-check')).toBeInTheDocument();
  // the requested test stands, and Welch's test has not run: the user asks for it in the menu
  expect(await screen.findByText("Student's t-test (equal variances) Results")).toBeInTheDocument();
  expect(screen.queryByText("Welch's t-test Results")).not.toBeInTheDocument();
  expect(combobox(0)).toHaveTextContent("Student's t-test (equal variances)");
});

test("the code export and the debugger render for Welch's", async () => {
  runOnDemoFile("Welch's t-test");
  expect(await screen.findByText("Welch's t-test Results")).toBeInTheDocument();

  expect(screen.getByText(/t\.test\(group1, group2, var\.equal = FALSE/)).toBeInTheDocument();
  expect(screen.getByText(/Common Pitfalls for Welch's t-Test/)).toBeInTheDocument();
});

test('the one-sample test is asked about by its name, with the null value it is tested against', async () => {
  render(
    <MemoryRouter>
      <ParametricTests data={demoRows} />
    </MemoryRouter>
  );
  choose(0, 'One-Sample t-test');
  choose(2, 'measurement');

  // One column sent as "t_test" is a request for Welch's test on one column, which the server stops.
  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenCalled());
  const [data, testType, alpha, options] = guardianService.checkAssumptions.mock.calls.at(-1);
  expect(testType).toBe('one_sample_t');
  expect(data).toEqual(demoRows.map((r) => r.measurement));
  expect(alpha).toBe(0.05);
  expect(options).toEqual({ design: null, mu0: 0 });
});

test('the one-way ANOVA of this tab is asked about as the classic F test, which is what it computes', async () => {
  render(
    <MemoryRouter>
      <ParametricTests data={demoRows} />
    </MemoryRouter>
  );
  choose(0, 'One-way ANOVA (equal variances)');
  choose(2, 'measurement');
  choose(3, 'group');

  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenCalled());
  // "anova" is Welch's ANOVA on the server, which does not assume equal variances.
  expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'one_way_anova', 0.05, { design: 'between' });
  // and Welch's ANOVA, the item before it, is asked about as itself
  choose(0, "Welch's ANOVA");
  choose(2, 'measurement');
  choose(3, 'group');
  await waitFor(() =>
    expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'welch_anova', 0.05, { design: 'between' })
  );
});
