/**
 * /statistics/advanced-tests: for two samples the test that is offered first, and that the page opens with, is
 * Welch's t-test; Student's t-test and the classical one-way F test stand beside Welch's tests under their names
 * in the registry of procedures, and the title of a result names the test that was computed.
 *
 * The page computes in the browser. Its two functions for Welch's tests are held to what the server answers for
 * the same samples (fixtures/welchOnTheServer.json; a test of the backend holds that file to the routes).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import AdvancedStatisticalTests, { TESTS_OF_THE_PAGE, welchTTest, welchAnova } from '../AdvancedStatisticalTests';
import guardianService from '../../../services/GuardianService';
import onTheServer from './fixtures/welchOnTheServer.json';

jest.setTimeout(60000);
jest.mock('../../../services/GuardianService', () => ({ __esModule: true, default: { checkAssumptions: jest.fn(), requestFor: jest.fn() } }));
jest.mock('../../Guardian/TransformationWizard', () => () => null);
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});

const close = (received, expected, relative = 1e-9) =>
  expect(Math.abs(received - expected)).toBeLessThanOrEqual(relative * Math.max(1, Math.abs(expected)));
// a p-value far in the tail is one minus a distribution function in the browser: its last digits are not the server's
const closeInTheTail = (received, expected) => expect(Math.abs(received / expected - 1)).toBeLessThan(1e-4);

const openThePage = () => {
  guardianService.checkAssumptions.mockResolvedValue({ status: 'unverified', can_proceed: true, violations: [], alternative_tests: [] });
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
};
const choose = (name) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name }));
};
// the button reads "Validating Assumptions..." while Guardian is asked
const perform = async () => fireEvent.click(await screen.findByRole('button', { name: 'Perform Test' }));
// the second cell of the row of the result's table whose first cell is the label
const cellAfter = (label) =>
  within(screen.getAllByRole('row').find((row) => within(row).queryAllByRole('cell')[0]?.textContent === label))
    .getAllByRole('cell')[1].textContent;

test('the menu: each Welch test stands before the test with equal variances, which bears its name of the registry', () => {
  expect(TESTS_OF_THE_PAGE.map((test) => test.name)).toEqual([
    "Welch's t-test",
    "Student's t-test (equal variances)",
    'Mann-Whitney U Test',
    "Welch's ANOVA",
    'One-way ANOVA (equal variances)',
    'Chi-Square Test',
  ]);
  openThePage();
  fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
  expect(within(screen.getByRole('listbox')).getAllByRole('option').map((option) => option.textContent)).toEqual(
    TESTS_OF_THE_PAGE.map((test) => test.name)
  );
});

test("the two functions give the server's numbers", () => {
  expect(onTheServer.cases).toHaveLength(2);
  onTheServer.cases.forEach(({ sample1, sample2, welch_t_test: t, welch_anova: f }) => {
    const mine = welchTTest(sample1, sample2);
    close(mine.testStatistic, t.t_statistic);
    close(mine.degreesOfFreedom, t.df);
    close(mine.difference, t.mean_diff);
    close(mine.standardError, t.se);
    close(mine.confidenceInterval[0], t.ci_lower, 1e-7);
    close(mine.confidenceInterval[1], t.ci_upper, 1e-7);
    closeInTheTail(mine.pValue, t.p_value);
    const anova = welchAnova([sample1, sample2]);
    close(anova.testStatistic, f.f_statistic);
    close(anova.dfBetween, f.df_between);
    close(anova.dfWithin, f.df_within);
    closeInTheTail(anova.pValue, f.p_value);
    // with two groups Welch's F is the square of Welch's t, on the same degrees of freedom
    close(anova.testStatistic, mine.testStatistic ** 2);
  });
});

test("the page opens with Welch's t-test, asks Guardian about it, and names it over its result", async () => {
  openThePage();
  expect(screen.getAllByRole('combobox')[0]).toHaveTextContent("Welch's t-test");
  await waitFor(() => expect(guardianService.checkAssumptions.mock.calls.map((call) => call[1])).toEqual(['welch_t_test']));
  await perform();
  const [{ welch_t_test: t }] = onTheServer.cases;
  expect(screen.getByTestId('title-of-the-result')).toHaveTextContent("Welch's t-test: results");
  expect(cellAfter('Test Statistic')).toBe(String(Number(t.t_statistic.toPrecision(6))));
  expect(cellAfter('Degrees of Freedom')).toBe(t.df.toFixed(4));
  expect(cellAfter('95% CI')).toBe(`[${String(Number(t.ci_lower.toPrecision(6)))}, ${String(Number(t.ci_upper.toPrecision(6)))}]`);
});

test("Student's t-test and the classical F test run when they are chosen by name, and their results say so", async () => {
  openThePage();
  const [{ sample1, sample2, welch_t_test: t, welch_anova: f }] = onTheServer.cases;
  choose("Student's t-test (equal variances)");
  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'student_t', 0.05));
  await perform();
  expect(screen.getByTestId('title-of-the-result')).toHaveTextContent("Student's t-test (equal variances): results");
  expect(cellAfter('Degrees of Freedom')).toBe(String(sample1.length + sample2.length - 2));
  expect(cellAfter('Degrees of Freedom')).not.toBe(t.df.toFixed(4));

  choose("Welch's ANOVA");
  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'welch_anova', 0.05));
  await perform();
  expect(screen.getByTestId('title-of-the-result')).toHaveTextContent("Welch's ANOVA: results");
  expect(cellAfter('Test Statistic')).toBe(String(Number(f.f_statistic.toPrecision(6))));

  choose('One-way ANOVA (equal variances)');
  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenLastCalledWith(expect.anything(), 'one_way_anova', 0.05));
  await perform();
  expect(screen.getByTestId('title-of-the-result')).toHaveTextContent('One-way ANOVA (equal variances): results');
  // (two groups of one size: the two F statistics are one number, and the tests differ in their second degrees of
  // freedom, so the title is what tells the two results apart)
  expect(cellAfter('Test Statistic')).toBe(String(Number(f.f_statistic.toPrecision(6))));
});

test('for two groups of unlike sizes the two tests give two statistics', () => {
  const { sample1, sample2, welch_anova: f } = onTheServer.cases[1];
  expect(sample1.length).not.toBe(sample2.length);
  const welch = welchAnova([sample1, sample2]);
  close(welch.testStatistic, f.f_statistic);
  // the classical F of two groups is the square of the pooled t
  const n1 = sample1.length;
  const n2 = sample2.length;
  const mean = (values) => values.reduce((sum, x) => sum + x, 0) / values.length;
  const ss = (values) => values.reduce((sum, x) => sum + (x - mean(values)) ** 2, 0);
  const pooled = (ss(sample1) + ss(sample2)) / (n1 + n2 - 2);
  const classical = (mean(sample1) - mean(sample2)) ** 2 / (pooled * (1 / n1 + 1 / n2));
  expect(Math.abs(welch.testStatistic - classical)).toBeGreaterThan(1);
});

test("beside a finding on Student's t-test the answer names Welch's t-test, and nothing beside the finding runs it", async () => {
  guardianService.checkAssumptions.mockImplementation(async (data, name) =>
    name === 'student_t'
      ? {
          status: 'caveats', can_proceed: true, procedure: 'independent_t',
          violations: [{ assumption: 'variance_homogeneity', severity: 'critical', message: 'The variances differ.' }],
          alternative_tests: ['welch_t_test'],
          recommendations: [{ test: 'welch_t_test', because: 'It does not assume equal variances.' }],
          test_labels: { independent_t: "Student's t-test (equal variances)", welch_t_test: "Welch's t-test" },
        }
      : { status: 'clear', can_proceed: true, violations: [], alternative_tests: [] }
  );
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
  choose("Student's t-test (equal variances)");
  expect(await screen.findByTestId('named-welch_t_test')).toHaveTextContent("Welch's t-test. It does not assume equal variances.");
  expect(screen.getByTestId('choosing-after-the-check')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: "Run Welch's t-test" })).not.toBeInTheDocument();
  expect(screen.getAllByRole('combobox')[0]).toHaveTextContent("Student's t-test (equal variances)");
});
