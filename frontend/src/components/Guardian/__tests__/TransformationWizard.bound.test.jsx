/**
 * The transformation wizard names the normality test the server ran, and prints a bound as a bound.
 *
 * Above 5,000 values the server computes the Anderson-Darling statistic. The wizard printed its
 * p-value under the name "Shapiro-Wilk", and printed the smallest value of the approximation,
 * 1e-12, as if it had been computed: "Shapiro-Wilk p = 1.00e-12".
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import TransformationWizard from '../TransformationWizard';

jest.setTimeout(20000);

// Plain functions: CRA's resetMocks would clear jest.fn implementations defined here.
jest.mock('../../../services/TransformationService', () => ({
  __esModule: true,
  default: {
    flattenData: (data) => data,
    suggestTransformation: () =>
      Promise.resolve({
        success: true,
        data: {
          recommended: 'log', alternatives: [], reason: 'Right-skewed', expected_improvement: 50,
          normality_test: 'Anderson-Darling', current_p_value: 1e-12, current_p_value_is_upper_bound: true,
          estimated_p_value: 0.15, current_skewness: 2.1, current_kurtosis: 4.2, has_negative: false, has_zeros: false,
        },
      }),
    applyTransformation: () =>
      Promise.resolve({ success: true, data: { success: true, transformed_data: [0.1, 0.4, 0.9, 1.2, 1.6, 2.3] } }),
    validateTransformation: () =>
      Promise.resolve({
        success: true,
        data: {
          original_p_value: 1e-12, original_p_value_is_upper_bound: true,
          transformed_p_value: 0.0004, transformed_p_value_is_upper_bound: false,
          improvement: true, improvement_score: 60, still_violated: true, skewness_before: 2.1, skewness_after: 0.1,
          normality_test_before: 'Anderson-Darling', normality_test_after: 'Anderson-Darling',
        },
      }),
    getTransformationDisplayName: (name) => name,
    getTransformationDescription: () => 'Natural logarithm',
    exportCode: () => Promise.resolve({ success: true, code: '' }),
    downloadCodeFile: () => {},
  },
}));

window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

const next = () => fireEvent.click(screen.getByRole('button', { name: 'Next' }));

test('an Anderson-Darling answer is printed under its own name, and its smallest p-value as a bound', async () => {
  render(<TransformationWizard open onClose={() => {}} data={[1.1, 1.5, 2.4, 3.3, 5.0, 9.8]} violations={[]} />);
  next();
  expect(await screen.findByText('Current p-value: < 1e-12')).toBeInTheDocument();

  // The validation shows after going on to the Apply step and back (see TransformationWizard.pValue.test.jsx).
  next();
  next();
  fireEvent.click(await screen.findByRole('button', { name: 'Back' }));
  expect(await screen.findByText('Anderson-Darling p < 1e-12')).toBeInTheDocument();
  expect(screen.getByText('Anderson-Darling p = 4.00e-4')).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: 'Normality test p-value' })).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: '< 1e-12' })).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: '4.00e-4' })).toBeInTheDocument();
  expect(screen.getByText(/the Anderson-Darling test still indicates/)).toBeInTheDocument();
  expect(screen.queryAllByText(/Shapiro-Wilk/)).toHaveLength(0);
  expect(screen.queryAllByText(/1\.00e-12/)).toHaveLength(0);
});
