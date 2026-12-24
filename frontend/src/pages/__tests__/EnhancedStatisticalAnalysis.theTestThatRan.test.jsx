/**
 * /enhanced-analysis: the interpretation of a t-test names the test that ran.
 *
 * The page sends two groups and says nothing of the variances, so the route answers with Welch's
 * t-test and names it. The page showed a p-value under the heading "T-Test" and no name.
 *
 * The answer rendered here is the server's own (modules/__tests__/fixtures/tTestAnswers.json,
 * captured from the route for the request this page makes with its own example).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import EnhancedStatisticalAnalysis from '../EnhancedStatisticalAnalysis';
import captured from '../../modules/__tests__/fixtures/tTestAnswers.json';

jest.setTimeout(10 * 60 * 1000);

// A plain function: CRA's resetMocks would clear a jest.fn implementation defined here.
let mockPost;
jest.mock('axios', () => ({ __esModule: true, default: { post: (...args) => mockPost(...args) } }));
jest.mock('notistack', () => ({ useSnackbar: () => ({ enqueueSnackbar: () => {} }) }));
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});

const { request: REQUEST, answer: ANSWER } = captured.enhanced_analysis;

const choose = (optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const run = async (answer) => {
  const sent = [];
  mockPost = (url, body) => {
    sent.push({ url, body });
    return Promise.resolve({ data: answer });
  };
  render(<EnhancedStatisticalAnalysis />);
  choose(/T-Test/);
  fireEvent.click(screen.getByRole('button', { name: /Load Example/ }));
  fireEvent.click(screen.getByRole('button', { name: /Analyze|Run Analysis|Perform Analysis/ }));
  await screen.findByText('Statistical Significance');
  return sent;
};

test('the request names two groups and says nothing of the variances, and is the one the answer was captured for', async () => {
  const sent = await run(ANSWER);
  expect(sent).toHaveLength(1);
  expect(sent[0].url).toMatch(/\/stats\/ttest\/$/);
  expect(Object.keys(sent[0].body).sort()).toEqual(['data1', 'data2', 'test_type']);
  expect(sent[0].body).toEqual(REQUEST);
});

test('the interpretation names the test the answer names', async () => {
  expect([ANSWER.procedure, ANSWER.test_name]).toEqual(['welch_t', "Welch's t-test"]);
  await run(ANSWER);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Welch's t-test");
});

test("an answer of Student's test is named as Student's", async () => {
  const { answer } = captured.groups_of_unlike_spread_with_equal_variances;
  await run(answer);
  expect(screen.getByTestId('test-that-ran')).toHaveTextContent("Student's t-test (equal variances)");
});

test('an answer that names no test adds no line', async () => {
  await run({ high_precision_result: ANSWER.high_precision_result });
  expect(screen.queryByTestId('test-that-ran')).toBeNull();
});
