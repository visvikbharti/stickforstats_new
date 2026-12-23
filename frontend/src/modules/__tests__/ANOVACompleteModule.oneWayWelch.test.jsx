/**
 * The one-way design of /modules/anova shows the test the answer names.
 *
 * The page sends a one-way request with a Bonferroni post-hoc test. The route answers it with
 * Welch's ANOVA now: second degrees of freedom that are fractional, an F that is not the ratio of
 * the table's mean squares, and a sentence about a post-hoc test that pools the variances. The
 * page shows the name of the test, the degrees of freedom with two decimals, and the answer's own
 * sentences.
 *
 * The answers rendered here are the server's own (fixtures/oneWayAnswers.json, captured from the
 * route): the page's request, the same request for the classical test by its name, and the page's
 * request with a group that has no variation.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import ANOVACompleteModule from '../ANOVACompleteModule';
import captured from './fixtures/oneWayAnswers.json';

jest.setTimeout(10 * 60 * 1000);

// Plain functions: CRA's resetMocks would clear a jest.fn implementation defined here.
let mockAnswer;
const mockSent = [];
jest.mock('axios', () => ({
  __esModule: true,
  default: {
    post: (url, body) => {
      mockSent.push({ url, body });
      return Promise.resolve({ data: mockAnswer });
    },
    get: () => Promise.resolve({ data: {} }),
  },
}));
jest.mock('../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: () => Promise.resolve(null) },
}));
// A button stands in for the data-entry form. ResultDisplay and InterpretationPanel print what the
// page hands them; the other shared components are not under test.
jest.mock('../../components/statistical', () => ({
  DataInput: ({ onDataSubmit }) => (
    <button type="button" onClick={() => onDataSubmit(global.mockGroups)}>
      submit the groups
    </button>
  ),
  FactorialDataInput: () => null,
  ResultDisplay: ({ testName, results }) => (
    <div data-testid="result-display">
      {testName} | {results.degrees_of_freedom} | F {String(results.test_statistic)}
    </div>
  ),
  InterpretationPanel: ({ testType }) => <div data-testid="interpretation-panel">{testType}</div>,
  DistributionPlot: () => null,
  TheoryCard: () => null,
  SimulationControl: () => null,
}));

const showResult = async ({ request, answer }) => {
  mockAnswer = answer;
  mockSent.length = 0;
  global.mockGroups = request.groups;
  render(
    <MemoryRouter>
      <ANOVACompleteModule />
    </MemoryRouter>
  );
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
  fireEvent.click(screen.getByRole('button', { name: 'submit the groups' }));
  await screen.findByTestId('test-that-ran');
};

test('the request is the one-way request the answer was captured for', async () => {
  await showResult(captured.welch);
  const anova = mockSent.filter((request) => /\/stats\/anova\/$/.test(request.url));
  expect(anova).toHaveLength(1);
  expect(anova[0].body).toEqual(captured.welch.request);
  expect(anova[0].body.anova_type).toBe('one_way');
  expect(anova[0].body.post_hoc).toBe('bonferroni');
});

test('the captured answers are those of the two tests, and of a group without variation', () => {
  expect([captured.welch.answer.procedure, captured.welch.answer.test_name]).toEqual(['welch_anova', "Welch's ANOVA"]);
  expect([captured.classical.answer.procedure, captured.classical.answer.test_name]).toEqual([
    'one_way_anova',
    'One-way ANOVA (equal variances)',
  ]);
  expect(captured.classical.request).toEqual({ ...captured.welch.request, anova_type: 'one_way_anova' });
  expect(captured.not_defined.answer.high_precision_result.f_statistic).toBeNull();
  expect(captured.not_defined.answer.post_hoc_results).not.toBeNull();
});

test("Welch's ANOVA: its name, its degrees of freedom with two decimals, and the answer's sentences", async () => {
  await showResult(captured.welch);
  const result = captured.welch.answer.high_precision_result;
  const line = screen.getByTestId('test-that-ran');
  expect(line).toHaveTextContent("Welch's ANOVA: F(2, 12.74) = 14.1057, p = 5.89e-4");
  expect(line).not.toHaveTextContent(String(result.df_within));
  expect(screen.getByTestId('table-note')).toHaveTextContent(result.table_note);
  expect(result.table_note).toMatch(/Welch's F is not their ratio/);
  expect(screen.getByTestId('effect-sizes-note')).toHaveTextContent(result.effect_sizes_note);
  expect(result.effect_sizes_note).toMatch(/whichever F test ran/);
  expect(screen.getByTestId('result-display')).toHaveTextContent(
    `Welch's ANOVA | Between: 2, Within: 12.74 | F ${Number(result.f_statistic)}`
  );
  expect(screen.getByTestId('interpretation-panel')).toHaveTextContent("Welch's ANOVA");
});

test("Welch's ANOVA with Bonferroni comparisons: the answer's sentence stands above the table", async () => {
  await showResult(captured.welch);
  const note = captured.welch.answer.post_hoc.note;
  expect(note).toMatch(/^This post-hoc test assumes equal variances/);
  expect(screen.getByTestId('post-hoc-note')).toHaveTextContent(note);
  const comparisons = screen.getByTestId('post-hoc-comparisons');
  expect(comparisons).toHaveTextContent('Post-Hoc Comparisons (Bonferroni-corrected pairwise t-tests)');
  const rows = within(comparisons).getAllByRole('row');
  // a heading and the three comparisons; an adjusted p-value above 1 is shown as 1
  expect(rows).toHaveLength(4);
  expect(rows[1]).toHaveTextContent('Group 1 vs Group 2');
  expect(rows[1]).toHaveTextContent('1.0000');
  expect(rows[2]).toHaveTextContent('Group 1 vs Group 3');
  expect(rows[2]).toHaveTextContent('7.42e-6');
});

test('the classical test: its name, whole degrees of freedom, and no sentence about the post-hoc test', async () => {
  await showResult(captured.classical);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent('One-way ANOVA (equal variances): F(2, 21) = 23.9525, p = 3.82e-6');
  expect(screen.queryByTestId('table-note')).toBeNull();
  expect(screen.queryByTestId('post-hoc-note')).toBeNull();
  expect(screen.getByTestId('effect-sizes-note')).toHaveTextContent(/whichever F test ran/);
  expect(screen.getByTestId('result-display')).toHaveTextContent('One-way ANOVA (equal variances) | Between: 2, Within: 21 |');
  expect(screen.getByTestId('interpretation-panel')).toHaveTextContent('One-way ANOVA (equal variances)');
  expect(within(screen.getByTestId('post-hoc-comparisons')).getAllByRole('row')).toHaveLength(4);
});

test("a group without variation: Welch's ANOVA is not defined, the page says why and shows no result", async () => {
  await showResult(captured.not_defined);
  const line = screen.getByTestId('test-that-ran');
  expect(line).toHaveTextContent("Welch's ANOVA");
  expect(line).not.toHaveTextContent('F(');
  expect(screen.getByTestId('not-defined')).toHaveTextContent(captured.not_defined.answer.high_precision_result.not_defined);
  expect(captured.not_defined.answer.high_precision_result.not_defined).toMatch(/^Welch's ANOVA does not run: group 2 has no variation/);
  // nothing of a result: no table, no interpretation, no comparisons after a test that did not run,
  // and no sentence on numbers that are not shown
  expect(screen.queryByTestId('result-display')).toBeNull();
  expect(screen.queryByTestId('interpretation-panel')).toBeNull();
  expect(screen.queryByTestId('post-hoc-comparisons')).toBeNull();
  expect(screen.queryByText(/Post-Hoc Comparisons/)).toBeNull();
  expect(screen.queryByTestId('post-hoc-note')).toBeNull();
  expect(screen.queryByTestId('table-note')).toBeNull();
  expect(screen.queryByTestId('effect-sizes-note')).toBeNull();
});

test('an answer that names no test is shown under the name of the design', async () => {
  const { answer, request } = captured.classical;
  await showResult({ request, answer: { ...answer, test_name: undefined, procedure: undefined } });
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent('One-Way ANOVA: F(2, 21) = 23.9525');
  expect(screen.getByTestId('result-display')).toHaveTextContent('One-Way ANOVA | Between: 2, Within: 21 |');
});

test('an answer without an F and without a reason says that it holds no F', async () => {
  const { answer, request } = captured.not_defined;
  const withoutReason = { ...answer, high_precision_result: { ...answer.high_precision_result, not_defined: undefined } };
  await showResult({ request, answer: withoutReason });
  expect(screen.getByTestId('not-defined')).toHaveTextContent('The answer holds no F statistic.');
  expect(screen.queryByTestId('result-display')).toBeNull();
});
