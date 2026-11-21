/**
 * /modules/t-test-real: the page shows the test that ran, by the name the answer gives it, its
 * degrees of freedom, and the check of equal variances as the answer reports it.
 *
 * The route computes Welch's t-test for two samples unless it is asked for equal variances. The
 * page asks for nothing, so it gets Welch's test: fractional degrees of freedom, and a check of
 * equal variances that is information and no assumption. The page printed the degrees of freedom
 * as the 50-digit text of the answer, and showed that check as "Violated".
 *
 * The answers rendered here are the server's own (fixtures/tTestAnswers.json, captured from the
 * route): the page's request for its own example, and the answers of five other requests, which
 * the page does not make and must show as they are. The page's own service reads them.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import TTestRealBackend from '../TTestRealBackend';
import { formatPValue } from '../../utils/formatStats';
import captured from './fixtures/tTestAnswers.json';

jest.setTimeout(10 * 60 * 1000);

// Plain functions: CRA's resetMocks would clear a jest.fn implementation defined here.
let mockAnswer;
const mockSent = [];
jest.mock('axios', () => ({
  __esModule: true,
  default: {
    create: () => ({
      post: (url, body) => {
        mockSent.push({ url, body });
        return Promise.resolve({ data: mockAnswer });
      },
      interceptors: { request: { use: () => {} }, response: { use: () => {} } },
    }),
  },
}));
jest.mock('../../components/Guardian', () => ({ GuardianReportDisplay: () => null, GuardianBadge: () => null }));
jest.mock('../../hooks/useGuardianReport', () => () => ({ hasGuardianContext: false }));
// The page frame needs the app's dark-mode context; it is not under test.
jest.mock('../../components/common/ProfessionalContainer', () => ({ children }) => <div>{children}</div>);

const run = async (answer) => {
  mockAnswer = answer;
  mockSent.length = 0;
  render(<TTestRealBackend />);
  fireEvent.click(screen.getByRole('button', { name: 'Load Example' }));
  fireEvent.click(screen.getByRole('button', { name: /Calculate \(Real Backend\)/ }));
  await screen.findByTestId('test-that-ran');
};

test('the captured answers are those the tests below need', () => {
  const kind = (name) => {
    const { answer } = captured[name];
    const check = answer.assumptions.equal_variance;
    return [answer.procedure, check.reported_as, check.status, check.is_met];
  };
  expect(kind('t_test_real')).toEqual(['welch_t', 'information', 'satisfied', null]);
  expect(kind('t_test_real_with_equal_variances')).toEqual(['independent_t', 'assumption', 'satisfied', true]);
  expect(kind('t_test_real_a_group_of_two_values')).toEqual(['welch_t', 'information', 'not_evaluated', null]);
  expect(kind('groups_of_unlike_spread')).toEqual(['welch_t', 'information', 'violated', null]);
  expect(kind('groups_of_unlike_spread_with_equal_variances')).toEqual(['independent_t', 'assumption', 'violated', false]);
});

test("the page asks for two samples and says nothing of the variances: the route's default decides", async () => {
  await run(captured.t_test_real.answer);
  expect(mockSent).toHaveLength(1);
  expect(mockSent[0].url).toMatch(/\/stats\/ttest\/$/);
  // the request is the one the answer was captured for
  expect(mockSent[0].body).toEqual(captured.t_test_real.request);
  expect(mockSent[0].body.test_type).toBe('two_sample');
  expect(mockSent[0].body).not.toHaveProperty('equal_var');
  expect(mockSent[0].body).not.toHaveProperty('equal_variance');
});

test("Welch's test on the page's example: its name, fractional degrees of freedom with two decimals, the check as information", async () => {
  const { answer } = captured.t_test_real;
  await run(answer);
  const df = answer.high_precision_result.df;
  expect(Number.isInteger(Number(df))).toBe(false);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Test: Welch's t-test");
  expect(screen.getByText(Number(df).toFixed(2))).toBeInTheDocument();
  expect(screen.queryByText(df)).not.toBeInTheDocument();
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: For information');
  expect(check).toHaveTextContent("Not an assumption of Welch's test.");
  expect(check).toHaveTextContent(`p-value: ${formatPValue(answer.assumptions.equal_variance.p_value)}`);
  expect(within(check).queryByText(/Violated|Not met|Met/)).toBeNull();
  // an alert of information, not of a warning
  expect(check.className).toMatch(/Info/);
  expect(check.className).not.toMatch(/Warning|Success/);
});

test("Welch's test of groups of unlike spread: the check is still information, with what it found", async () => {
  const { answer } = captured.groups_of_unlike_spread;
  await run(answer);
  const reported = answer.assumptions.equal_variance;
  expect(reported.message).toMatch(/^Variances differ/);
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: For information');
  expect(check).toHaveTextContent(`${reported.reason} ${reported.message}`);
  expect(check).toHaveTextContent(`p-value: ${formatPValue(reported.p_value)}`);
  expect(within(check).queryByText(/Violated|Not met/)).toBeNull();
  expect(check.className).toMatch(/Info/);
  expect(check.className).not.toMatch(/Warning/);
});

test("Student's test of groups of unlike spread: its name, whole degrees of freedom, the assumption that is not met, the reason", async () => {
  const { answer } = captured.groups_of_unlike_spread_with_equal_variances;
  await run(answer);
  const reported = answer.assumptions.equal_variance;
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Test: Student's t-test (equal variances)");
  expect(answer.high_precision_result.df).toBe('14');
  expect(screen.getByText('14')).toBeInTheDocument();
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: Not met');
  expect(check).toHaveTextContent(`${reported.message} ${reported.reason}`);
  expect(reported.reason).toBe('The pooled variance is wrong when variances differ, most of all with unequal n.');
  expect(check.className).toMatch(/Warning/);
});

test("Student's test of the page's example: the assumption is met", async () => {
  const { answer } = captured.t_test_real_with_equal_variances;
  await run(answer);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Test: Student's t-test (equal variances)");
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: Met');
  expect(check).not.toHaveTextContent('Not met');
  expect(check.className).toMatch(/Success/);
});

test('a check that was not made is shown as not evaluated, with the reason and no p-value', async () => {
  const { answer } = captured.t_test_real_a_group_of_two_values;
  await run(answer);
  const reported = answer.assumptions.equal_variance;
  expect(reported.message).toBe('Equality of variances was not assessed: smallest group has n = 2.');
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: Not evaluated');
  expect(check).toHaveTextContent(reported.message);
  expect(check).not.toHaveTextContent('p-value');
  expect(check).not.toHaveTextContent(/Met|Not met/);
});
