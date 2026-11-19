/**
 * The Two-Way ANOVA tab and the Post-Hoc tab say "not assessed by Guardian" and ask Guardian nothing.
 *
 * Both sent their groups to the Guardian check as "anova" (Welch's one-way ANOVA), showed the answer as
 * a Guardian panel above an analysis it was not about, and hid their own result after a critical
 * finding. Neither a two-way ANOVA nor a set of pairwise comparisons is one of Guardian's procedures.
 */

import React from 'react';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import TwoWayANOVA from '../TwoWayANOVA';
import PostHocTests from '../PostHocTests';

// Counts every use of the Guardian service. (A plain object: CRA's resetMocks would clear a jest.fn.)
const mockCalls = [];
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  default: new Proxy({}, {
    get: (_target, name) => (...args) => {
      mockCalls.push([name, args]);
      // An answer that used to stop both tabs: a critical finding, and "cannot proceed".
      return Promise.resolve({ can_proceed: false, violations: [{ assumption: 'normality', severity: 'critical' }] });
    },
  }),
}));

// The charts measure their container, which jsdom cannot do.
window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

const twoWayRows = [];
['low', 'high'].forEach((dose, i) => {
  ['a', 'b'].forEach((strain, j) => {
    [0, 1, 2, 3].forEach((k) => twoWayRows.push({ dose, strain, yield: 10 + 3 * i + 5 * j + 0.4 * k + 0.1 * ((k * 7 + i + j) % 3) }));
  });
});
const base = [9.0, 9.5, 10.0, 10.5, 11.0, 9.2, 9.8, 10.2, 10.8, 10.0];
const groupRows = [
  ...base.map((v) => ({ group: 'A', value: v })),
  ...base.map((v) => ({ group: 'B', value: v + 0.5 })),
  ...base.map((v) => ({ group: 'C', value: v + 2 })),
];

function choose(selectIndex, optionName) {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[selectIndex]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
}

const show = (tab) => render(<ThemeProvider theme={createTheme()}>{tab}</ThemeProvider>);

beforeEach(() => {
  mockCalls.length = 0;
});

test('the two-way tab shows the line and its result, and the check is not asked', async () => {
  show(<TwoWayANOVA data={twoWayRows} />);
  choose(0, 'dose');
  choose(1, 'strain');
  choose(2, 'yield');

  expect(await screen.findByText('dose Main Effect')).toBeTruthy();        // the result is on the page
  expect(screen.getByTestId('not-assessed-by-guardian').textContent).toBe(
    'This analysis is not assessed by Guardian. A two-way ANOVA is not one of the procedures Guardian has rules for, ' +
    'so none of its assumptions was checked.'
  );
  expect(mockCalls).toEqual([]);
  expect(screen.queryByText(/Test Execution Blocked/)).toBeNull();
  expect(screen.queryByText(/Validating statistical assumptions/)).toBeNull();
  expect(screen.queryByText(/Guardian validation unavailable/)).toBeNull();
});

test('the post-hoc tab shows the line and its comparisons, and the check is not asked', async () => {
  show(<PostHocTests data={groupRows} />);
  choose(0, 'group');
  choose(1, 'value');

  await screen.findByText(/^Significant \(α =/);                                // the comparisons are on the page
  expect(screen.getByTestId('not-assessed-by-guardian').textContent).toBe(
    'This analysis is not assessed by Guardian. A set of post-hoc comparisons is not one of the procedures Guardian has rules for, ' +
    'so none of its assumptions was checked.'
  );
  expect(mockCalls).toEqual([]);
  expect(screen.queryByText(/Post-hoc Test Blocked/)).toBeNull();
  expect(screen.queryByText(/Validating statistical assumptions/)).toBeNull();
});
