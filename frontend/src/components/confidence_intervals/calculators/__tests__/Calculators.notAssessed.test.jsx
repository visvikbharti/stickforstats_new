/**
 * The sample-based and the bootstrap interval calculators say "not assessed by Guardian" and ask
 * Guardian nothing.
 *
 * Both sent their sample to the Guardian check under the name of a t-test "for data quality
 * checks", showed the answer as a Guardian panel, and locked the button "Calculate" after a critical
 * finding ("Calculation Blocked - Fix Violations"): a bootstrap interval was held back by the
 * normality check of a t-test. An interval of these calculators is not one of Guardian's procedures,
 * and the routes that compute them say so in their answers.
 */

import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import SampleBasedCalculator from '../SampleBasedCalculator';
import BootstrapCalculator from '../BootstrapCalculator';

jest.setTimeout(30000);

// Counts every use of the Guardian service. (A plain object: CRA's resetMocks would clear a jest.fn.)
const mockCalls = [];
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  default: new Proxy({}, {
    get: (_target, name) => (...args) => {
      mockCalls.push([name, args]);
      // An answer that used to lock both calculators: a critical finding, and "cannot proceed".
      return Promise.resolve({ can_proceed: false, violations: [{ assumption: 'normality', severity: 'critical' }] });
    },
  }),
}));

// axios cannot be loaded by Jest here, and nothing in these tests is sent.
jest.mock('axios', () => ({
  __esModule: true,
  default: { get: () => Promise.resolve({ data: [] }), post: () => Promise.resolve({ data: {} }) },
}));

jest.mock('notistack', () => ({ useSnackbar: () => ({ enqueueSnackbar: () => {} }) }));

jest.mock('../../visualizations/IntervalVisualization', () => ({ __esModule: true, default: () => null }));

// Values on which the check of a t-test finds a critical departure from normality.
const SKEWED = '1, 1, 1, 2, 2, 3, 4, 40, 95, 300';

beforeEach(() => {
  mockCalls.length = 0;
});

const typed = (label) => fireEvent.change(screen.getByLabelText(label), { target: { value: SKEWED } });

describe('the sample-based calculator', () => {
  test('shows the line for an interval of a mean, and no Guardian panel', () => {
    render(<SampleBasedCalculator project={null} projectData={[]} onSaveResult={() => {}} />);
    expect(screen.getByTestId('not-assessed-by-guardian')).toHaveTextContent(
      'This analysis is not assessed by Guardian. A confidence interval is not one of the procedures Guardian has ' +
        'rules for, so none of its assumptions was checked.'
    );
  });

  test('shows the line for every type of interval, not only where a Guardian panel used to stand', () => {
    render(<SampleBasedCalculator project={null} projectData={[]} onSaveResult={() => {}} />);
    // MUI opens a Select on mouseDown of the element that shows its value
    fireEvent.mouseDown(screen.getByText('Mean (Unknown Variance)'));
    fireEvent.click(within(screen.getByRole('listbox')).getByText('Proportion (Wilson)'));
    expect(screen.getByLabelText('Enter Binary Data')).toBeInTheDocument();      // the type did change
    expect(screen.getByTestId('not-assessed-by-guardian')).toHaveTextContent('A confidence interval is not one of the procedures');
  });

  test('asks Guardian nothing about the sample and does not lock the calculation', async () => {
    render(<SampleBasedCalculator project={null} projectData={[]} onSaveResult={() => {}} />);
    const calculate = screen.getByRole('button', { name: /calculate confidence interval/i });
    expect(calculate).toBeDisabled();              // no data yet
    typed('Enter Numeric Data');
    await waitFor(() => expect(calculate).toBeEnabled());
    // time for a request to be sent, had the page still sent one
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(mockCalls).toEqual([]);
    expect(calculate).toBeEnabled();
    expect(calculate).toHaveTextContent('Calculate Confidence Interval');
    expect(document.body).not.toHaveTextContent(/Calculation Blocked|Validating Assumptions|Fix Violations|Fix Data/);
  });
});

describe('the bootstrap calculator', () => {
  test('shows the line, and no Guardian panel', () => {
    render(<BootstrapCalculator project={null} projectData={[]} onSaveResult={() => {}} />);
    expect(screen.getByTestId('not-assessed-by-guardian')).toHaveTextContent(
      'This analysis is not assessed by Guardian. A bootstrap confidence interval is not one of the procedures ' +
        'Guardian has rules for, so none of its assumptions was checked.'
    );
  });

  test('asks Guardian nothing about the sample and does not lock the calculation', async () => {
    render(<BootstrapCalculator project={null} projectData={[]} onSaveResult={() => {}} />);
    const calculate = screen.getByRole('button', { name: /calculate bootstrap interval/i });
    expect(calculate).toBeDisabled();              // no data yet
    typed('Enter Numeric Data');
    await waitFor(() => expect(calculate).toBeEnabled());
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(mockCalls).toEqual([]);
    expect(calculate).toBeEnabled();
    expect(calculate).toHaveTextContent('Calculate Bootstrap Interval');
    expect(document.body).not.toHaveTextContent(/Calculation Blocked|Validating Data Quality|Fix Violations|Fix Data/);
  });
});
