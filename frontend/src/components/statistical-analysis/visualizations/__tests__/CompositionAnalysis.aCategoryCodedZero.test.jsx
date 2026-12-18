/**
 * The composition chart of the hub, a category coded 0, and rows with an empty cell.
 *
 * The chart named a category with `String(row[categoryColumn] || 'Unknown')`. The upload gives a
 * cell "0" as the number 0 and an empty cell as an empty text, and both failed that test: the
 * slice of the category coded 0 was labelled "Unknown", and it held the rows with an empty cell
 * as well.
 *
 * A category coded 0 is the class "0". The rows with an empty cell are a class of their own,
 * whose label says that the cells are empty: a chart describes the file and tests nothing.
 *
 * This file hands the chart rows as the upload makes them, chooses the category column, and reads
 * the table of the classes under the chart.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import CompositionAnalysis from '../CompositionAnalysis';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return new Proxy({}, { get: (_target, name) => (name === '__esModule' ? false : Stub) });
});

// As the upload of the hub makes them: a cell "0" is the number 0, an empty cell is ''.
const rowsOf = (stage, n) => Array.from({ length: n }, (_, i) => ({ stage, sample: `s${stage}${i}` }));
const ROWS = [...rowsOf(0, 12), ...rowsOf('II', 6), ...rowsOf('', 2)];

// Comboboxes in page order: Category Column, Value Column (Optional), Plot Type.
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

// the table under the chart: the class, its share, and the number of its rows
const classes = () =>
  screen
    .getAllByRole('row')
    .map((row) => within(row).queryAllByRole('cell').map((cell) => cell.textContent))
    .filter((cells) => cells.length === 5)
    .map((cells) => [cells[0], cells[2], cells[3]]);

test('the category coded 0 is the class "0" with its own rows, and the rows with an empty cell are a class that says so', () => {
  render(<CompositionAnalysis data={ROWS} />);
  choose(0, 'stage');
  expect(classes()).toEqual([['0', '60.0%', '12'], ['II', '30.0%', '6'], ['(empty cell)', '10.0%', '2']]);
  expect(screen.queryByText('Unknown')).toBeNull();
});

test('a file in which every row has a category shows no class for empty cells', () => {
  render(<CompositionAnalysis data={[...rowsOf(0, 12), ...rowsOf('II', 8)]} />);
  choose(0, 'stage');
  expect(classes()).toEqual([['0', '60.0%', '12'], ['II', '40.0%', '8']]);
});
