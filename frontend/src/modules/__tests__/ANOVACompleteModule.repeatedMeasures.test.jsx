/**
 * The repeated-measures design of /modules/anova shows one p-value, the Greenhouse-Geisser
 * corrected one, and says so.
 *
 * It used to show "p (recommended)", chosen by Mauchly's test of sphericity: the uncorrected
 * p-value when the test passed, the corrected one when it did not, with an alert that said which.
 * The server makes no such test any more. The answer rendered here is the server's own
 * (fixtures/repeatedMeasuresAnswer.json, captured from the route).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import axios from 'axios';
import guardianService from '../../services/GuardianService';
import ANOVACompleteModule from '../ANOVACompleteModule';
import captured from './fixtures/repeatedMeasuresAnswer.json';

jest.setTimeout(20000);

jest.mock('axios', () => ({
  __esModule: true,
  default: { post: jest.fn(), get: jest.fn() },
}));
jest.mock('../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: jest.fn() },
}));

// A button stands in for the data-entry form; the other shared components are not under test.
jest.mock('../../components/statistical', () => ({
  DataInput: ({ onDataSubmit }) => (
    <button type="button" onClick={() => onDataSubmit(global.mockConditions)}>
      submit the conditions
    </button>
  ),
  FactorialDataInput: () => null,
  ResultDisplay: () => null,
  InterpretationPanel: () => null,
  DistributionPlot: () => null,
  TheoryCard: () => null,
  SimulationControl: () => null,
}));

beforeEach(() => {
  global.mockConditions = captured.request.groups;
  guardianService.checkAssumptions.mockResolvedValue(null);
  axios.post.mockResolvedValue({ data: captured.answer });
});
afterEach(() => jest.clearAllMocks());

const showResult = async () => {
  render(
    <MemoryRouter>
      <ANOVACompleteModule />
    </MemoryRouter>
  );
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
  fireEvent.click(screen.getByRole('button', { name: 'Repeated Measures' }));
  fireEvent.click(screen.getByRole('button', { name: 'submit the conditions' }));
  await screen.findByText('Repeated-Measures ANOVA', {}, { timeout: 5000 });
};

test('the request is the repeated-measures request the answer was captured for', async () => {
  await showResult();
  expect(axios.post).toHaveBeenCalledTimes(1);
  const body = axios.post.mock.calls[0][1];
  expect(body.anova_type).toBe('repeated_measures');
  expect(body.groups).toEqual(captured.request.groups);
});

test('one p-value is shown as the p-value: the corrected one, with how it was computed', async () => {
  await showResult();
  const row = screen.getByTestId('rm-p-value');
  expect(within(row).getByText('p')).toBeInTheDocument();
  expect(row).toHaveTextContent('Greenhouse-Geisser corrected (ε = 0.501507; df 1.00, 7.02)');
  expect(row).toHaveTextContent('0.1002');
  expect(row).not.toHaveTextContent('0.0555');
});

test('the uncorrected p-value is shown for the record, and named as such', async () => {
  await showResult();
  const row = screen.getByTestId('rm-p-value-without-correction');
  expect(row).toHaveTextContent('p without the correction (for the record)');
  expect(row).toHaveTextContent('0.0555');
});

test('the effect size is named as what it is', async () => {
  await showResult();
  expect(screen.getByTestId('rm-effect-size')).toHaveTextContent('Generalized η²0.144896');
  expect(screen.queryByText('Partial η²')).not.toBeInTheDocument();
});

test('the page says that no test of sphericity chooses the p-value, and shows none', async () => {
  await showResult();
  expect(screen.getByTestId('rm-correction-note')).toHaveTextContent(
    'The p-value is the Greenhouse-Geisser corrected one, whatever the data look like. No test of sphericity is made'
  );
  expect(document.body).not.toHaveTextContent(/recommended|Mauchly|sphericity is violated|sphericity holds|W = /);
  // the design's own description says the same
  expect(screen.getByText(/The p-value is Greenhouse-Geisser corrected in every case\./)).toBeInTheDocument();
});
