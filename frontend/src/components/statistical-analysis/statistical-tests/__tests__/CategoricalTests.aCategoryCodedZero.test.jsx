/**
 * The Categorical tab of the hub, a category coded 0, and rows with an empty cell.
 *
 * The tab named a category with `String(row[variable] || 'Missing')`. The upload gives a cell "0"
 * as the number 0 and an empty cell as an empty text, and both failed that test: a category coded
 * 0 was shown as "Missing", and the rows whose cell is empty were counted with it in the table
 * that was tested.
 *
 * 0 is a value like any other. A row with an empty cell in either variable takes no part: no
 * category is made for it, it joins no other, and the tab says how many rows were left out and
 * for which column.
 *
 * This file hands the tab rows as the upload makes them, chooses the two variables, and reads the
 * table the tab asks the server to test.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act } from '@testing-library/react';
import CategoricalTests from '../CategoricalTests';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

const mockTables = [];
// With an answer set, the stand-in service gives it; without one it answers with an error that says what it is.
const mockAnswer = { value: null };
jest.mock('../../utils/hubTestService', () => ({
  // A plain function: CRA's resetMocks would clear a jest.fn implementation defined here.
  runChiSquareIndependence: (matrix) => {
    mockTables.push(matrix);
    return mockAnswer.value
      ? Promise.resolve(mockAnswer.value)
      : Promise.reject(new Error('the request was read by the test and not sent'));
  },
}));
jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    BarChart: Stub, Bar: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub,
    Tooltip: Stub, Legend: Stub, ResponsiveContainer: Stub,
  };
});
jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: () => Promise.resolve(null) },
}));
jest.mock('../../../Guardian/GuardianWarning', () => () => <div />);
jest.mock('../../../VisualEvidence', () => () => <div />);
jest.mock('../../../common', () => ({ CodeExportPanel: () => <div /> }));
jest.mock('../../../statistical-debugger', () => ({ DebuggerPanel: () => <div /> }));
jest.mock('../../../../context/SettingsContext', () => ({
  useSettings: () => ({ expertMode: false }),
}));

// As the upload of the hub makes them: a cell "0" is the number 0, a cell "1" the number 1, an empty cell ''.
const rowsOf = (counts) => counts.flatMap(([smoker, outcome, n]) => Array.from({ length: n }, () => ({ smoker, outcome })));
const COUNTS = [[1, 'yes', 12], [1, 'no', 8], [0, 'yes', 6], [0, 'no', 14], ['', 'yes', 7], ['', 'no', 1]];

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

// Comboboxes in page order: Variable 1 (Rows), Variable 2 (Columns), Significance Level.
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const open = async (rows) => {
  render(<CategoricalTests data={rows} />);
  choose(0, 'smoker');
  choose(1, 'outcome');
  await settle();
};
const saidOfRows = () => (screen.queryByTestId('rows-left-out') ? screen.getByTestId('rows-left-out').textContent : null);

beforeEach(() => {
  mockTables.length = 0;
  mockAnswer.value = null;
});

test('the table that is tested holds the rows that have a value, with the category 0 as a category', async () => {
  await open(rowsOf(COUNTS));
  expect(mockTables.length).toBeGreaterThan(0);
  // rows "0" and "1", columns "no" and "yes"; the eight rows without a value are in no cell
  expect(mockTables[mockTables.length - 1]).toEqual([[14, 6], [8, 12]]);
  expect(saidOfRows()).toBe('8 of 48 rows take no part in this analysis: their cell in the column "smoker" is empty.');
});

test('the category coded 0 is shown as "0", and no category "Missing" is shown', async () => {
  // an answer in the form of the service's, so that the tab shows its tables; the numbers are not the point here
  mockAnswer.value = {
    statistic: 3.6, df: 1, pValue: 0.057, cramersV: 0.3, expected: [[11, 9], [11, 9]],
    assumptionsMet: { expected_frequencies_ge_5: true }, recommendations: [], interpretation: 'not the point of this test',
    raw: { results: { standardized_residuals: [[0.9, -1.0], [-0.9, 1.0]] } },
  };
  await open(rowsOf(COUNTS));
  const headers = screen.getAllByRole('cell').concat(screen.getAllByRole('columnheader')).map((cell) => cell.textContent);
  expect(headers).toContain('0');
  expect(headers).toContain('1');
  expect(headers).not.toContain('Missing');
});

test('with the categories written "never" and "ever", the same four cells are tested', async () => {
  const counts = COUNTS.map(([smoker, outcome, n]) => [smoker === 1 ? 'ever' : smoker === 0 ? 'never' : '', outcome, n]);
  await open(rowsOf(counts));
  // rows "ever" and "never", columns "no" and "yes"
  expect(mockTables[mockTables.length - 1]).toEqual([[8, 12], [14, 6]]);
});

test('empty cells in both variables: the tab gives the count for each column', async () => {
  const counts = [...COUNTS, [1, '', 2], ['', '', 1]];
  await open(rowsOf(counts));
  expect(mockTables[mockTables.length - 1]).toEqual([[14, 6], [8, 12]]);
  expect(saidOfRows()).toBe('11 of 51 rows take no part in this analysis: the cell in the column "smoker" is empty in 9 rows '
    + 'and the cell in the column "outcome" in 3 rows.');
});

test('a file without an empty cell says nothing of rows left out', async () => {
  await open(rowsOf(COUNTS.slice(0, 4)));
  expect(mockTables[mockTables.length - 1]).toEqual([[14, 6], [8, 12]]);
  expect(saidOfRows()).toBeNull();
});
