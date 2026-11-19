/**
 * The Causal Inference page says "not assessed by Guardian" where the server says so.
 *
 * Each result block of the page carried a Guardian panel and a Guardian badge that showed when the
 * answer held Guardian fields. The routes the page calls never sent any. They send the statement
 * that Guardian did not assess the analysis, and the page shows it as one line above the result.
 */

import React from 'react';
import { render, screen, fireEvent, within } from '@testing-library/react';
import CausalInferenceModule from '../CausalInferenceModule';
import causalInferenceService from '../../services/CausalInferenceService';

jest.mock('../../services/CausalInferenceService', () => ({
  __esModule: true,
  default: { differenceInDifferences: jest.fn() },
}));
// The graph builder draws with a library that Jest cannot load here; this test does not open its tab.
jest.mock('../../components/causal/DAGBuilder', () => () => null);

const marker = {
  assessed: false,
  status: 'not assessed by Guardian',
  analysis: 'difference_in_differences',
  message: 'Guardian did not assess this analysis. It is not one of the procedures Guardian has rules for, so none of its assumptions was checked.',
};
const estimate = { did_estimate: 1.234, se: 0.321, t_stat: 3.84, p_value: 0.0004, ci_lower: 0.6, ci_upper: 1.87, success: true, method: 'did' };

const choose = (index, option) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByText(option));
};

const runTheEstimate = async (answer) => {
  causalInferenceService.differenceInDifferences.mockResolvedValue(answer);
  render(<CausalInferenceModule />);
  fireEvent.change(screen.getByPlaceholderText(/Paste data here/), {
    target: { value: 'y,treated,post\n1,0,0\n2,0,1\n1.5,1,0\n4,1,1\n1.2,0,0\n2.1,0,1\n1.4,1,0\n4.2,1,1' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Parse Data' }));
  fireEvent.click(screen.getByRole('tab', { name: 'Diff-in-Diff' }));
  choose(0, 'y');
  choose(1, 'treated');
  choose(2, 'post');
  fireEvent.click(screen.getByRole('button', { name: 'Run DiD Analysis' }));
  await screen.findByText('DiD Effect');
};

test('an estimate that carries the statement shows the line, and no Guardian panel or badge', async () => {
  await runTheEstimate({ ...estimate, guardian: marker });
  expect(screen.getByText('1.234')).toBeTruthy();                // the result itself
  const line = screen.getByTestId('not-assessed-by-guardian');
  expect(line.textContent).toBe(
    'This analysis is not assessed by Guardian. A difference-in-differences estimate is not one of the procedures ' +
    'Guardian has rules for, so none of its assumptions was checked.'
  );
  expect(screen.queryByText(/Confidence/i)).toBeNull();
  expect(screen.queryByText(/Assumptions Checked/i)).toBeNull();
});

test('an estimate without the statement shows no line: the page says nothing of its own', async () => {
  await runTheEstimate(estimate);
  expect(screen.getByText('1.234')).toBeTruthy();
  expect(screen.queryByTestId('not-assessed-by-guardian')).toBeNull();
});

test('an answer that says it was assessed shows no line', async () => {
  await runTheEstimate({ ...estimate, guardian: { ...marker, assessed: true } });
  expect(screen.queryByTestId('not-assessed-by-guardian')).toBeNull();
});
