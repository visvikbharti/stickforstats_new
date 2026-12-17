/**
 * The t-test page (/modules/t-test) makes no check of its own of the assumptions, and recommends no test from one.
 *
 * It judged normality in the browser by skewness and kurtosis, wrote "Assumed based on study design" under independence,
 * called fewer than 20 values a reason for a rank test, and recommended the Mann-Whitney test, beside the answer of
 * Guardian about the same request. What is checked, and which test is named and why, is now said by that answer alone.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import axios from 'axios';
import guardianService from '../../services/GuardianService';
import TTestCompleteModule from '../TTestCompleteModule';

jest.setTimeout(60000);
jest.mock('axios', () => ({ __esModule: true, default: { post: jest.fn(), get: jest.fn() } }));
jest.mock('../../services/GuardianService', () => ({ __esModule: true, default: { checkAssumptions: jest.fn(), requestFor: jest.fn() } }));
window.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };

// Eight values each, one of them far away: the page's own check failed on the size and on the shape.
const SKEWED = ['1, 1.1, 0.9, 1.2, 1, 1.1, 0.9, 400', '2, 2.1, 1.9, 2.2, 2, 2.1, 1.9, 900'];
// The server's answers for these sixteen values (18 Dec 2026): Guardian's, shortened to what this test reads, and the test's.
const BECAUSE = 'Normality rejected in group 2 (W = 0.4187, p = 1.06e-6); smallest n = 8.';
const ANSWER = {
  test_type: 'student_t', procedure: 'independent_t', status: 'caveats', can_proceed: true, confidence_score: null,
  violations: [{ assumption: 'normality', test_name: 'Shapiro-Wilk', severity: 'critical', p_value: 1.0562349194117462e-06, statistic: 0.41870008263945846, message: BECAUSE, recommendation: '' }],
  alternative_tests: ['mann_whitney'], recommendations: [{ test: 'mann_whitney', because: BECAUSE }],
  test_labels: { independent_t: "Student's t-test (equal variances)", mann_whitney: 'Mann-Whitney U test' },
  guardian_status: { level: 'danger', message: 'The test runs. A critical finding was reported for: normality. Read it with the result.' },
};
const RESULT = { t_statistic: '-0.51597045647868468', p_value: '0.613927140337850953', df: '14', alternative: 'two-sided' };

const run = async (answer) => {
  guardianService.checkAssumptions.mockResolvedValue(answer);
  axios.post.mockResolvedValue({ data: { high_precision_result: RESULT } });
  render(<MemoryRouter><TTestCompleteModule /></MemoryRouter>);
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
  fireEvent.change(screen.getByLabelText('Sample 1 (Control/Group A)'), { target: { value: SKEWED[0] } });
  fireEvent.change(screen.getByLabelText('Sample 2 (Treatment/Group B)'), { target: { value: SKEWED[1] } });
  fireEvent.click(screen.getByRole('button', { name: /Perform Analysis/ }));
  await screen.findByText(/The test is not statistically significant/);
};

test('without an answer of Guardian the page names no other test and passes no assumption', async () => {
  await run(null);
  expect(screen.queryByText('Assumptions Check')).not.toBeInTheDocument();
  expect(screen.queryByText(/Assumed based on study design/)).not.toBeInTheDocument();
  expect(document.body.textContent).not.toMatch(/non-parametric|Mann-Whitney|Small sample size|approximately normal|may violate normality/i);
});

test('the test that is named, and the reason, are those of Guardian\'s answer, in its panel', async () => {
  await run(ANSWER);
  expect(await screen.findByTestId('named-mann_whitney')).toHaveTextContent(`Mann-Whitney U test. ${BECAUSE}`);
  expect(screen.getAllByText(/Mann-Whitney/)).toHaveLength(within(screen.getByTestId('tests-named')).getAllByText(/Mann-Whitney/).length);
  // and the result of the test that was asked for stands beside it
  expect(screen.getByText(/The test is not statistically significant \(p = 0\.6139/)).toBeInTheDocument();
});
