/**
 * The ICC panel of the Mixed Models page: a coefficient that was not computed is not "Poor
 * reliability", and an interval without bounds is not printed as "[, ]".
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import MixedModelsModule from '../MixedModelsModule';
import mixedModelsService from '../../services/MixedModelsService';
import { iccVerdict, iccInterval } from '../iccPanel';

jest.mock('../../services/MixedModelsService', () => ({
  __esModule: true,
  default: { calculateICC: jest.fn(), formatVarianceComponents: () => [] },
}));
jest.mock('../../components/Guardian', () => ({ GuardianReportDisplay: () => null, GuardianBadge: () => null }));

const NOT_EVALUATED = 'not evaluated: 1 of the 24 ratings are missing or not numbers; this coefficient needs every subject rated by every rater';
const missing = {
  success: true, method: 'icc', icc_type: 'ICC(2,1)', icc_value: null, ci_lower: null, ci_upper: null,
  f_value: null, p_value: null, n_subjects: 8, n_raters: 3, not_evaluated: NOT_EVALUATED,
};
const computed = { success: true, method: 'icc', icc_type: 'ICC(2,1)', icc_value: 0.8123, ci_lower: 0.5512, ci_upper: 0.9534, f_value: 14.02, p_value: 0.00002, not_evaluated: null };

const calculate = async (response) => {
  mixedModelsService.calculateICC.mockResolvedValue(response);
  render(<MixedModelsModule />);
  fireEvent.change(screen.getByPlaceholderText(/Paste data here/), { target: { value: 'r1,r2,r3\n1,2,3\n2,3,\n4,5,6' } });
  fireEvent.click(screen.getByRole('button', { name: 'Parse Data' }));
  fireEvent.click(screen.getByRole('button', { name: 'Calculate ICC' }));
  await screen.findByText('ICC Results');
};

test('a coefficient the server could not compute is shown as not evaluated, with the reason', async () => {
  await calculate(missing);

  expect(screen.getByText('Not evaluated: 1 of the 24 ratings are missing or not numbers; this coefficient needs every subject rated by every rater')).toBeInTheDocument();
  // none of the four bands (the page's help text uses the word too, without a bracket)
  expect(screen.queryByText(/reliability \((ICC|0)/)).not.toBeInTheDocument();
  expect(screen.queryByText(/\[.*,.*\]/)).not.toBeInTheDocument();
});

test('the missing rating of the pasted table is sent as a missing value', async () => {
  await calculate(missing);
  const [sent] = mixedModelsService.calculateICC.mock.calls[0];
  expect(sent.r1).toEqual([1, 2, 4]);
  expect(sent.r3[0]).toBe(3);
  expect(['', undefined, null]).toContain(sent.r3[1]);
});

test('a computed coefficient keeps its numbers, its interval and its band', async () => {
  await calculate(computed);

  expect(screen.getByText('0.812')).toBeInTheDocument();
  expect(screen.getByText('[0.55, 0.95]')).toBeInTheDocument();
  expect(screen.getByText('Excellent reliability (ICC ≥ 0.75)')).toBeInTheDocument();
  expect(screen.queryByText(/Not evaluated/)).not.toBeInTheDocument();
});

describe('the ICC forms the page offers', () => {
  // The page offered 'ICC(1)', 'ICC(2)' and 'ICC(3)'. The server has no forms of those names and
  // answered each with an error. The form the page starts with, 'ICC(2,1)', was not in its list.
  const ACCEPTED = ['ICC(1,1)', 'ICC(2,1)', 'ICC(3,1)', 'ICC(1,k)', 'ICC(2,k)', 'ICC(3,k)'];
  // the only list box of the ICC tab (its label is not tied to it, so it has no accessible name)
  const iccTypeBox = () => screen.getAllByRole('combobox')[0];

  const offered = () => {
    render(<MixedModelsModule />);
    fireEvent.mouseDown(iccTypeBox());
    return within(screen.getByRole('listbox')).getAllByRole('option').map((option) => option.textContent);
  };

  test('are forms the server accepts, the starting one among them', () => {
    const names = offered().map((text) => text.split(' - ')[0]);
    expect(names).toEqual(['ICC(2,1)', 'ICC(1,k)', 'ICC(2,k)', 'ICC(3,k)']);
    names.forEach((name) => expect(ACCEPTED).toContain(name));
    expect(within(screen.getByRole('listbox')).getByRole('option', { selected: true })).toHaveTextContent(/^ICC\(2,1\) - /);
  });

  test('describe the two-way random forms as absolute agreement and the mixed form as consistency', () => {
    const text = offered().join(' | ');
    expect(text).toContain('ICC(2,1) - Two-way random, single measures (absolute agreement)');
    expect(text).toContain('ICC(2,k) - Two-way random, average measures (absolute agreement)');
    expect(text).toContain('ICC(3,k) - Two-way mixed, average measures (consistency)');
    expect(text).toContain('ICC(1,k) - One-way random, average measures');
  });

  test('the form chosen is the form sent', async () => {
    mixedModelsService.calculateICC.mockResolvedValue({ ...computed, icc_type: 'ICC(3,k)' });
    render(<MixedModelsModule />);
    fireEvent.change(screen.getByPlaceholderText(/Paste data here/), { target: { value: 'r1,r2,r3\n1,2,3\n2,3,4\n4,5,6' } });
    fireEvent.click(screen.getByRole('button', { name: 'Parse Data' }));
    fireEvent.mouseDown(iccTypeBox());
    fireEvent.click(within(screen.getByRole('listbox')).getByText(/^ICC\(3,k\) - /));
    fireEvent.click(screen.getByRole('button', { name: 'Calculate ICC' }));
    await screen.findByText('ICC Results');
    expect(mixedModelsService.calculateICC.mock.calls[0][1]).toBe('ICC(3,k)');
  });
});

describe('iccVerdict', () => {
  test.each([
    [0.9, 'success', 'Excellent reliability (ICC ≥ 0.75)'],
    [0.75, 'success', 'Excellent reliability (ICC ≥ 0.75)'],
    [0.6, 'info', 'Moderate to good reliability (0.5 ≤ ICC < 0.75)'],
    [0.3, 'warning', 'Poor to moderate reliability (0.25 ≤ ICC < 0.5)'],
    [0.1, 'error', 'Poor reliability (ICC < 0.25)'],
    [0, 'error', 'Poor reliability (ICC < 0.25)'],
    [-0.2, 'error', 'Poor reliability (ICC < 0.25)'],
  ])('a coefficient of %p is in the band "%s: %s"', (icc, severity, text) => {
    expect(iccVerdict({ icc_value: icc })).toEqual({ evaluated: true, severity, text });
  });

  test.each([[null], [undefined], [NaN], ['0.9'], [Infinity]])('a coefficient of %p has no band', (icc) => {
    const verdict = iccVerdict({ icc_value: icc, not_evaluated: NOT_EVALUATED });
    expect(verdict.evaluated).toBe(false);
    expect(verdict.severity).toBe('warning');
    expect(verdict.text).toBe(`N${NOT_EVALUATED.slice(1)}`);
  });

  test('without a reason from the server it still says not evaluated', () => {
    expect(iccVerdict({ icc_value: null }).text).toBe('Not evaluated');
    expect(iccVerdict(null).text).toBe('Not evaluated');
  });
});

describe('iccInterval', () => {
  test('both bounds are needed', () => {
    expect(iccInterval({ ci_lower: 0.5512, ci_upper: 0.9534 })).toBe('[0.55, 0.95]');
    expect(iccInterval({ ci_lower: -0.1, ci_upper: 0 })).toBe('[-0.10, 0.00]');
    expect(iccInterval({ ci_lower: null, ci_upper: 0.9 })).toBe('-');
    expect(iccInterval({ ci_lower: 0.5, ci_upper: null })).toBe('-');
    expect(iccInterval({})).toBe('-');
    expect(iccInterval(null)).toBe('-');
  });
});

const statement = {
  assessed: false,
  status: 'not assessed by Guardian',
  analysis: 'intraclass_correlation',
  message: 'Guardian did not assess this analysis. It is not one of the procedures Guardian has rules for, so none of its assumptions was checked.',
};

test('a coefficient that carries the statement of the server shows the line that Guardian did not assess it', async () => {
  await calculate({ ...computed, guardian: statement });
  expect(screen.getByTestId('not-assessed-by-guardian').textContent).toBe(
    'This analysis is not assessed by Guardian. An intraclass correlation is not one of the procedures Guardian has rules for, ' +
    'so none of its assumptions was checked.'
  );
});

test('a coefficient without that statement shows no such line', async () => {
  await calculate(computed);
  expect(screen.queryByTestId('not-assessed-by-guardian')).not.toBeInTheDocument();
});
