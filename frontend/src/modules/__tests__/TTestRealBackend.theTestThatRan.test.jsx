/**
 * /modules/t-test-real: the page shows the test that ran, by the name the answer gives it, its
 * degrees of freedom, and the check of equal variances as the answer reports it.
 *
 * The route computes Welch's t-test for two samples unless it is asked for equal variances. The
 * page asks for nothing, so it gets Welch's test: fractional degrees of freedom, and a check of
 * equal variances that is information and no assumption. The page printed the degrees of freedom
 * as the 50-digit text of the answer, and showed that check as "Violated".
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import TTestRealBackend from '../TTestRealBackend';

jest.setTimeout(10 * 60 * 1000);

const WELCH = {
  test_type: 'two_sample',
  procedure: 'welch_t',
  test_name: "Welch's t-test",
  high_precision_result: {
    t_statistic: '-5.4018193329490827476446401897988193828228439364725',
    p_value: '0.00056145426716624306',
    df: '8.3335168615219820',
    mean_difference: '-3.4125',
  },
  assumptions: {
    normality_data1: { is_met: true, p_value: 0.41 },
    normality_data2: { is_met: true, p_value: 0.62 },
    equal_variance: {
      procedure: 'welch_t', reported_as: 'information', reason: "Not an assumption of Welch's test.", counterpart: null,
      status: 'violated', is_met: null, severity: null, test_name: 'Brown-Forsythe (median-centred Levene)',
      test_statistic: 7.164009986556563, p_value: 0.018066439653817084, message: 'Variances differ (ratio 10.40, p = 0.0181).',
    },
  },
};
const STUDENT = {
  ...WELCH,
  procedure: 'independent_t',
  test_name: "Student's t-test (equal variances)",
  high_precision_result: { ...WELCH.high_precision_result, df: '14', p_value: '0.000093305510016' },
  assumptions: {
    ...WELCH.assumptions,
    equal_variance: {
      ...WELCH.assumptions.equal_variance, procedure: 'independent_t', reported_as: 'assumption',
      reason: 'The pooled variance is wrong when variances differ, most of all with unequal n.', counterpart: 'welch_t',
      is_met: false, severity: 'warning',
    },
  },
};

let mockAnswer;
const mockSent = [];
jest.mock('../../services/HighPrecisionStatisticalService', () => ({
  // A plain class: CRA's resetMocks would clear a jest.fn implementation defined here.
  HighPrecisionStatisticalService: class {
    performTTest(request) {
      mockSent.push(request);
      return Promise.resolve(mockAnswer);
    }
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

test("the page asks for two samples and says nothing of the variances: the route's default decides", async () => {
  await run(WELCH);
  expect(mockSent).toHaveLength(1);
  expect(mockSent[0].test_type).toBe('two_sample');
  expect(mockSent[0]).not.toHaveProperty('equal_var');
  expect(mockSent[0]).not.toHaveProperty('equal_variance');
});

test("Welch's test: its name, fractional degrees of freedom with two decimals, and the variance check as information", async () => {
  await run(WELCH);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Test: Welch's t-test");
  expect(screen.getByText('8.33')).toBeInTheDocument();
  expect(screen.queryByText(/8\.3335168615219820/)).not.toBeInTheDocument();
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: For information');
  expect(check).toHaveTextContent("Not an assumption of Welch's test. Variances differ (ratio 10.40, p = 0.0181).");
  expect(check).toHaveTextContent('p-value: 0.0181');
  expect(within(check).queryByText(/Violated|Not met/)).toBeNull();
  // an alert of information, not of a warning
  expect(check.className).toMatch(/Info/);
  expect(check.className).not.toMatch(/Warning/);
});

test("Student's test: its name, whole degrees of freedom, and the assumption that is not met, with the reason", async () => {
  await run(STUDENT);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Test: Student's t-test (equal variances)");
  expect(screen.getByText('14')).toBeInTheDocument();
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: Not met');
  expect(check).toHaveTextContent('The pooled variance is wrong when variances differ, most of all with unequal n.');
  expect(check.className).toMatch(/Warning/);
});

test('a check that was not made is shown as not evaluated', async () => {
  await run({
    ...WELCH,
    assumptions: {
      ...WELCH.assumptions,
      equal_variance: { ...WELCH.assumptions.equal_variance, status: 'not_evaluated', test_statistic: null, p_value: null, message: 'The check was not made: no group varies.' },
    },
  });
  const check = screen.getByTestId('equal-variance');
  expect(check).toHaveTextContent('Equal Variance: Not evaluated');
  expect(check).toHaveTextContent('The check was not made: no group varies.');
  expect(check).not.toHaveTextContent('p-value');
});
