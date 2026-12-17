/**
 * The regression calculator of the hub asks Guardian about the regression that it fits: the outcome first, as the
 * server reads the columns, and the predictors after it. It sent the outcome last, so the checks of the assumptions
 * were those of a regression of the first predictor on the others and on the outcome.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import RegressionCalculator from '../RegressionCalculator';
import { SettingsProvider } from '../../../context/SettingsContext';
import guardianService from '../../../services/GuardianService';

jest.setTimeout(60000);
jest.mock('../../../services/GuardianService', () => ({ __esModule: true, default: { checkAssumptions: jest.fn(), requestFor: jest.fn() } }));
jest.mock('../../../services/RegressionAnalysisService', () => ({ RegressionAnalysisService: class {} }));
jest.mock('../../Guardian/TransformationWizard', () => () => null);
jest.mock('jspdf', () => class {});
jest.mock('jspdf-autotable', () => ({}));
jest.mock('file-saver', () => ({ saveAs: () => {} }));
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});

const Y = [10.5, 12.3, 8.7, 11.9];
const X1 = [2.3, 3.1, 1.9, 2.8];
const X2 = [4.1, 5.2, 3.8, 4.9];

const enter = (rows) => {
  guardianService.checkAssumptions.mockResolvedValue({ status: 'unverified', can_proceed: true, violations: [], alternative_tests: [] });
  render(<SettingsProvider><RegressionCalculator /></SettingsProvider>);
  fireEvent.change(screen.getByLabelText(/Enter Data/), { target: { value: rows.map((row) => row.join(', ')).join('\n') } });
  fireEvent.click(screen.getByRole('button', { name: 'Parse Data' }));
};

test('one predictor: the outcome is the first column', async () => {
  enter(Y.map((y, i) => [y, X1[i]]));
  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenCalled());
  const [data, test] = guardianService.checkAssumptions.mock.calls.at(-1);
  expect([data, test]).toEqual([[Y, X1], 'regression']);
});

test('several predictors: the outcome first, and every predictor after it', async () => {
  enter(Y.map((y, i) => [y, X1[i], X2[i]]));
  fireEvent.mouseDown(screen.getAllByRole('combobox')[1]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: /Multiple/ }));
  await waitFor(() => expect(guardianService.checkAssumptions.mock.calls.at(-1)[0]).toHaveLength(3));
  expect(guardianService.checkAssumptions.mock.calls.at(-1)[0]).toEqual([Y, X1, X2]);
});
