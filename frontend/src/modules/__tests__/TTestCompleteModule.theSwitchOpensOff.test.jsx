/**
 * /modules/t-test: the switch "Assume equal variances" is off when the page opens, so the test of two samples that
 * runs is Welch's t-test unless the reader asks for Student's, and the page names the test beside the switch.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import axios from 'axios';
import guardianService from '../../services/GuardianService';
import TTestCompleteModule from '../TTestCompleteModule';

jest.mock('axios', () => ({
  __esModule: true,
  default: { post: jest.fn(), get: jest.fn() },
}));
jest.mock('../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: jest.fn() },
}));

window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

const open = () => {
  guardianService.checkAssumptions.mockResolvedValue(null);
  axios.post.mockResolvedValue({
    data: { high_precision_result: { t_statistic: '-8.66', p_value: '7.76E-8', df: '17.9', alternative: 'two-sided' } },
  });
  render(
    <MemoryRouter>
      <TTestCompleteModule />
    </MemoryRouter>
  );
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
};
const theSwitch = () => screen.getByRole('checkbox', { name: 'Assume equal variances' });
const lastRequest = () => axios.post.mock.calls[axios.post.mock.calls.length - 1][1];

afterEach(() => jest.clearAllMocks());

test("the switch is off when the page opens, and the page says that Welch's t-test runs", () => {
  open();
  expect(theSwitch()).not.toBeChecked();
  expect(screen.getByTestId('the-test-of-two-samples')).toHaveTextContent(
    "Welch's t-test runs. Turn the switch on to ask for Student's t-test (equal variances)."
  );
});

test("a reader who touches nothing gets Welch's t-test; with the switch on, Student's is asked for and named", async () => {
  open();
  fireEvent.click(screen.getByRole('button', { name: /Medical/ }));
  fireEvent.click(screen.getByRole('button', { name: /Perform Analysis/ }));
  await waitFor(() => expect(axios.post).toHaveBeenCalled());
  const untouched = lastRequest();
  fireEvent.click(theSwitch());
  expect(theSwitch()).toBeChecked();
  expect(screen.getByTestId('the-test-of-two-samples')).toHaveTextContent("Student's t-test (equal variances) runs.");
  fireEvent.click(screen.getByRole('button', { name: /Perform Analysis/ }));
  await waitFor(() => expect(axios.post.mock.calls.length).toBeGreaterThan(1));
  const pooled = lastRequest();
  // the two requests differ in what they ask of the variances, and in nothing of the data
  expect(untouched.equal_variance).toBe(false);
  expect(pooled.equal_variance).toBe(true);
  expect([untouched.data1, untouched.data2]).toEqual([pooled.data1, pooled.data2]);
});
