/**
 * The encoding of the Data Preprocessing module of the hub, and a category coded 0.
 *
 * The encoding listed the distinct values of a column with `.filter(v => v)`, which a 0 fails:
 * one-hot encoding made no column for the value 0, so its rows had 0 in every indicator, as the
 * rows with an empty cell had; and label encoding gave the value 0 no code, so it stayed 0, the
 * code of the first category.
 *
 * Every distinct value gets a column or a code of its own, 0 included. An empty cell is a missing
 * value: it gets no column and no code, and its row stays without a value.
 */
import { encodeCategorical } from '../dataProcessingUtils';

// As the upload of the hub makes them: a cell "0" is the number 0, an empty cell is ''.
const ROWS = [
  { dose: 'high', response: 5.2 },
  { dose: 0, response: 4.1 },
  { dose: 'low', response: 4.6 },
  { dose: 0, response: 3.9 },
  { dose: '', response: 9.1 },
  { dose: 'high', response: 5.6 },
];

describe('one-hot encoding', () => {
  const encoded = encodeCategorical(ROWS, 'onehot');

  test('the value 0 gets a column of its own', () => {
    expect(Object.keys(encoded[0])).toEqual(['response', 'dose_high', 'dose_0', 'dose_low']);
    expect(encoded[1]).toEqual({ response: 4.1, dose_high: 0, dose_0: 1, dose_low: 0 });
    expect(encoded[3]).toEqual({ response: 3.9, dose_high: 0, dose_0: 1, dose_low: 0 });
    expect(encoded[0]).toEqual({ response: 5.2, dose_high: 1, dose_0: 0, dose_low: 0 });
    expect(encoded[2]).toEqual({ response: 4.6, dose_high: 0, dose_0: 0, dose_low: 1 });
  });

  test('a row with an empty cell has no value in any of the columns, and the rows of the value 0 are told from it', () => {
    expect(encoded[4]).toEqual({ response: 9.1, dose_high: '', dose_0: '', dose_low: '' });
    expect(encoded[4]).not.toEqual({ ...encoded[1], response: 9.1 });
  });

  test('every row with a value has exactly one 1', () => {
    encoded.filter((_, i) => i !== 4).forEach((row) => {
      expect(row.dose_high + row.dose_0 + row.dose_low).toBe(1);
    });
  });
});

describe('label encoding', () => {
  const encoded = encodeCategorical(ROWS, 'label');

  test('the value 0 gets a code of its own, in the order of first appearance', () => {
    expect(encoded.map((row) => row.dose)).toEqual([0, 1, 2, 1, '', 0]);
  });

  test('two rows have the same code only when they had the same value', () => {
    ROWS.forEach((a, i) => {
      ROWS.forEach((b, j) => {
        expect(encoded[i].dose === encoded[j].dose).toBe(a.dose === b.dose);
      });
    });
  });

  test('a row with an empty cell keeps its empty cell', () => {
    expect(encoded[4]).toEqual({ dose: '', response: 9.1 });
  });
});

test('a file without a 0 and without an empty cell is encoded as before', () => {
  const rows = [{ g: 'a', y: 1 }, { g: 'b', y: 2 }, { g: 'a', y: 3 }];
  expect(encodeCategorical(rows, 'onehot')).toEqual([{ y: 1, g_a: 1, g_b: 0 }, { y: 2, g_a: 0, g_b: 1 }, { y: 3, g_a: 1, g_b: 0 }]);
  expect(encodeCategorical(rows, 'label')).toEqual([{ g: 0, y: 1 }, { g: 1, y: 2 }, { g: 0, y: 3 }]);
  expect(encodeCategorical(rows, 'none')).toBe(rows);
});

test('the rows that were handed over are not changed', () => {
  const copy = JSON.stringify(ROWS);
  encodeCategorical(ROWS, 'onehot');
  encodeCategorical(ROWS, 'label');
  expect(JSON.stringify(ROWS)).toBe(copy);
});
