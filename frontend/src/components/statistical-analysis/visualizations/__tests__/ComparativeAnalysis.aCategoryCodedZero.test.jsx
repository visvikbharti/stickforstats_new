/**
 * The comparative chart of the hub, a category coded 0, and rows with an empty cell.
 *
 * The chart named a category with `String(row[categoryColumn] || 'Unknown')`. The upload gives a
 * cell "0" as the number 0 and an empty cell as an empty text, and both failed that test: the
 * category coded 0 was labelled "Unknown", and its count, mean and quartiles were those of its
 * rows and of the rows with an empty cell together.
 *
 * A category coded 0 is the class "0". The rows with an empty cell are a class of their own,
 * whose label says that the cells are empty: a chart describes the file and tests nothing.
 *
 * This file hands the chart rows as the upload makes them, chooses the columns, and reads the
 * table of the classes under the chart.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import ComparativeAnalysis from '../ComparativeAnalysis';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: (_target, name) => (name === '__esModule' ? false : Stub) });
});

// As the upload of the hub makes them: a cell "0" is the number 0, an empty cell is ''.
// Twenty-four different responses, so that the column is offered as a column of numbers.
const ZERO = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8, 4.2, 4.5, 3.7, 4.6];
const HIGH = [5.2, 5.6, 5.1, 5.9, 5.4, 5.7, 5.3, 5.8, 5.5, 6.0];
const NO_DOSE = [9.1, 8.7, 9.4, 9.0];
const rowsOf = (dose, values) => values.map((response) => ({ dose, response }));
const ROWS = [...rowsOf(0, ZERO), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)];
const mean = (values) => values.reduce((a, b) => a + b, 0) / values.length;

// Comboboxes in page order: Category Column, Value Column, Plot Type.
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

// the table under the chart: the class, the number of its rows, and its mean
const classes = () =>
  screen
    .getAllByRole('row')
    .map((row) => within(row).queryAllByRole('cell').map((cell) => cell.textContent))
    .filter((cells) => cells.length > 2)
    .map((cells) => [cells[0], cells[1], cells[2]]);

const open = (rows) => {
  render(<ComparativeAnalysis data={rows} />);
  choose(0, 'dose');
  choose(1, 'response');
};

test('the category coded 0 is the class "0" with its own rows, and the rows with an empty cell are a class that says so', () => {
  open(ROWS);
  const table = classes();
  expect(table.map((row) => row[0])).toEqual(['0', 'high', '(empty cell)']);
  expect(table.map((row) => row[1])).toEqual(['10', '10', '4']);
  expect(Number(table[0][2])).toBeCloseTo(mean(ZERO), 2);
  expect(Number(table[2][2])).toBeCloseTo(mean(NO_DOSE), 2);
  expect(screen.queryByText('Unknown')).toBeNull();
});

test('a file in which every row has a category shows no class for empty cells', () => {
  open([...rowsOf(0, ZERO), ...rowsOf('high', HIGH), ...rowsOf('low', [4.7, 4.8, 4.9, 5.0])]);
  expect(classes().map((row) => row[0])).toEqual(['0', 'high', 'low']);
  expect(screen.queryByText('(empty cell)')).toBeNull();
});
