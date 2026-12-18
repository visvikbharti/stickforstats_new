/**
 * The MANOVA tab says "not assessed by Guardian" and shows nothing else of Guardian.
 *
 * It used to send the first dependent variable to the Guardian check under the name "manova",
 * show the answer as a Guardian panel and refuse to run the analysis after a critical finding.
 * A MANOVA is not one of Guardian's procedures: the check answers that name with the marker, and
 * the tab does not ask.
 */

import React from 'react';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import MANOVA from '../MANOVA';
import NotAssessedByGuardian, { NOT_ASSESSED_BY_GUARDIAN, isNotAssessed } from '../../../Guardian/NotAssessedByGuardian';

// Counts every use of the Guardian service. (A plain object: CRA's resetMocks would clear a jest.fn.)
const mockCalls = [];
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  default: new Proxy({}, {
    get: (_target, name) => (...args) => {
      mockCalls.push([name, args]);
      return Promise.resolve({});
    },
  }),
}));

// The centroid chart measures its container, which jsdom cannot do.
window.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};

const rows = [];
['A', 'B', 'C'].forEach((group, g) => {
  for (let i = 0; i < 8; i += 1) {
    rows.push({ group, height: 10 + g + 0.3 * i, weight: 50 + 2 * g + 0.7 * ((i * 3) % 5), score: 5 + g * 0.5 + 0.2 * i });
  }
});

function choose(selectIndex, optionName) {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[selectIndex]);
  const list = screen.getByRole('listbox');
  fireEvent.click(within(list).getByRole('option', { name: optionName }));
  // a list from which several can be chosen stays open; close it
  if (screen.queryByRole('listbox')) {
    fireEvent.keyDown(screen.getByRole('listbox'), { key: 'Escape' });
  }
}

function show() {
  return render(
    <ThemeProvider theme={createTheme()}>
      <MANOVA data={rows} />
    </ThemeProvider>
  );
}

beforeEach(() => {
  mockCalls.length = 0;
});

test('the tab shows the marker before anything is chosen', () => {
  show();
  const line = screen.getByTestId('not-assessed-by-guardian');
  expect(line.textContent).toBe(
    'This analysis is not assessed by Guardian. A MANOVA is not one of the procedures Guardian has rules for, ' +
    'so none of its assumptions was checked.'
  );
});

test('with two dependent variables and a factor chosen, Guardian is not asked and nothing is blocked', async () => {
  const sent = [];
  global.fetch = (url, options) => {
    sent.push([String(url), options]);
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) });
  };
  show();
  choose(0, 'height');
  choose(0, 'weight');
  choose(1, 'group');

  const run = await screen.findByRole('button', { name: 'Run MANOVA' });
  expect(run.disabled).toBe(false);
  expect(mockCalls).toEqual([]);
  expect(sent).toEqual([]);                          // nothing was sent before the button
  expect(screen.getByTestId('not-assessed-by-guardian')).toBeTruthy();
  expect(screen.queryByText(/Test Execution Blocked/)).toBeNull();
  expect(screen.queryByText(/Expert Mode/)).toBeNull();
  expect(screen.queryByText(/Scope of this check/)).toBeNull();
  expect(screen.queryByText(/Validating multivariate assumptions/)).toBeNull();
  expect(screen.queryByText(/Guardian validation unavailable/)).toBeNull();

  fireEvent.click(run);
  await screen.findByRole('button', { name: 'Run MANOVA' });
  // the one request is the analysis itself, not a check
  expect(sent.length).toBe(1);
  expect(sent[0][0]).toMatch(/multivariate\/manova\/$/);
  expect(sent[0][0]).not.toMatch(/guardian/);
  expect(mockCalls).toEqual([]);
});

test('the words are the marker of the server, and an answer with the marker is recognised', () => {
  expect(NOT_ASSESSED_BY_GUARDIAN).toBe('not assessed by Guardian');
  expect(isNotAssessed({ test_type: 'manova', guardian: { assessed: false, status: NOT_ASSESSED_BY_GUARDIAN } })).toBe(true);
  // a report of the check is not one, whatever it holds
  expect(isNotAssessed({ test_type: 'welch_t', status: 'unverified', confidence_score: null, can_proceed: true })).toBe(false);
  expect(isNotAssessed({ guardian: { assessed: true } })).toBe(false);
  expect(isNotAssessed(null)).toBe(false);
  expect(isNotAssessed(undefined)).toBe(false);
  expect(isNotAssessed('not assessed by Guardian')).toBe(false);

  render(<NotAssessedByGuardian analysis="A mixed model" />);
  expect(screen.getByTestId('not-assessed-by-guardian').textContent).toContain('A mixed model is not one of the procedures');
});
