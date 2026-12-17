/**
 * /modules/anova shows Guardian's score on the scale it is reported in.
 *
 * /api/guardian/check/ returns confidence_score as a fraction in [0, 1] (executed: 0.722 for
 * three normal groups whose report had one minor outlier violation). The page once passed the
 * fraction to a display that worked in percent, so 0.722 and a clean 1.0 both read "1%". The panel
 * that all pages share prints it in percent itself.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import axios from 'axios';
import guardianService from '../../services/GuardianService';
import ANOVACompleteModule from '../ANOVACompleteModule';

// Each test renders the whole module and waits up to 5 s for the mocked Guardian report. Jest's
// default budget is 5 s for the whole test, which ran out for the genomics page tests under a
// loaded full-suite run ("Exceeded timeout of 5000 ms"), and CI runners can be slower.
jest.setTimeout(20000);

jest.mock('axios', () => ({
  __esModule: true,
  default: { post: jest.fn(), get: jest.fn() },
}));
jest.mock('../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: jest.fn(), requestFor: () => undefined },
}));
// The real data-entry widget is a form; the bug is downstream of it, so a button that submits
// three fixed groups stands in for it. The other shared components are not under test.
jest.mock('../../components/statistical', () => ({
  DataInput: ({ onDataSubmit }) => (
    <button type="button" onClick={() => onDataSubmit([[1, 2, 3, 4], [2, 3, 4, 5], [3, 4, 5, 6]])}>
      submit test groups
    </button>
  ),
  FactorialDataInput: () => null,
  ResultDisplay: () => null,
  InterpretationPanel: () => null,
  DistributionPlot: () => null,
  TheoryCard: () => null,
  SimulationControl: () => null,
}));

const report = (confidence, violations = []) => ({
  test_type: 'anova',
  can_proceed: true,
  confidence_score: confidence,
  assumptions_checked: ['normality', 'variance_homogeneity', 'outliers'],
  violations,
  alternative_tests: [],
});

const runWith = async (confidence, violations) => runWithReport(report(confidence, violations));

const runWithReport = async (answer) => {
  guardianService.checkAssumptions.mockResolvedValue(answer);
  axios.post.mockRejectedValue(new Error('ANOVA call not under test'));
  render(
    <MemoryRouter>
      <ANOVACompleteModule />
    </MemoryRouter>
  );
  fireEvent.click(screen.getByRole('tab', { name: /Analysis/ }));
  fireEvent.click(screen.getByRole('button', { name: 'submit test groups' }));
  expect(await screen.findByTestId('guardians-answer', {}, { timeout: 5000 })).toBeInTheDocument();
  expect(await screen.findByText(/Confidence Score:/, {}, { timeout: 5000 })).toBeInTheDocument();
};

afterEach(() => jest.clearAllMocks());

test('a reported score of 0.722 is shown as 72.2%', async () => {
  // As executed: one minor outlier violation gives 0.722.
  await runWith(0.722, [{ assumption: 'outliers', severity: 'minor', message: 'Outliers detected in group 2' }]);
  expect(screen.getByText('72.2%')).toBeInTheDocument();
  expect(screen.queryByText(/^(0\.7|1)%$/)).not.toBeInTheDocument();
});

test('a clean report (1.0) is shown as 100.0%, not as 1%', async () => {
  await runWith(1);
  expect(screen.getByText('100.0%')).toBeInTheDocument();
  expect(screen.queryByText('1.0%')).not.toBeInTheDocument();
});

// The module replaced a score that the answer does not give by 0, and showed an answer whose
// assumptions were not all assessed as "validated", over a gauge at 0%.
test('an answer whose assumptions were not all assessed has no score, and the page says why', async () => {
  // what the server answers for three groups about which nothing is declared: the test runs, no score, nothing "satisfied"
  await runWithReport({ ...report(null), status: 'unverified', assumptions_satisfied: null });
  expect(screen.getByTestId('guardian-status')).toHaveTextContent('unverified');
  expect(screen.getByTestId('no-confidence-score')).toHaveTextContent(
    'Confidence Score: none. A score is given only when every assumption of the test was assessed.'
  );
  expect(screen.queryByText('0.0%')).not.toBeInTheDocument();
});
