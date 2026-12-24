/**
 * /statistics/advanced-tests asks the server for the Mann-Whitney U test, as the analysis hub does, and shows the method
 * that the server names. (Until version 1.3.0 the page computed U and a p-value in the browser, by a normal approximation
 * without a correction for ties and without a continuity correction, so its p-value differed from every other
 * Mann-Whitney result of the software.) When the server does not answer, nothing is computed in its place.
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

const chooseMannWhitney = () => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[0]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: 'Mann-Whitney U Test' }));
};

beforeEach(() => {
  guardianService.checkAssumptions.mockResolvedValue({ status: 'unverified', can_proceed: true, violations: [], alternative_tests: [] });
});
afterEach(() => { delete global.fetch; });

test('the request goes to the route of the server, with the two groups, and the page shows what the route answers', async () => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => ({ high_precision_result: { u_statistic: '12.5', p_value: '0.00123456789', z_score: '-3.1', method: 'normal approximation with the correction for ties' } }),
  });
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
  chooseMannWhitney();
  fireEvent.click(await screen.findByRole('button', { name: 'Perform Test' }));
  const toTheRoute = () => global.fetch.mock.calls.filter(([address]) => /\/v1\/nonparametric\/mann-whitney\/$/.test(String(address)));
  await waitFor(() => expect(toTheRoute()).toHaveLength(1));
  const [, request] = toTheRoute()[0];
  const body = JSON.parse(request.body);
  expect(body.group1).toEqual([5.1, 5.5, 4.9, 5.0, 5.2, 5.3, 4.8, 5.4, 5.1, 5.2]);
  expect(body.group2).toEqual([5.7, 5.9, 6.1, 5.8, 6.0, 5.9, 6.2, 5.8, 6.1, 5.9]);
  expect(body.alternative).toBe('two-sided');
  expect(await screen.findByTestId('title-of-the-result')).toHaveTextContent('Mann-Whitney U Test: results');
  // the statistic and the method are the server's: the page computed U = 0 for these two groups
  expect(screen.getByText('12.5')).toBeInTheDocument();
  expect(screen.getByTestId('method-of-the-result')).toHaveTextContent('normal approximation with the correction for ties');
});

test('the exact p-value is shown where the server gives one', async () => {
  global.fetch = jest.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => ({ high_precision_result: { u_statistic: '3', p_value: '0.5', exact_p_value: '0.25', method: 'exact' } }),
  });
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
  chooseMannWhitney();
  fireEvent.click(await screen.findByRole('button', { name: 'Perform Test' }));
  await screen.findByTestId('title-of-the-result');
  expect(screen.getByText(/0\.25/)).toBeInTheDocument();
  expect(screen.queryByText(/0\.5\b(?!\d)/)).toBeNull();
});

test('when the server does not answer, the page says so and computes nothing itself', async () => {
  global.fetch = jest.fn().mockResolvedValue({ ok: false, status: 503, json: async () => ({ error: 'no worker' }) });
  render(<MemoryRouter><AdvancedStatisticalTests /></MemoryRouter>);
  chooseMannWhitney();
  fireEvent.click(await screen.findByRole('button', { name: 'Perform Test' }));
  expect(await screen.findByTestId('the-test-was-not-computed')).toHaveTextContent(
    'The Mann-Whitney U test was not computed: no worker Nothing is computed in the browser in its place.');
  expect(screen.queryByTestId('title-of-the-result')).toBeNull();
});
