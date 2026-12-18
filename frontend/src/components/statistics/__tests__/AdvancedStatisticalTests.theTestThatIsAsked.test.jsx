/**
 * /statistics/advanced-tests asks Guardian about the test that it computes, by that test's own name: Welch's t-test,
 * with which it opens, Student's t-test with the pooled variance, Welch's ANOVA and the classical one-way ANOVA. (It
 * once asked about "t_test" and "anova", which are Welch's tests on the server, while it computed the pooled tests, so
 * the panel spoke of a test that the page did not compute.)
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

test('each of the four tests is asked about under its own name', async () => {
  guardianService.checkAssumptions.mockResolvedValue({ status: 'unverified', can_proceed: true, violations: [], alternative_tests: [] });
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
  const asked = () => guardianService.checkAssumptions.mock.calls.map((call) => call[1]);
  await waitFor(() => expect(asked()).toEqual(['welch_t_test']));
  const choose = (name) => {
    fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
    fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name }));
  };
  choose("Student's t-test (equal variances)");
  await waitFor(() => expect(asked()).toEqual(['welch_t_test', 'student_t']));
  choose("Welch's ANOVA");
  await waitFor(() => expect(asked()).toEqual(['welch_t_test', 'student_t', 'welch_anova']));
  choose('One-way ANOVA (equal variances)');
  await waitFor(() => expect(asked()).toEqual(['welch_t_test', 'student_t', 'welch_anova', 'one_way_anova']));
  // a test that is no Guardian procedure of this page is not asked about
  choose('Chi-Square Test');
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(asked()).toHaveLength(4);
});
