/**
 * /modules/anova shows Guardian's confidence on the scale it is reported in.
 *
 * /api/guardian/check/ returns confidence_score as a fraction in [0, 1] (executed: 0.722 for
 * three normal groups whose report had one minor outlier violation). GuardianReportDisplay and
 * its gauge work in percent.
 * The module passed the fraction straight through, so 0.722 and a clean 1.0 both rendered as
 * "1%", in red, with the gauge's tooltip reading "Critical - Results may be unreliable" under a
 * report headed "All Assumptions Validated".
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
  default: { checkAssumptions: jest.fn() },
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
  expect(await screen.findByText('Guardian Assumption Report', {}, { timeout: 5000 })).toBeInTheDocument();
};

afterEach(() => jest.clearAllMocks());

// The header chip (its tooltip text is copied into aria-label) and the gauge's value heading.
const expectShownAs = (percentText, tooltipPercent) => {
  expect(screen.getByLabelText(`Confidence Score: ${tooltipPercent}`)).toHaveTextContent(percentText);
  expect(screen.getByRole('heading', { level: 6, name: percentText })).toBeInTheDocument();
  expect(screen.queryByText('1%')).not.toBeInTheDocument();
};

test('a reported confidence of 0.722 is shown as 72%, with the gauge reading it on the same scale', async () => {
  // As executed: one minor outlier violation gives 0.722.
  await runWith(0.722, [{ assumption: 'outliers', severity: 'minor', message: 'Outliers detected in group 2' }]);
  expectShownAs('72%', '72.2%');
  expect(screen.getByLabelText('Acceptable - Some assumptions questionable')).toBeInTheDocument();
});

test('a clean report (1.0) is shown as 100%, not as 1% and "Critical"', async () => {
  await runWith(1);
  expectShownAs('100%', '100.0%');
  expect(screen.getByLabelText('Excellent - All assumptions well supported')).toBeInTheDocument();
  expect(screen.queryByLabelText('Critical - Results may be unreliable')).not.toBeInTheDocument();
});

// The module replaced a score that the answer does not give by 0, and the report it shows called
// every answer that lets the test run "validated". An answer whose assumptions were not all
// assessed then read "All Assumptions Validated" over a gauge at 0%.
test('an answer whose assumptions were not all assessed is shown as not verified, and without a score', async () => {
  // what the server answers for three groups about which nothing is declared: the test runs, no score, nothing "satisfied"
  await runWithReport({ ...report(null), status: 'unverified', assumptions_satisfied: null });

  expect(screen.getByText('Assumptions Not Verified')).toBeInTheDocument();
  expect(screen.queryByText('All Assumptions Validated')).not.toBeInTheDocument();
  expect(screen.getByText('No score')).toBeInTheDocument();
  expect(screen.getByTestId('no-confidence-score')).toHaveTextContent(
    'No confidence score. A score is given only when every assumption of the test was assessed.'
  );
  expect(screen.queryByText('0%')).not.toBeInTheDocument();
  expect(screen.queryByLabelText('Critical - Results may be unreliable')).not.toBeInTheDocument();
});

test('an answer that says every assumption holds is shown as validated, with its score', async () => {
  await runWithReport({ ...report(1), status: 'clear', assumptions_satisfied: true });

  expect(screen.getByText('All Assumptions Validated')).toBeInTheDocument();
  expectShownAs('100%', '100.0%');
  expect(screen.queryByTestId('no-confidence-score')).not.toBeInTheDocument();
});

test('an answer that does not say whether the assumptions hold is not shown as validated, whatever its score', async () => {
  await runWithReport(report(1));

  expect(screen.getByText('Assumptions Not Verified')).toBeInTheDocument();
  expectShownAs('100%', '100.0%');
});
