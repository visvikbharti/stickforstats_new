/**
 * The two hub pages that show a normality test print an Anderson-Darling answer under its own name,
 * and the smallest p-value of its approximation as a bound.
 *
 * Above 5,000 values the server computes the Anderson-Darling statistic. The normality tab printed
 * its smallest p-value as "1.00e-12", and the distribution tab printed the answer under the heading
 * "Shapiro-Wilk Normality Test".
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import NormalityTests from '../statistical-tests/NormalityTests';
import DistributionAnalysis from '../visualizations/DistributionAnalysis';

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    BarChart: Stub, Bar: Stub, LineChart: Stub, Line: Stub, ScatterChart: Stub, Scatter: Stub, ComposedChart: Stub,
    XAxis: Stub, YAxis: Stub, CartesianGrid: Stub, Tooltip: Stub, Legend: Stub, ResponsiveContainer: Stub, ReferenceLine: Stub,
  };
});
// Plain functions: CRA's resetMocks would clear jest.fn implementations defined here.
jest.mock('../utils/hubTestService', () => ({
  __esModule: true,
  runNormalityTests: () =>
    Promise.resolve({
      n: 6000, alpha: 0.05, primaryTest: 'Anderson-Darling', isNormal: false,
      summary: 'Anderson-Darling (the appropriate test at n = 6000) gives p < 1e-12.',
      descriptives: {},
      tests: [
        { name: 'Shapiro-Wilk', statistic: null, statisticLabel: 'W', pValue: null, pValueIsUpperBound: false, normal: null, note: 'Not run' },
        { name: 'Anderson-Darling', statistic: 147.4217, statisticLabel: 'A²', pValue: 1e-12, pValueIsUpperBound: true, normal: false, note: '' },
        { name: "D'Agostino-Pearson", statistic: 2194.01, statisticLabel: 'K²', pValue: 0.0004, pValueIsUpperBound: false, normal: false, note: '' },
      ],
    }),
}));
jest.mock('../../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkNormality: () => new Promise(() => {}), requestFor: () => undefined },
}));
jest.mock('../../Guardian/GuardianWarning', () => () => null);
jest.mock('../../common', () => ({ CodeExportPanel: () => null }));
jest.mock('../../statistical-debugger', () => ({ DebuggerPanel: () => null }));

jest.setTimeout(20000);

const rows = [1.1, 1.5, 2.4, 3.3, 5.0, 9.8, 12.5, 30.1].map((value) => ({ value }));

const chooseTheColumn = () => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'value' }));
};

test('the normality tab prints the bound in the Anderson-Darling row', async () => {
  render(<NormalityTests data={rows} />);
  chooseTheColumn();
  const row = await screen.findByRole('row', { name: /^Anderson-Darling/ });
  expect(within(row).getByText('< 1e-12')).toBeInTheDocument();
  expect(screen.queryAllByText(/1\.00e-12/)).toHaveLength(0);
  // a p-value that is not a bound prints as before
  expect(screen.getByText('4.00e-4')).toBeInTheDocument();
});

test('the distribution tab names the test that was run and prints the bound', async () => {
  render(<DistributionAnalysis data={rows} />);
  chooseTheColumn();
  // the answer of the normality test is shown under the Q-Q plot
  fireEvent.mouseDown(screen.getAllByRole('combobox')[1]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'Q-Q Plot' }));
  expect(await screen.findByText('Normality test (Anderson-Darling):')).toBeInTheDocument();
  expect(screen.getByText(/P-value: < 1e-12/)).toBeInTheDocument();
  expect(screen.queryAllByText(/Shapiro-Wilk Normality Test/)).toHaveLength(0);
  expect(screen.queryAllByText(/1\.00e-12/)).toHaveLength(0);
});
