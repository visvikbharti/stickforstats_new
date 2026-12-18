/**
 * The two-way ANOVA of the hub, a factor level coded 0, and rows with an empty cell.
 *
 * The module named a level with `String(row[factor] || 'Missing')`. The upload gives a cell "0"
 * as the number 0 and an empty cell as an empty text, and both failed that test: a level coded 0
 * was named "Missing", and the rows whose cell is empty were counted with it in the cells of the
 * design.
 *
 * 0 is a value like any other. A row with an empty cell in either factor takes no part: no level
 * is made for it, it joins no other, and the module says how many rows were left out and for
 * which column.
 *
 * This file hands the module rows as the upload makes them, chooses the columns, and reads the
 * degrees of freedom of its table, which count the levels and the rows it computed from.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act } from '@testing-library/react';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import TwoWayANOVA from '../TwoWayANOVA';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  // The module asks Guardian nothing; a plain function in case it does.
  default: { checkAssumptions: () => Promise.resolve(null) },
}));

// The charts measure their container, which jsdom cannot do.
window.ResizeObserver = class {
  observe() {}

  unobserve() {}

  disconnect() {}
};

// As the upload of the hub makes them: a cell "0" is the number 0, an empty cell is ''.
const CELLS = [
  [0, 'f', [4.1, 3.9, 4.4]], [0, 'm', [4.0, 4.3, 3.8]],
  ['high', 'f', [5.2, 5.6, 5.1]], ['high', 'm', [5.9, 5.4, 5.7]],
  ['', 'f', [9.1, 8.7]], ['', 'm', [9.4]],
];
const rowsOf = (cells) => cells.flatMap(([dose, sex, values]) => values.map((response) => ({ dose, sex, response })));

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

// Comboboxes in page order: Factor A, Factor B, Dependent Variable, Significance Level.
const choose = (index, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[index]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const open = async (rows) => {
  render(
    <ThemeProvider theme={createTheme()}>
      <TwoWayANOVA data={rows} />
    </ThemeProvider>
  );
  choose(0, 'dose');
  choose(1, 'sex');
  choose(2, 'response');
  await settle();
};

// the degrees of freedom of a source in the table of the ANOVA: the third cell of its row
const dfOf = (source) => {
  const row = screen
    .getAllByRole('row')
    .map((r) => within(r).queryAllByRole('cell'))
    .find((cells) => cells.length === 7 && cells[0].textContent === source);
  if (!row) throw new Error(`no row "${source}" in the table`);
  return row[2].textContent;
};
const saidOfRows = () => (screen.queryByTestId('rows-left-out') ? screen.getByTestId('rows-left-out').textContent : null);

test('the level coded 0 is a level, and the rows without a dose take no part', async () => {
  await open(rowsOf(CELLS));
  // two levels of dose, and twelve rows: the three without a dose are in no cell
  expect(dfOf('dose')).toBe('1');
  expect(dfOf('Total')).toBe('11');
  expect(saidOfRows()).toBe('3 of 15 rows take no part in this analysis: their cell in the column "dose" is empty.');
  expect(screen.queryByText(/Missing/)).toBeNull();
});

test('with the dose written "none" in the place of 0, the rows without a dose are no third level', async () => {
  await open(rowsOf(CELLS.map(([dose, sex, values]) => [dose === 0 ? 'none' : dose, sex, values])));
  expect(dfOf('dose')).toBe('1');
  expect(dfOf('Total')).toBe('11');
});

test('empty cells in both factors: the module gives the count for each column', async () => {
  await open(rowsOf([...CELLS, [0, '', [4.2]], ['', '', [9.0]]]));
  expect(dfOf('Total')).toBe('11');
  expect(saidOfRows()).toBe('5 of 17 rows take no part in this analysis: the cell in the column "dose" is empty in 4 rows '
    + 'and the cell in the column "sex" in 2 rows.');
});

test('a file without an empty cell says nothing of rows left out', async () => {
  await open(rowsOf(CELLS.slice(0, 4)));
  expect(dfOf('Total')).toBe('11');
  expect(saidOfRows()).toBeNull();
});
