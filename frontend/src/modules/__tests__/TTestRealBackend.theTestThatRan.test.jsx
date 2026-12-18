/**
 * /modules/t-test-real: the page shows the test that ran, by the name the answer gives it, and its
 * degrees of freedom.
 *
 * The route computes Welch's t-test for two samples unless it is asked for equal variances. The
 * page asks for nothing, so it gets Welch's test, with fractional degrees of freedom. The page
 * printed them as the 50-digit text of the answer. What holds of the assumptions, that of equal
 * variances among them, is in Guardian's answer (thePagesAskGuardianAboutTheirTest.test.jsx).
 *
 * The answers rendered here are the server's own (fixtures/tTestAnswers.json, captured from the
 * route): the page's request for its own example, and the answers of five other requests, which
 * the page does not make and must show as they are. The page's own service reads them.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import TTestRealBackend from '../TTestRealBackend';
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
jest.mock('../../components/Guardian/GuardiansAnswer', () => () => null);
// The page frame needs the app's dark-mode context; it is not under test.
jest.mock('../../components/common/ProfessionalContainer', () => ({ children }) => <div>{children}</div>);

const run = async (answer) => {
  mockAnswer = answer;
  mockSent.length = 0;
  render(<MemoryRouter><TTestRealBackend /></MemoryRouter>);
  fireEvent.click(screen.getByRole('button', { name: 'Load Example' }));
  fireEvent.click(screen.getByRole('button', { name: /Calculate \(Real Backend\)/ }));
  await screen.findByTestId('test-that-ran');
};

test('the captured answers are those the tests below need', () => {
  expect([captured.t_test_real.answer.procedure, captured.groups_of_unlike_spread_with_equal_variances.answer.procedure]).toEqual(['welch_t', 'independent_t']);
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

test("Welch's test on the page's example: its name, and fractional degrees of freedom with two decimals", async () => {
  const { answer } = captured.t_test_real;
  await run(answer);
  const df = answer.high_precision_result.df;
  expect(Number.isInteger(Number(df))).toBe(false);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Test: Welch's t-test");
  expect(screen.getByText(Number(df).toFixed(2))).toBeInTheDocument();
  expect(screen.queryByText(df)).not.toBeInTheDocument();
});

test("Student's test: its name, and whole degrees of freedom", async () => {
  const { answer } = captured.groups_of_unlike_spread_with_equal_variances;
  await run(answer);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Test: Student's t-test (equal variances)");
  expect(answer.high_precision_result.df).toBe('14');
  expect(screen.getByText('14')).toBeInTheDocument();
});

test('the page makes no check of its own of the assumptions', async () => {
  await run(captured.groups_of_unlike_spread.answer);
  expect(screen.queryByText(/Assumption Checks/)).toBeNull();
  expect(screen.queryByTestId('equal-variance')).toBeNull();
});
