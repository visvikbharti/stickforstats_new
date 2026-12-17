/**
 * /statistics/advanced-tests computes Student's t-test with the pooled variance, and the classical one-way ANOVA. It asks
 * Guardian about them by those names. It asked about "t_test" and "anova", which are Welch's tests on the server, so the
 * panel spoke of a test that the page does not compute.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import AdvancedStatisticalTests from '../AdvancedStatisticalTests';
import guardianService from '../../../services/GuardianService';

jest.setTimeout(60000);
jest.mock('../../../services/GuardianService', () => ({ __esModule: true, default: { checkAssumptions: jest.fn(), requestFor: jest.fn() } }));
jest.mock('../../Guardian/TransformationWizard', () => () => null);
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: () => Stub });
});

test('the t-test and the ANOVA are asked about under the names of the tests that the page computes', async () => {
  guardianService.checkAssumptions.mockResolvedValue({ status: 'unverified', can_proceed: true, violations: [], alternative_tests: [] });
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
  await waitFor(() => expect(guardianService.checkAssumptions.mock.calls.map((call) => call[1])).toEqual(['student_t']));
  fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: /ANOVA/ }));
  await waitFor(() => expect(guardianService.checkAssumptions.mock.calls.map((call) => call[1])).toEqual(['student_t', 'one_way_anova']));
});
