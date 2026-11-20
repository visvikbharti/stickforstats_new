/**
 * The post-hoc tests of the hub, a group coded 0, and rows without a group.
 *
 * The module formed its groups with `String(row[groupVariable] || 'Missing')`. The upload gives
 * a cell "0" as the number 0 and an empty cell as an empty text, and both failed that test: a
 * group coded 0 was named "Missing", and the rows whose group cell is empty were counted with it
 * in every comparison.
 *
 * 0 is a value like any other. A row whose cell in the group column is empty takes no part: no
 * group is made for it, it joins no other, and the module says how many rows were left out.
 *
 * This file hands the module rows as the upload makes them, chooses the columns, and reads the
 * groups and the comparisons it shows.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within, act } from '@testing-library/react';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import { SettingsProvider } from '../../../../context/SettingsContext';
import PostHocTests from '../PostHocTests';

// What these tests assert is what the page sends and shows, not how fast it is: a whole run on a busy
// machine must not fail them by the default limit of five seconds.
jest.setTimeout(10 * 60 * 1000);

jest.mock('../../../../services/GuardianService', () => ({
  __esModule: true,
  // The module asks Guardian nothing; a plain function in case it does.
  default: { checkAssumptions: () => Promise.resolve(null) },
}));

// The results chart measures its container, which jsdom cannot do.
window.ResizeObserver = class {
  observe() {}

  unobserve() {}

  disconnect() {}
};

// As the upload of the hub makes them: a cell "0" is the number 0, an empty cell is ''.
const ZERO = [4.1, 3.9, 4.4, 4.0, 4.3, 3.8];
const LOW = [4.6, 4.9, 4.5, 5.0, 4.8, 4.7];
const HIGH = [5.2, 5.6, 5.1, 5.9, 5.4, 5.7];
const NO_DOSE = [9.1, 8.7, 9.4];
const rowsOf = (dose, values) => values.map((response) => ({ dose, response }));

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

const choose = (selectIndex, optionName) => {
  fireEvent.mouseDown(screen.getAllByRole('combobox')[selectIndex]);
  fireEvent.click(within(screen.getByRole('listbox')).getByRole('option', { name: optionName }));
};

const open = async (rows) => {
  render(
    <ThemeProvider theme={createTheme()}>
      <SettingsProvider>
        <PostHocTests data={rows} />
      </SettingsProvider>
    </ThemeProvider>
  );
  choose(0, 'dose');
  choose(1, 'response');
  await settle();
};

const rowsOfCells = () => screen.getAllByRole('row').map((row) => within(row).queryAllByRole('cell').map((cell) => cell.textContent));
// the table of pairwise comparisons has six cells in a row; the first names the comparison
const comparisons = () => rowsOfCells().filter((cells) => cells.length === 6).map((cells) => cells[0]);
const saidOfRows = () => (screen.queryByTestId('rows-left-out') ? screen.getByTestId('rows-left-out').textContent : null);

test('the group coded 0 is named "0" in its comparisons, and holds its six values', async () => {
  await open([...rowsOf(0, ZERO), ...rowsOf('low', LOW), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)]);
  const names = comparisons();
  expect(names).toHaveLength(3);
  expect(names.filter((name) => /(^|\s)0(\s|$)/.test(name))).toHaveLength(2);
  expect(names.some((name) => name.includes('Missing'))).toBe(false);
  // the table of the groups: the row of the group "0" gives six values
  const group = rowsOfCells().find((cells) => cells[0] === '0' && cells.length !== 6);
  expect(group).toBeDefined();
  expect(group[1]).toBe('6');
  expect(saidOfRows()).toBe('3 of 21 rows take no part in this analysis: their cell in the column "dose" is empty.');
});

test('with the dose written "none" in the place of 0, the rows without a dose are no fourth group', async () => {
  await open([...rowsOf('none', ZERO), ...rowsOf('low', LOW), ...rowsOf('high', HIGH), ...rowsOf('', NO_DOSE)]);
  const names = comparisons();
  expect(names).toHaveLength(3);
  expect(names.some((name) => name.includes('Missing'))).toBe(false);
});

test('a file in which every row has a group says nothing of rows left out', async () => {
  await open([...rowsOf(0, ZERO), ...rowsOf('low', LOW), ...rowsOf('high', HIGH)]);
  expect(comparisons()).toHaveLength(3);
  expect(saidOfRows()).toBeNull();
});
