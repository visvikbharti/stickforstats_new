/**
 * /modules/anova-real: an answer without a p-value is called neither significant nor not significant.
 *
 * The server answers a one-way request with "p_value": null where Welch's ANOVA is not defined
 * (a group without variation). Number(null) is 0, and 0 < 0.05, so the page said "There is a
 * significant difference between groups" beside a dash.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import ANOVARealBackend from '../ANOVARealBackend';
import { NO_P_VALUE_CAME } from '../../utils/formatStats';

const mockAnswer = { value: null };
jest.mock('../../services/HighPrecisionStatisticalService', () => ({
  // A plain class: CRA's resetMocks would clear a jest.fn implementation defined here.
  HighPrecisionStatisticalService: class {
    performANOVA() { return Promise.resolve(mockAnswer.value); }
  },
}));
jest.mock('../../components/common/ProfessionalContainer', () => ({ children }) => <div>{children}</div>);
jest.mock('../../components/Guardian/GuardiansAnswer', () => () => null);

const settle = () => act(async () => { await new Promise((resolve) => setTimeout(resolve, 0)); });

const ask = async (pValue) => {
  mockAnswer.value = {
    high_precision_result: {
      f_statistic: pValue === 0.5 ? '0.7' : null, p_value: pValue, df_between: 2, df_within: 6,
      ss_between: '1', ss_within: '2', ss_total: '3', ms_between: '0.5', ms_within: '0.33',
    },
    effect_sizes: null,
  };
  render(<MemoryRouter><ANOVARealBackend /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText('Group 1'), { target: { value: '1, 1, 1' } });
  fireEvent.change(screen.getByLabelText('Group 2'), { target: { value: '2, 3, 4' } });
  fireEvent.change(screen.getByLabelText('Group 3'), { target: { value: '3, 5, 9' } });
  fireEvent.click(screen.getByRole('button', { name: 'Calculate' }));
  await settle();
};

test.each([[null], ['nan'], [undefined], ['']])('a p-value of %p: a dash, and no word on significance', async (pValue) => {
  await ask(pValue);
  expect(screen.getByText(NO_P_VALUE_CAME)).toBeInTheDocument();
  expect(screen.queryByText(/There is a significant difference/)).toBeNull();
  expect(screen.queryByText(/There is no significant difference/)).toBeNull();
});

test('a p-value of 0.5 is still called not significant', async () => {
  await ask(0.5);
  expect(screen.getByText(/There is no significant difference between groups/)).toBeInTheDocument();
  expect(screen.queryByText(NO_P_VALUE_CAME)).toBeNull();
});
