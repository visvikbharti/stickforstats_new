/**
 * The two-way design of /modules/anova says "not assessed by Guardian" and asks Guardian nothing.
 *
 * The module sent the cells of the two-way design to the Guardian check as the groups of "anova",
 * which is Welch's one-way ANOVA, and showed that answer (with a card offering the Kruskal-Wallis
 * test) above the two-way result. A two-way ANOVA is not one of Guardian's procedures.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import axios from 'axios';
import guardianService from '../../services/GuardianService';
import ANOVACompleteModule from '../ANOVACompleteModule';

jest.setTimeout(20000);

jest.mock('axios', () => ({
  __esModule: true,
  default: { post: jest.fn(), get: jest.fn() },
}));
jest.mock('../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: jest.fn(), requestFor: () => undefined },
}));

const rows = [];
['low', 'high'].forEach((dose, i) => {
  ['a', 'b'].forEach((strain, j) => {
    [0, 1, 2].forEach((k) => rows.push({ factor1: dose, factor2: strain, value: 10 + 3 * i + 5 * j + 0.4 * k }));
  });
});

// Two buttons stand in for the two data-entry forms; the other shared components are not under test.
jest.mock('../../components/statistical', () => ({
  DataInput: ({ onDataSubmit }) => (
    <button type="button" onClick={() => onDataSubmit([[1, 2, 3, 4], [2, 3, 4, 5], [3, 4, 5, 6]])}>
      submit three groups
    </button>
  ),
  FactorialDataInput: ({ onSubmit }) => (
    <button type="button" onClick={() => onSubmit({ rows: global.mockTwoWayRows, names: { factor1: 'dose', factor2: 'strain' } })}>
      submit two-way rows
    </button>
  ),
  ResultDisplay: () => null,
  InterpretationPanel: () => null,
  DistributionPlot: () => null,
  TheoryCard: () => null,
  SimulationControl: () => null,
}));

// What POST /api/v1/stats/anova/ answers for a two-way request (the shape the adapter's own test uses).
const answer = {
  high_precision_result: {
    anova_type: 'two_way',
    design: { factor1_n_levels: 2, factor2_n_levels: 2, balanced: true, cell_sizes: [3, 3, 3, 3], n_total: 12, sum_of_squares_type: 2, interaction: true },
    effects: [
      { name: 'factor1', f_statistic: 4.2, p_value: 0.074, df: 1, df_residual: 8, sum_of_squares: 10.5, mean_square: 10.5, partial_eta_squared: 0.344 },
      { name: 'factor2', f_statistic: 96.3, p_value: 9.7e-6, df: 1, df_residual: 8, sum_of_squares: 240.1, mean_square: 240.1, partial_eta_squared: 0.923 },
      { name: 'interaction', f_statistic: 18.7, p_value: 0.0025, df: 1, df_residual: 8, sum_of_squares: 46.6, mean_square: 46.6, partial_eta_squared: 0.700 },
    ],
    r_squared: 0.94,
    adjusted_r_squared: 0.91,
  },
};

beforeEach(() => {
  global.mockTwoWayRows = rows;
});
afterEach(() => jest.clearAllMocks());

const open = () => {
  render(
    <MemoryRouter>
      <ANOVACompleteModule />
    </MemoryRouter>
  );
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
};

test('a two-way result shows the line, and the check is not asked', async () => {
  axios.post.mockResolvedValue({ data: answer });
  open();
  fireEvent.click(screen.getByRole('button', { name: 'Two-Way' }));
  fireEvent.click(screen.getByRole('button', { name: 'submit two-way rows' }));

  const line = await screen.findByTestId('not-assessed-by-guardian', {}, { timeout: 5000 });
  expect(line).toHaveTextContent(
    'This analysis is not assessed by Guardian. A two-way ANOVA is not one of the procedures Guardian has rules for, ' +
    'so none of its assumptions was checked.'
  );
  expect(guardianService.checkAssumptions).not.toHaveBeenCalled();
  expect(axios.post).toHaveBeenCalledTimes(1);
  expect(axios.post.mock.calls[0][1].anova_type).toBe('two_way');
  expect(screen.queryByTestId('guardians-answer')).not.toBeInTheDocument();
  expect(screen.queryByTestId('tests-named')).not.toBeInTheDocument();
});

test('the one-way design still asks the check about the groups, and shows no such line', async () => {
  guardianService.checkAssumptions.mockResolvedValue({
    test_type: 'welch_anova', procedure: 'welch_anova', test_labels: { welch_anova: "Welch's ANOVA" }, can_proceed: true, confidence_score: 1, assumptions_checked: ['normality', 'outliers'], violations: [], alternative_tests: [],
  });
  axios.post.mockRejectedValue(new Error('the ANOVA call is not under test'));
  open();
  fireEvent.click(screen.getByRole('button', { name: 'submit three groups' }));

  expect(await screen.findByTestId('the-test-assessed', {}, { timeout: 5000 })).toHaveTextContent("Test assessed: Welch's ANOVA");
  expect(guardianService.checkAssumptions).toHaveBeenCalledTimes(1);
  expect(guardianService.checkAssumptions.mock.calls[0][1]).toBe('welch_anova');
  expect(screen.queryByTestId('not-assessed-by-guardian')).not.toBeInTheDocument();
});
